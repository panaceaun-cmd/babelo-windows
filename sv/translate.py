"""Каталог языков, определение языка и перевод через общий переводчик Super Translation (NLLB-200)."""
import base64
import re
import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from sv.config import log
from sv import host


from sv import langbase

LANGS = langbase.sv_langs()        # единая база языков Super Translation (та же, что в Video Translation)
CJK = ("zh", "ja", "ko")
DETECT_TO_CODE = {d: code for code, v in LANGS.items() for d in v["detect"]}
OCR_LANGS = [c for c, v in LANGS.items() if v["ocr"]]      # языки, которые можно читать с экрана
ALL_LANGS = list(LANGS)

_lock = threading.Lock()


# ---------------------------------------------------------------- определение языка текста
def detector_available():
    try:
        return importlib.util.find_spec("langdetect") is not None
    except Exception:
        return False


def detect(text):
    """Возвращает (код языка из каталога, вероятность) или (None, 0.0)."""
    if not text or not detector_available():
        return None, 0.0
    try:
        from langdetect import DetectorFactory, detect_langs
        DetectorFactory.seed = 0
        best = detect_langs(text)[0]
    except Exception:
        return None, 0.0
    code = DETECT_TO_CODE.get(str(best.lang).lower())
    return (code, float(best.prob)) if code else (None, 0.0)


# ---------------------------------------------------------------- перевод: общий переводчик NLLB из Super Translation
def component_installed():
    return True                                   # отдельного компонента нет: перевод встроен в программу


def install_component():
    return True, "Компонент перевода встроен в программу."


def install_ocr(codes):
    """Ставит распознавание текста Windows для языков (нужны права администратора: Windows спросит подтверждение).
    Результат установки каждого языка пишется в журнал, чтобы показать настоящую причину ошибки."""
    caps = [LANGS[c]["cap"] for c in codes if LANGS[c]["cap"]]
    if not caps:
        return True, ""
    logf = os.path.join(tempfile.gettempdir(), "subvoice_ocr.log")
    try:
        os.remove(logf)
    except OSError:
        pass
    parts = ["$ErrorActionPreference='Continue'", f"$log='{logf}'"]
    for cap in caps:
        name = f"Language.OCR~~~{cap}~~~0.0.1.0"
        parts.append(
            f"try {{ $r = Add-WindowsCapability -Online -Name '{name}' -ErrorAction Stop; "
            f"$s = (Get-WindowsCapability -Online -Name '{name}').State; "
            f"Add-Content $log (\"{cap}: \" + $s + \" restart=\" + $r.RestartNeeded) }} "
            f"catch {{ Add-Content $log (\"{cap}: ERROR \" + $_.Exception.Message) }}")
    script = "; ".join(parts)
    enc = base64.b64encode(script.encode("utf-16-le")).decode()
    cmd = ("Start-Process powershell -Verb RunAs -Wait -WindowStyle Hidden "
           f"-ArgumentList '-NoProfile','-EncodedCommand','{enc}'")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        p = subprocess.run(["powershell", "-NoProfile", "-Command", cmd],
                           capture_output=True, text=True, creationflags=flags, timeout=3600)
    except Exception as e:
        return False, str(e)
    if p.returncode != 0:
        return False, "Установка распознавания отменена или не удалась. " + (p.stderr or "").strip()[-300:]
    try:
        with open(logf, "r", encoding="utf-8-sig", errors="replace") as f:
            res = f.read().strip()
    except OSError:
        return False, "Установка распознавания не была подтверждена (окно запроса администратора закрыто или отклонено)."
    errs = [ln for ln in res.splitlines() if "ERROR" in ln]
    if errs:
        return False, ("Windows не смогла установить распознавание текста:\n" + "\n".join(errs[:3]) +
                       "\nПроверьте интернет и службу Центра обновления Windows, затем повторите.")
    log("Распознавание текста Windows:\n" + res)
    return True, res


def _download(url, dest, progress):
    req = urllib.request.Request(url, headers={"User-Agent": "SubtitleVoice/1.2"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if progress and total:
                progress(min(99, int(done * 100 / total)))


def same_language(a, b):
    return a == b


def pair_possible(src, dst):
    """Общий переводчик NLLB переводит между любыми языками из списка."""
    return src in LANGS and dst in LANGS


def pair_ready(src, dst):
    """Можно ли переводить src -> dst: нужна общая модель перевода (одна на обе программы)."""
    if src == dst:
        return True
    try:
        return bool(host.translator_ready())
    except Exception:
        return False


def install_pair(src, dst, progress=None):
    """Скачивает общую модель перевода (одну на все языки и обе программы). Уже скачана в Video Translation — ничего не качает."""
    if src == dst:
        return True, "Перевод не нужен."
    try:
        if host.translator_ready():
            return True, "Модель перевода уже установлена (общая с Video Translation)."
        host.download_translator(lambda p: progress and progress(p))
    except Exception as e:
        return False, "Не удалось скачать модель перевода (нужен интернет): %s" % e
    return True, "Готово: модель перевода установлена для всех языков."


# ---------------------------------------------------------------- онлайн-перевод (необязательный)
ONLINE = {"provider": "offline", "key": ""}          # offline | google | deepl | gcloud
_online_fail_until = 0.0
_online_cache = {}
_GOOGLE_CODES = {"nb": "no", "he": "iw", "zh": "zh-CN", "tl": "tl"}
_DEEPL_TARGET = {"en": "EN-US", "pt": "PT-PT", "zh": "ZH", "nb": "NB"}
ONLINE_PROVIDERS = [("offline", "Офлайн (общий переводчик NLLB) — по умолчанию, без интернета"),
                    ("google", "Google (онлайн, без ключа)"),
                    ("deepl", "DeepL (онлайн, нужен ключ)"),
                    ("gcloud", "Google Cloud Translate (онлайн, нужен ключ)")]


def set_online(provider, key=""):
    ONLINE["provider"] = provider if provider in dict(ONLINE_PROVIDERS) else "offline"
    ONLINE["key"] = (key or "").strip()
    global _online_fail_until
    _online_fail_until = 0.0


def _http(url, data=None, headers=None, timeout=7):
    """HTTP-запрос (в тестах подменяется). Возвращает текст ответа."""
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def _online_chunk(text, src, dst):
    prov, key = ONLINE["provider"], ONLINE["key"]
    if prov == "google":
        q = urllib.parse.urlencode({"client": "gtx", "sl": _GOOGLE_CODES.get(src, src), "tl": _GOOGLE_CODES.get(dst, dst),
                                    "dt": "t", "q": text})
        data = json.loads(_http("https://translate.googleapis.com/translate_a/single?" + q))
        return "".join(part[0] for part in data[0] if part and part[0])
    if prov == "deepl":
        if not key:
            raise RuntimeError("не указан ключ DeepL")
        host = "api-free.deepl.com" if key.endswith(":fx") else "api.deepl.com"
        body = urllib.parse.urlencode({"text": text, "source_lang": src.upper() if src != "nb" else "NB",
                                       "target_lang": _DEEPL_TARGET.get(dst, dst.upper())}).encode()
        data = json.loads(_http(f"https://{host}/v2/translate", body,
                                {"Authorization": f"DeepL-Auth-Key {key}", "User-Agent": "SubtitleVoice"}))
        return data["translations"][0]["text"]
    if prov == "gcloud":
        if not key:
            raise RuntimeError("не указан ключ Google Cloud")
        body = urllib.parse.urlencode({"q": text, "source": _GOOGLE_CODES.get(src, src), "target": _GOOGLE_CODES.get(dst, dst),
                                       "format": "text", "key": key}).encode()
        data = json.loads(_http("https://translation.googleapis.com/language/translate/v2", body))
        import html
        return html.unescape(data["data"]["translations"][0]["translatedText"])
    raise RuntimeError("онлайн-перевод выключен")


def _translate_online(text, src, dst):
    """Онлайн-перевод. None: не получилось (нет сети, ошибка ключа, лимит) - тогда работает офлайн-перевод."""
    global _online_fail_until
    if ONLINE["provider"] == "offline" or time.time() < _online_fail_until:
        return None
    ckey = (ONLINE["provider"], src, dst, text)
    if ckey in _online_cache:
        return _online_cache[ckey]
    try:
        outs = []
        for ch in _chunks(_fix_caps(text), 700):
            if not any(c.isalpha() for c in ch):
                outs.append(ch)
                continue
            outs.append(_online_chunk(ch, src, dst))
        out = _dedupe(" ".join(o.strip() for o in outs if o and o.strip()))
    except Exception as e:
        _online_fail_until = time.time() + 30
        log(f"Онлайн-перевод недоступен ({type(e).__name__}: {e}); 30 секунд работает офлайн-перевод.")
        return None
    if out:
        if len(_online_cache) > 400:
            _online_cache.clear()
        _online_cache[ckey] = out
    return out or None


def _hub_translate(text, src, dst):
    """Перевод общей моделью. Сначала просим главную программу (модель уже в памяти, второй раз не грузим)."""
    try:
        r = host.parent_translate(text, src, dst)
        if r is not None:
            return r
    except Exception as e:
        log("общий переводчик (главная программа) недоступен: %s" % e)
    return host.translate_local(text, src, dst)


def translate(text, src, dst):
    """Перевод. Возвращает None, если перевод недоступен. Если языки совпадают, текст не меняется."""
    if src == dst:
        return text
    online = _translate_online(text, src, dst)
    if online:
        return online
    try:
        outs = []
        for ch in _chunks(_fix_caps(text)):
            if not any(c.isalpha() for c in ch):
                outs.append(ch)
                continue
            out = _dedupe(_hub_translate(ch, src, dst) or "")
            if len(out) > 2.5 * len(ch) + 30:
                out = out[:int(2.5 * len(ch)) + 30].rsplit(" ", 1)[0]
            outs.append(out)
    except Exception as e:
        log(f"Ошибка перевода: {e}")
        return None
    return " ".join(o.strip() for o in outs if o and o.strip()) or None


def _fix_caps(s):
    """ЗАГОЛОВКИ КАПСЛОКОМ модель переводит плохо (повторяет слова): переводим их обычным регистром."""
    letters = [c for c in s if c.isalpha()]
    if len(letters) >= 4 and sum(1 for c in letters if c.isupper()) / len(letters) > 0.7:
        s = s.lower()
        return s[:1].upper() + s[1:]
    return s


def _dedupe(s):
    """Схлопывает зацикливание модели: одно и то же слово или группа слов подряд больше двух раз."""
    words = s.split()
    for n in (1, 2, 3):
        out, i = [], 0
        while i < len(words):
            out.extend(words[i:i + n])
            j = i + n
            while words[j:j + n] == words[i:i + n] and len(words[i:i + n]) == n:
                j += n
            reps = (j - i) // n
            if reps > 2:
                i = j
            else:
                i += n
                if reps == 2:
                    out.extend(words[i:i + n])
                    i += n
        words = out
    return " ".join(words)


def _chunks(text, limit=220):
    """Делит длинный текст на предложения: перевод коротких кусков точнее, чем целой страницы."""
    parts = [p for p in re.split(r"(?<=[.!?…;:])\s+", text.strip()) if p]
    out, cur = [], ""
    for p in parts:
        while len(p) > limit * 1.5:                       # очень длинное «предложение» без знаков - режем по словам
            cut = p.rfind(" ", 0, limit)
            cut = cut if cut > 40 else limit
            out.append(p[:cut].strip())
            p = p[cut:].strip()
        if cur and len(cur) + len(p) + 1 > limit:
            out.append(cur)
            cur = p
        else:
            cur = (cur + " " + p).strip()
    if cur:
        out.append(cur)
    return out or [text]
