# -*- coding: utf-8 -*-
"""
Video Translation для Windows — живой перевод любого звука, который играет на компьютере.
F10: первое нажатие — перевод включён; ещё раз — показать окно настроек, ещё раз — убрать (перевод идёт); два раза подряд — полный перезапуск программы (Esc выключает перевод).
Распознавание (Whisper) -> перевод (NLLB) -> озвучка (голос Windows или Edge), оригинал заглушается, субтитры белым по чёрному.
"""
import os, sys, json, time, threading, queue, ctypes, traceback, re, tempfile, math, gc, subprocess, asyncio, datetime, bisect

# программа без консоли: у неё нет stdout/stderr, а библиотеки в них пишут
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")
from ctypes import wintypes

if os.name != "nt":
    print("Video Translation работает только в Windows")
    sys.exit(1)

APP_VERSION = "2026-12-24.17"      # версия кода (дата.номер): обновление «поверх» ставится, только если оно новее


def _overlay_bootstrap():
    """Обновление без пересборки и без GitHub: если в %LOCALAPPDATA%\\Babelo\\code лежит более новый babelo.py, запускается он
    (библиотеки уже внутри Babelo.exe). Два неудачных запуска подряд — такое обновление отключается."""
    if not getattr(sys, "frozen", False) or os.environ.get("BABELO_OVERLAY") == "1":
        return False
    base = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Babelo", "code")
    path, flag = os.path.join(base, "babelo.py"), os.path.join(base, "starting.flag")
    try:
        if not os.path.exists(path):
            return False
        fails = 0
        if os.path.exists(flag):
            try:
                fails = int(open(flag).read().strip() or "0")
            except Exception:
                fails = 0
        if fails >= 2:
            os.replace(path, path + ".bad")
            os.remove(flag)
            return False
        src = open(path, encoding="utf-8").read()
        m = re.search(r'^APP_VERSION = "([^"]+)"', src, re.M)
        if not m or m.group(1) <= APP_VERSION:
            return False
        compile(src, path, "exec")
        open(flag, "w").write(str(fails + 1))
    except Exception:
        return False
    os.environ["BABELO_OVERLAY"] = "1"
    os.environ["BABELO_OVERLAY_DIR"] = base
    import runpy
    runpy.run_path(path, run_name="__main__")
    return True


if _overlay_bootstrap():
    sys.exit(0)

import numpy as np
import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog

APP = "Babelo"
APP_BUILD = 0                      # номер сборки: при сборке на GitHub подставляется автоматически
UPDATE_REPO = "panaceaun-cmd/babelo-windows"
DATA = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), APP)
MODELS_DIR = os.path.join(DATA, "models")
NLLB_DIR = os.path.join(MODELS_DIR, "nllb")
os.makedirs(MODELS_DIR, exist_ok=True)
LOG_FILE = os.path.join(DATA, "babelo.log")
SETTINGS_FILE = os.path.join(DATA, "settings.json")
MUTED_FILE = os.path.join(DATA, "muted.json")
MASTER_FILE = os.path.join(DATA, "master_muted.flag")
EXT_DIR = os.path.join(DATA, "extension")
NEURAL_DIR = os.path.join(DATA, "voices")
# Нейросетевые офлайн-голоса (Piper). Проверены: русские. Остальные — по каталогу Piper.
NEURAL_VOICES = {
    "ru": [("Ирина — женский (нейросеть, офлайн)", "ru_RU-irina-medium"), ("Денис — мужской (нейросеть, офлайн)", "ru_RU-denis-medium"),
           ("Дмитрий — мужской (нейросеть, офлайн)", "ru_RU-dmitri-medium"), ("Руслан — мужской (нейросеть, офлайн)", "ru_RU-ruslan-medium")],
    "en": [("Amy — женский (нейросеть, офлайн)", "en_US-amy-medium"), ("Ryan — мужской (нейросеть, офлайн)", "en_US-ryan-medium")],
    "de": [("Thorsten — мужской (нейросеть, офлайн)", "de_DE-thorsten-medium"), ("Eva — женский (нейросеть, офлайн)", "de_DE-eva_k-x_low")],
    "fr": [("Siwis — женский (нейросеть, офлайн)", "fr_FR-siwis-medium"), ("Tom — мужской (нейросеть, офлайн)", "fr_FR-tom-medium")],
    "es": [("Davefx — мужской (нейросеть, офлайн)", "es_ES-davefx-medium")],
    "it": [("Paola — женский (нейросеть, офлайн)", "it_IT-paola-medium"), ("Riccardo — мужской (нейросеть, офлайн)", "it_IT-riccardo-x_low")],
    "pl": [("Gosia — женский (нейросеть, офлайн)", "pl_PL-gosia-medium"), ("Darkman — мужской (нейросеть, офлайн)", "pl_PL-darkman-medium")],
    "uk": [("Украинский (нейросеть, офлайн)", "uk_UA-ukrainian_tts-medium")],
    "tr": [("Fettah — мужской (нейросеть, офлайн)", "tr_TR-fettah-medium")],
    "pt": [("Faber — мужской (нейросеть, офлайн)", "pt_BR-faber-medium")],
    "zh": [("Huayan — женский (нейросеть, офлайн)", "zh_CN-huayan-medium")],
}
ENGINES = [("sapi", "Голос Windows (офлайн)"), ("neural", "Нейросеть (офлайн, заметно качественнее)"),
           ("edge", "Edge (онлайн, лучшее качество)")]
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

# код языка: (название, код NLLB, основной код языка Windows, голоса Edge)
LANGS = {
    "ru": ("Русский", "rus_Cyrl", 0x19, ["ru-RU-SvetlanaNeural", "ru-RU-DmitryNeural"]),
    "en": ("English", "eng_Latn", 0x09, ["en-US-AriaNeural", "en-US-GuyNeural"]),
    "es": ("Español", "spa_Latn", 0x0A, ["es-ES-ElviraNeural", "es-ES-AlvaroNeural"]),
    "de": ("Deutsch", "deu_Latn", 0x07, ["de-DE-KatjaNeural", "de-DE-ConradNeural"]),
    "fr": ("Français", "fra_Latn", 0x0C, ["fr-FR-DeniseNeural", "fr-FR-HenriNeural"]),
    "uk": ("Українська", "ukr_Cyrl", 0x22, ["uk-UA-PolinaNeural", "uk-UA-OstapNeural"]),
    "pl": ("Polski", "pol_Latn", 0x15, ["pl-PL-ZofiaNeural", "pl-PL-MarekNeural"]),
    "it": ("Italiano", "ita_Latn", 0x10, ["it-IT-ElsaNeural", "it-IT-DiegoNeural"]),
    "pt": ("Português", "por_Latn", 0x16, ["pt-BR-FranciscaNeural", "pt-BR-AntonioNeural"]),
    "tr": ("Türkçe", "tur_Latn", 0x1F, ["tr-TR-EmelNeural", "tr-TR-AhmetNeural"]),
    "nl": ("Nederlands", "nld_Latn", 0x13, ["nl-NL-ColetteNeural", "nl-NL-MaartenNeural"]),
    "zh": ("中文", "zho_Hans", 0x04, ["zh-CN-XiaoxiaoNeural", "zh-CN-YunxiNeural"]),
    "ja": ("日本語", "jpn_Jpan", 0x11, ["ja-JP-NanamiNeural", "ja-JP-KeitaNeural"]),
    "ko": ("한국어", "kor_Hang", 0x12, ["ko-KR-SunHiNeural", "ko-KR-InJoonNeural"]),
    "ar": ("العربية", "arb_Arab", 0x01, ["ar-SA-ZariyahNeural", "ar-SA-HamedNeural"]),
    "hi": ("हिन्दी", "hin_Deva", 0x39, ["hi-IN-SwaraNeural", "hi-IN-MadhurNeural"]),
}
# Единая база языков Super Translation (44 языка): тот же список использует Subtitle Voice — язык добавлен там, появился здесь
try:
    from sv.langbase import vt_langs, WHISPER_CODE, WHISPER_BACK, NO_WHISPER
    LANGS = vt_langs(LANGS)
except Exception:                                  # общая база недоступна — остаются прежние языки
    WHISPER_CODE, WHISPER_BACK, NO_WHISPER = {"nb": "no"}, {"no": "nb"}, set()
WHISPER_SIZES = ["tiny", "base", "small", "medium", "large-v3-turbo", "large-v3"]
WHISPER_REPOS = {"large-v3-turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo"}      # остальные — Systran/faster-whisper-<размер>
TEST_PHRASE = {"ru": "Привет! Это проверка голоса Video Translation.", "en": "Hello! This is a Video Translation voice test."}

DEFAULTS = {"target": "ru", "source": "auto", "whisper": "small", "offline": False, "phrase_sec": 5, "pause_ms": 400,
            "speed": 100, "volume": 100, "mute_original": True, "engine": "edge", "voice": "", "threads": 4, "github_token": "",
            "mode": "continuous", "pause_s": 2, "repeats": 1, "block_sec": 60, "subs": "translated",
            "esc_stops": True, "orig_vol": 15, "text_src": "auto", "ext_prompted": False,
            "br_home": "https://www.google.com", "br_auto": True, "br_remember": True,
            "br_mode": "full", "br_which": "auto", "br_search": "google", "br_ask_dir": True, "br_dl_dir": "",
            "br_adblock": True, "br_adv": True, "voice_by": {}, "geom": {}, "pause_speech": False, "speed_hint": True, "sub_size": 22, "theme": "ocean", "dark": True, "atmosphere": True, "separate": False,
            "autostart": True, "auto_update": True, "menu_key": "F10", "br_bar2": False, "shortcuts_done": False}

# ---------------------------------------------------------------- журнал и настройки
LOG_LINES = []
LOG_TOTAL = [0]
_log_lock = threading.Lock()

def log(msg):
    line = time.strftime("%H:%M:%S ") + str(msg)
    with _log_lock:
        LOG_LINES.append(line)
        LOG_TOTAL[0] += 1
        del LOG_LINES[:-300]
        try:
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

def load_settings():
    s = dict(DEFAULTS)
    for path in (SETTINGS_FILE, SETTINGS_FILE + ".bak"):                # основной файл, а если он повреждён — запасная копия
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                s.update(data)
                if s.get("mode") not in ("continuous", "interrupted"):      # режима «Обычный» больше нет
                    s["mode"] = "continuous"
                return s
        except FileNotFoundError:
            continue
        except Exception as e:
            try:
                log("настройки: %s не прочитан (%s)" % (os.path.basename(path), str(e)[:80]))
            except Exception:
                pass
    return s

CFG = load_settings()
if CFG.get("menu_key") in ("F8", "F9"):          # F8/F9 теперь заняты ScreenTranslator: меню — по умолчанию F10
    CFG["menu_key"] = "F10"
_LAST_LOGGED = {k: v for k, v in CFG.items() if not isinstance(v, (dict, list))}
APP_REF = None
_SAVE_LOCK = threading.Lock()

def hw_info():
    """Память и ядра этого ПК (без сторонних модулей)."""
    ram = 0.0
    try:
        import ctypes
        class _MS(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        ms = _MS(); ms.dwLength = ctypes.sizeof(_MS)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
        ram = ms.ullTotalPhys / 1073741824.0
    except Exception:
        pass
    return {"ram": ram, "cores": os.cpu_count() or 4}

_WH_RANK = {"tiny": 0, "base": 1, "small": 2, "medium": 3, "large-v3-turbo": 4, "large-v3": 5}

def hw_recommend():
    """Модель распознавания, которую этот ПК потянет (распознавание идёт на процессоре)."""
    h = hw_info(); ram, cores = h["ram"] or 8.0, h["cores"]
    if ram < 4 or cores < 4:
        w, why = "tiny", "мало памяти или ядер: нужна самая лёгкая модель"
    elif ram < 6:
        w, why = "base", "немного памяти: быстрая модель"
    elif ram < 12 or cores < 6:
        w, why = "small", "хороший баланс точности и скорости"
    elif ram < 16 or cores < 8:
        w, why = "small", "для более тяжёлых моделей не хватает ядер или памяти"
    else:
        w, why = "large-v3-turbo", "мощный ПК: можно максимальную точность"
    return {"whisper": w, "threads": max(2, min(8, cores // 2)), "why": why, "ram": h["ram"], "cores": cores}

def hw_text(r=None):
    r = r or hw_recommend()
    return "Ваш ПК: память %.1f ГБ, ядер %d. Рекомендуем модель «%s» (%s)." % (r["ram"], r["cores"], r["whisper"], r["why"])

def hw_first_run():
    """Первый запуск: ставит рекомендованную модель и потоки, если пользователь ещё ничего не выбирал."""
    if CFG.get("hw_done"):
        return
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raw = {}
    except Exception:
        raw = {}
    r = hw_recommend()
    if "whisper" not in raw:
        CFG["whisper"] = r["whisper"]
    if "threads" not in raw:
        CFG["threads"] = r["threads"]
    CFG["hw_done"] = True
    save_settings()
    try:
        log("оборудование: %s" % hw_text(r))
    except Exception:
        pass

def hw_confirm_heavy(size):
    """Предупреждение, если выбрана модель тяжелее рекомендованной. True — пользователь согласен."""
    r = hw_recommend()
    if _WH_RANK.get(size, 0) <= _WH_RANK.get(r["whisper"], 2):
        return True
    return messagebox.askyesno("Модель может не потянуть",
        "Вы выбрали модель «%s». %s\n\nЭта модель тяжелее рекомендованной: она может работать медленно, не успевать за речью "
        "или не хватить памяти.\n\nВсё равно использовать «%s»?" % (size, hw_text(r), size))

def save_settings():
    """Атомарная запись: сначала во временный файл, потом подмена — прерванная запись не может испортить настройки."""
    with _SAVE_LOCK:
        try:
            data = dict(CFG)
            if data.get("mode_fallback_from"):                          # временный откат режима не запоминаем
                data["mode"] = data["mode_fallback_from"]
            data.pop("mode_fallback_from", None)
            try:                                                        # в журнале видно, какая настройка и когда изменилась
                global _LAST_LOGGED
                for k, v in data.items():
                    if not isinstance(v, (dict, list)) and _LAST_LOGGED.get(k) != v:
                        log("настройка «%s»: %s → %s" % (k, _LAST_LOGGED.get(k), v))
                _LAST_LOGGED = {k: v for k, v in data.items() if not isinstance(v, (dict, list))}
            except Exception:
                pass
            os.makedirs(DATA, exist_ok=True)
            tmp = SETTINGS_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
                f.flush()
                os.fsync(f.fileno())
            if os.path.exists(SETTINGS_FILE):
                try:
                    import shutil
                    shutil.copyfile(SETTINGS_FILE, SETTINGS_FILE + ".bak")
                except Exception:
                    pass
            os.replace(tmp, SETTINGS_FILE)
        except Exception as e:
            try:
                log("настройки не сохранены: %s" % e)
            except Exception:
                pass

def clean_text(t):
    t = re.sub(r"[^\w\s.,!?;:'\"()\-–—…]", " ", t, flags=re.UNICODE)
    return re.sub(r"\s+", " ", t).strip()

def to16k(x, sr):
    if sr == 16000 or len(x) == 0:
        return x
    if sr % 16000 == 0:
        k = sr // 16000
        n = len(x) // k * k
        return x[:n].reshape(-1, k).mean(axis=1)
    idx = np.linspace(0, len(x) - 1, int(len(x) * 16000 / sr))
    return np.interp(idx, np.arange(len(x)), x)

# ---------------------------------------------------------------- модели
class Cancelled(Exception):
    pass

def fmt_time(sec):
    sec = int(max(0, sec))
    return "%d мин %02d с" % (sec // 60, sec % 60) if sec >= 60 else "%d с" % sec

def fetch_repo(repo, patterns, dest, title, progress, cancel):
    """Сначала собственная копия модели (release models-v1), если её нет или она недоступна — оригинальный источник."""
    try:
        from sv import mirror
        import fnmatch
        man = mirror.manifest(repo)
        if man:
            files = [(f["name"], f["size"], mirror.BASE + f["asset"]) for f in man["files"] if any(fnmatch.fnmatch(f["name"], p) for p in patterns)]
            if files:
                try:
                    _fetch_files(repo, files, dest, title + " [своя копия]", progress, cancel)
                    return
                except Cancelled:
                    raise
                except Exception as e:
                    log("своя копия модели %s недоступна (%s) — беру оригинал" % (repo, str(e)[:100]))
    except Cancelled:
        raise
    except Exception as e:
        log("копия моделей: %s" % str(e)[:100])
    _fetch_files(repo, None, dest, title, progress, cancel, patterns)


def _fetch_files(repo, files, dest, title, progress, cancel, patterns=None):
    """Скачивает файлы модели: с докачкой, с прогрессом, без tqdm и без Xet (они у вас зависали).
    files — [(имя, размер, url)] своей копии; None — список берётся у huggingface.co."""
    import requests, fnmatch, urllib.parse
    headers = {"User-Agent": "Babelo/2"}
    urlmap = {}
    if files is None:
        progress("%s: связываюсь с huggingface.co…" % title, None)
        r = requests.get("https://huggingface.co/api/models/%s" % repo, params={"blobs": "true"}, headers=headers, timeout=30)
        r.raise_for_status()
        files = [(s["rfilename"], int(s.get("size") or 0)) for s in r.json().get("siblings", [])
                 if any(fnmatch.fnmatch(s["rfilename"], p) for p in patterns)]
    else:
        urlmap = {n: u for n, _s, u in files}
        files = [(n, s) for n, s, _u in files]
    if not files:
        raise RuntimeError("в репозитории %s нет файлов модели" % repo)
    total = sum(sz for _, sz in files) or 1
    got_done = 0
    last_ui, last_b, last_t, speed = 0.0, 0, time.time(), 0.0
    os.makedirs(dest, exist_ok=True)
    for name, size in files:
        path = os.path.join(dest, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.exists(path) and (size == 0 or os.path.getsize(path) == size):
            got_done += size or os.path.getsize(path)
            continue
        part = path + ".part"
        attempts = 0
        while True:
            if cancel.is_set():
                raise Cancelled()
            have = os.path.getsize(part) if os.path.exists(part) else 0
            try:
                hdr = dict(headers)
                if have:
                    hdr["Range"] = "bytes=%d-" % have
                url = urlmap.get(name) or "https://huggingface.co/%s/resolve/main/%s" % (repo, urllib.parse.quote(name))
                with requests.get(url, headers=hdr, stream=True, timeout=(20, 40), allow_redirects=True) as resp:
                    if resp.status_code == 416:                      # докачивать нечего
                        break
                    resp.raise_for_status()
                    if have and resp.status_code != 206:
                        have = 0                                     # сервер не умеет докачку — сначала
                    with open(part, "ab" if have else "wb") as f:
                        for chunk in resp.iter_content(1 << 20):
                            if cancel.is_set():
                                raise Cancelled()
                            f.write(chunk)
                            have += len(chunk)
                            now = time.time()
                            if now - last_ui > 0.4:
                                cur = got_done + have
                                inst = (cur - last_b) / max(now - last_t, 1e-3)
                                speed = inst if speed == 0 else speed * 0.7 + inst * 0.3
                                last_b, last_t, last_ui = cur, now, now
                                eta = (total - cur) / speed if speed > 1 else 0
                                progress("%s: %s — %d%%  (%d из %d МБ, %.1f МБ/с, осталось ~%s)" % (
                                    title, name, cur * 100 // total, cur >> 20, total >> 20, speed / 1048576.0,
                                    fmt_time(eta) if eta else "?"), cur / float(total))
                break
            except Cancelled:
                raise
            except Exception as e:
                attempts += 1
                if attempts >= 6:
                    raise
                log("обрыв связи при загрузке %s: %s — продолжаю (попытка %d)" % (name, str(e)[:80], attempts))
                progress("%s: обрыв связи, продолжаю… (попытка %d)" % (title, attempts), None)
                time.sleep(3)
        if size and os.path.getsize(part) != size:
            os.remove(part)
            raise RuntimeError("файл %s скачан не полностью, нажмите «Скачать модели» ещё раз" % name)
        os.replace(part, path)
        got_done += size or os.path.getsize(path)

# ---------------------------------------------------------------- обновления
def gh_headers(accept="application/vnd.github+json"):
    h = {"User-Agent": "Babelo", "Accept": accept}
    tok = str(CFG.get("github_token", "")).strip()
    if tok:
        h["Authorization"] = "Bearer " + tok
    return h

def check_update():
    """(номер последней сборки, архив программы) из последнего релиза на GitHub."""
    import requests
    r = requests.get("https://api.github.com/repos/%s/releases/latest" % UPDATE_REPO, headers=gh_headers(), timeout=20)
    if r.status_code == 404:
        raise RuntimeError("релизы недоступны: репозиторий закрытый. Сделайте его публичным "
                           "(Settings → Change visibility) или впишите токен GitHub в окне программы")
    r.raise_for_status()
    j = r.json()
    m = re.search(r"(\d+)\s*$", j.get("tag_name", ""))
    build = int(m.group(1)) if m else 0
    names = ("Super-Translation-Panacea-windows.zip", "Babelo-windows.zip")                      # новое имя архива, запасное — прежнее (для старых релизов)
    asset = next((a for n in names for a in j.get("assets", []) if a["name"] == n), None)
    return build, asset

def download_asset(asset, dest, progress, cancel):
    import requests
    tok = str(CFG.get("github_token", "")).strip()
    url = asset["url"] if tok else asset["browser_download_url"]
    hdr = gh_headers("application/octet-stream" if tok else "*/*")
    total = int(asset.get("size") or 0) or 1
    last = 0.0
    last_b, last_t, speed = 0, time.time(), 0.0
    for attempt in range(3):
        try:
            got = 0
            with requests.get(url, headers=hdr, stream=True, timeout=(20, 40), allow_redirects=True) as resp:
                resp.raise_for_status()
                with open(dest, "wb") as f:
                    for chunk in resp.iter_content(1 << 20):
                        if cancel.is_set():
                            raise Cancelled()
                        f.write(chunk)
                        got += len(chunk)
                        now = time.time()
                        if now - last > 0.4:
                            inst = (got - last_b) / max(now - last_t, 1e-3)
                            speed = inst if speed == 0 else speed * 0.7 + inst * 0.3
                            last_b, last_t, last = got, now, now
                            eta = (total - got) / speed if speed > 1 else 0
                            progress("Обновление: %d%% (%d из %d МБ, %.1f МБ/с, осталось ~%s)" % (
                                got * 100 // total, got >> 20, total >> 20, speed / 1048576.0, fmt_time(eta) if eta else "?"),
                                got / float(total))
            if got < total and int(asset.get("size") or 0):
                raise RuntimeError("файл скачан не полностью")
            return
        except Cancelled:
            raise
        except Exception as e:
            if attempt == 2:
                raise
            log("обрыв при загрузке обновления: %s — пробую ещё раз" % e)
            time.sleep(3)

UPDATER_PS1 = r"""
param([int]$AppPid, [string]$Zip, [string]$App, [string]$Data)
$ErrorActionPreference = "Stop"
$log = Join-Path $Data "update.log"
function L($m) {
    $t = (Get-Date).ToString("HH:mm:ss") + " " + $m
    Write-Host $t
    try { Add-Content -LiteralPath $log -Value $t -Encoding UTF8 } catch {}
}
function KillBabelo {
    Get-Process -Name "Babelo","Super Translation Panacea" -ErrorAction SilentlyContinue | Where-Object { $_.Id -ne $PID } | Stop-Process -Force -ErrorAction SilentlyContinue
}
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}
$host.UI.RawUI.WindowTitle = "Обновление Super Translation Panacea — не закрывайте это окно"
Write-Host ""
Write-Host "  Обновляю Super Translation Panacea. Это займёт 1-2 минуты, окно закроется само." -ForegroundColor Cyan
Write-Host ""
try {
    L "Жду, пока программа закроется..."
    try { Wait-Process -Id $AppPid -Timeout 25 } catch {}
    KillBabelo
    Start-Sleep -Seconds 2
    $tmp = Join-Path $env:TEMP "babelo_update_dir"
    if (Test-Path $tmp) { Remove-Item -Recurse -Force $tmp }
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    L "Распаковываю новую версию..."
    & tar -xf $Zip -C $tmp
    $src = Get-ChildItem -LiteralPath $tmp -Directory | Select-Object -First 1
    if ($LASTEXITCODE -ne 0 -or -not $src -or -not (Get-ChildItem -LiteralPath $src.FullName -Filter *.exe -File)) {
        L "tar не справился, распаковываю другим способом (дольше)..."
        Expand-Archive -LiteralPath $Zip -DestinationPath $tmp -Force
        $src = Get-ChildItem -LiteralPath $tmp -Directory | Select-Object -First 1
    }
    if (-not $src) { throw "в скачанном архиве нет папки с программой" }
    $src = $src.FullName
    $exe = Get-ChildItem -LiteralPath $src -Filter *.exe -File | Select-Object -First 1
    if (-not $exe) { throw "в скачанном архиве нет программы (.exe)" }
    $exeName = $exe.Name
    L "Заменяю файлы программы (настройки и модели не трогаю)..."
    $ok = $false
    for ($i = 1; $i -le 6; $i++) {
        & robocopy $src $App /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -lt 8) { $ok = $true; break }
        L ("попытка " + $i + ": файлы заняты (код " + $LASTEXITCODE + "), повторяю...")
        KillBabelo
        Start-Sleep -Seconds 3
    }
    if (-not $ok) { throw "не удалось заменить файлы: они заняты другой программой (закройте Super Translation Panacea в диспетчере задач и повторите обновление)" }
    $n = (Get-Item -LiteralPath (Join-Path $src $exeName)).Length
    $o = (Get-Item -LiteralPath (Join-Path $App $exeName)).Length
    if ($n -ne $o) { throw "$exeName не заменился (размер не совпал)" }
    if ($exeName -ne "Babelo.exe" -and (Test-Path -LiteralPath (Join-Path $App "Babelo.exe"))) { Remove-Item -Force -LiteralPath (Join-Path $App "Babelo.exe") -ErrorAction SilentlyContinue }
    L "Готово. Запускаю обновлённую программу..."
    Start-Process -FilePath (Join-Path $App $exeName) -WorkingDirectory $App
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    Remove-Item -Force $Zip -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    exit 0
} catch {
    L ("ОШИБКА ОБНОВЛЕНИЯ: " + $_)
    Write-Host ""
    Write-Host "  Обновление не удалось. Подробности: $log" -ForegroundColor Red
    Write-Host "  Запускаю прежнюю версию. Нажмите Enter, чтобы закрыть это окно."
    try { $old = Get-ChildItem -LiteralPath $App -Filter *.exe -File | Select-Object -First 1; Start-Process -FilePath $old.FullName -WorkingDirectory $App } catch {}
    try { [void][Console]::ReadLine() } catch { Start-Sleep -Seconds 30 }
    exit 1
}
"""

def launch_updater(zip_path):
    """Отдельное видимое окно PowerShell: ждёт выхода программы, убивает зависшие процессы Video Translation, распаковывает новую версию
    ПОВЕРХ старой, проверяет замену и запускает её. Модели и настройки не трогает. Журнал: %LOCALAPPDATA%\\Babelo\\update.log"""
    app_dir = os.path.dirname(os.path.abspath(sys.executable))
    os.makedirs(DATA, exist_ok=True)
    ps1 = os.path.join(DATA, "update.ps1")
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write(UPDATER_PS1)
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1, "-AppPid", str(os.getpid()),
                      "-Zip", zip_path, "-App", app_dir, "-Data", DATA],
                     creationflags=0x00000010, close_fds=True)                  # CREATE_NEW_CONSOLE: окно видно

# ---------------------------------------------------------------- онлайн-режим (по умолчанию): ничего скачивать не нужно
def online_mode():
    return not CFG.get("offline", False)

_G_STT_KEY = "AIzaSyBOti4mM-6x9WDnZIjIeyEU21OpBXqWBgw"        # общедоступный ключ Chromium; неофициальный бесплатный доступ, у Google есть лимиты
_G_STT = {"en": "en-US", "ru": "ru-RU", "es": "es-ES", "de": "de-DE", "fr": "fr-FR", "it": "it-IT", "pt": "pt-BR", "pl": "pl-PL",
          "uk": "uk-UA", "tr": "tr-TR", "zh": "zh-CN", "ja": "ja-JP", "ko": "ko-KR", "ar": "ar-SA", "hi": "hi-IN", "nl": "nl-NL",
          "cs": "cs-CZ", "sv": "sv-SE", "da": "da-DK", "fi": "fi-FI", "el": "el-GR", "he": "he-IL", "hu": "hu-HU", "id": "id-ID",
          "ro": "ro-RO", "bg": "bg-BG", "vi": "vi-VN", "th": "th-TH", "sk": "sk-SK", "hr": "hr-HR", "ca": "ca-ES", "lt": "lt-LT",
          "lv": "lv-LV", "sl": "sl-SI", "et": "et-EE", "fa": "fa-IR", "bn": "bn-BD", "ur": "ur-PK", "nb": "nb-NO", "sr": "sr-RS"}
_G_TR = {"zh": "zh-CN", "nb": "no", "he": "iw"}
_ONLINE_AUTO = ["en", "ru", "es", "de", "fr", "zh", "ja", "ar", "pt", "tr", "uk", "it"]
_online_last = ["en"]

def _http(url, data=None, headers=None, timeout=15):
    import urllib.request
    h = {"User-Agent": "Mozilla/5.0"}
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, data=data, headers=h), timeout=timeout) as r:
        return r.read()

def online_stt(audio, lang):
    """Распознавание речи Google (без ключа пользователя). audio — float32, 16 кГц."""
    pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2").tobytes()
    code = _G_STT.get(lang)
    if not code:
        raise RuntimeError("язык %s не поддерживается онлайн-распознаванием" % lang)
    url = "https://www.google.com/speech-api/v2/recognize?client=chromium&lang=%s&key=%s&maxresults=1&pFilter=0" % (
        code, CFG.get("google_stt_key") or _G_STT_KEY)
    raw = _http(url, pcm, {"Content-Type": "audio/l16; rate=16000"})
    for line in raw.decode("utf-8", "ignore").splitlines():
        try:
            j = json.loads(line)
        except Exception:
            continue
        for r in j.get("result") or []:
            alts = r.get("alternative") or []
            if alts and alts[0].get("transcript"):
                return alts[0]["transcript"].strip()
    return ""

def online_transcribe(audio, language):
    if language:
        return online_stt(audio, language), language
    tried = []
    for cand in ([_online_last[0]] + _ONLINE_AUTO):               # язык «Авто»: пробуем последний удачный, потом частые
        if cand in tried:
            continue
        tried.append(cand)
        if len(tried) > 4:
            break
        text = online_stt(audio, cand)
        if text:
            _online_last[0] = cand
            return text, cand
    return "", _online_last[0]

def online_translate(text, src, tgt):
    """Перевод Google (без ключа пользователя)."""
    import urllib.parse
    sl = _G_TR.get(src, src) if src else "auto"
    tl = _G_TR.get(tgt, tgt)
    out = []
    for chunk in [p for p in re.split(r"(?<=[.!?…。！？])\s+", text) if p.strip()] or [text]:
        url = "https://translate.googleapis.com/translate_a/single?client=gtx&sl=%s&tl=%s&dt=t" % (sl, tl)
        j = json.loads(_http(url, urllib.parse.urlencode({"q": chunk[:1500]}).encode("utf-8")).decode("utf-8"))
        out.append("".join(seg[0] for seg in (j[0] or []) if seg and seg[0]))
    return " ".join(x.strip() for x in out if x.strip())

WH_MB = {"tiny": 75, "base": 145, "small": 480, "medium": 1500, "large-v3-turbo": 1600, "large-v3": 3000}

class ModelHub:
    def __init__(self):
        self.whisper = None
        self.wkey = None
        self.nllb = None
        self.sp = None
        self.lock = threading.Lock()
        self.rev_cache = {}
        self.force_local = False                    # онлайн не ответил, а локальные модели есть — работаем ими

    @staticmethod
    def whisper_dir(size):
        return os.path.join(MODELS_DIR, "whisper-" + size)

    def ready(self, size):
        if online_mode():
            return True
        return (os.path.exists(os.path.join(self.whisper_dir(size), "model.bin"))
                and os.path.exists(os.path.join(NLLB_DIR, "model.bin")))

    def translator_ready(self):
        if online_mode():
            return True
        return os.path.exists(os.path.join(NLLB_DIR, "model.bin"))

    def whisper_ready(self, size):
        return os.path.exists(os.path.join(self.whisper_dir(size), "model.bin"))

    def download(self, size, progress, cancel, whisper=True):
        if whisper and online_mode():          # онлайн: переводчик NLLB не нужен, качаем только выбранную модель
            fetch_repo(WHISPER_REPOS.get(size) or "Systran/faster-whisper-%s" % size,
                       ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"],
                       self.whisper_dir(size), "Распознавание речи (Whisper %s)" % size, progress, cancel)
            progress("Модель готова ✓", 1.0)
            return
        if whisper:
            fetch_repo(WHISPER_REPOS.get(size) or "Systran/faster-whisper-%s" % size,
                       ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"],
                       self.whisper_dir(size), "Распознавание речи (Whisper %s)" % size, progress, cancel)
        fetch_repo("skywood/nllb-200-distilled-600M-ct2-int8",
                   ["config.json", "model.bin", "sentencepiece.bpe.model", "shared_vocabulary.json"],
                   NLLB_DIR, "Модель перевода (NLLB)", progress, cancel)
        progress("Модели готовы ✓", 1.0)

    def load(self, size, threads):
        if online_mode() and not self.force_local:
            return
        try:                                                       # распознавание — самое тяжёлое: берём не меньше потоков, чем рекомендует ПК (старое значение 4 на 16 ядрах тормозило)
            threads = max(int(threads), int(hw_recommend()["threads"]))
        except Exception:
            pass
        with self.lock:
            from faster_whisper import WhisperModel
            key = (size, threads)
            if self.wkey != key:
                self.whisper = None
                gc.collect()
                self.whisper = WhisperModel(self.whisper_dir(size), device="cpu", compute_type="int8",
                                            cpu_threads=threads, num_workers=1)
                self.wkey = key
            if self.nllb is None:
                import ctranslate2
                import sentencepiece as spm
                self.nllb = ctranslate2.Translator(NLLB_DIR, device="cpu", compute_type="int8",
                                                   intra_threads=threads, inter_threads=1)
                self.sp = spm.SentencePieceProcessor()
                self.sp.load(os.path.join(NLLB_DIR, "sentencepiece.bpe.model"))

    def load_nllb(self, threads):
        """Только переводчик (для расширения браузера): без модели распознавания."""
        if online_mode() and not self.force_local:
            return
        with self.lock:
            if self.nllb is None:
                import ctranslate2
                import sentencepiece as spm
                self.nllb = ctranslate2.Translator(NLLB_DIR, device="cpu", compute_type="int8",
                                                   intra_threads=threads, inter_threads=1)
                self.sp = spm.SentencePieceProcessor()
                self.sp.load(os.path.join(NLLB_DIR, "sentencepiece.bpe.model"))

    def release(self):
        with self.lock:
            self.whisper = None; self.wkey = None; self.nllb = None; self.sp = None
        gc.collect()

    def _ensure(self, whisper=True):
        """Модели могли быть выгружены (простой, смена потоков) или не загружены этим путём — подгружаем заново, а не падаем."""
        if whisper and self.whisper is None:
            log("модель распознавания не загружена — загружаю")
            self.load(CFG["whisper"], int(CFG["threads"]))
        elif not whisper and self.nllb is None:
            log("модель перевода не загружена — загружаю")
            self.load_nllb(int(CFG["threads"]))

    def transcribe(self, audio, language):
        if online_mode() and not self.force_local:
            try:
                return online_transcribe(audio, language)
            except Exception as e:
                if not self.whisper_ready(CFG["whisper"]):
                    raise RuntimeError("онлайн-распознавание недоступно (%s). Проверьте интернет или включите офлайн-режим" % str(e)[:80])
                log("онлайн-распознавание недоступно (%s) — перехожу на локальную модель" % str(e)[:80])
                self.force_local = True
        self._ensure(True)
        with self.lock:                                    # если модель прямо сейчас перезагружается — ждём
            w = self.whisper
        if w is None:
            raise RuntimeError("модель распознавания не загрузилась")
        wl = None if language in NO_WHISPER else WHISPER_CODE.get(language, language)      # коды Whisper чуть отличаются (nb -> no)
        segs, info = w.transcribe(audio.astype(np.float32), language=wl, beam_size=1, best_of=1,
                                             temperature=0.0, vad_filter=False, condition_on_previous_text=False,
                                             without_timestamps=True)
        keep = []
        short = len(audio) < 3 * 16000
        for sg in segs:                                            # музыка и шум: Whisper «слышит» обрывки вроде «de la ciudad de» — отбрасываем неуверенные куски
            try:
                if getattr(sg, "no_speech_prob", 0.0) > 0.6 and getattr(sg, "avg_logprob", 0.0) < -0.5:
                    continue
                if getattr(sg, "avg_logprob", 0.0) < (-0.85 if short else -1.2):
                    continue
                if getattr(sg, "compression_ratio", 0.0) > 2.4:
                    continue
            except Exception:
                pass
            keep.append(sg.text.strip())
        text = " ".join(keep).strip()
        return text, WHISPER_BACK.get(info.language, info.language)

    # --- перевод
    @staticmethod
    def _sentences(text):
        return [p for p in re.split(r"(?<=[.!?…。！？])\s+", text) if p.strip()]

    @staticmethod
    def _words(tokens, skip=0):
        """Группы индексов токенов по словам (слово начинается с токена «▁»)."""
        groups = []
        for i, t in enumerate(tokens):
            if i < skip:
                continue
            if t.startswith("▁") or not groups:
                groups.append([i])
            else:
                groups[-1].append(i)
        return groups

    def _online_tr(self, text, src, tgt):
        """Онлайн-перевод; None — недоступен и есть локальная модель (используем её)."""
        if not online_mode() or self.force_local:
            return None
        try:
            return online_translate(text, src, tgt)
        except Exception as e:
            if not self.translator_local():
                raise RuntimeError("онлайн-перевод недоступен (%s). Проверьте интернет или включите офлайн-режим" % str(e)[:80])
            log("онлайн-перевод недоступен (%s) — перехожу на локальную модель" % str(e)[:80])
            self.force_local = True
            return None

    def translator_local(self):
        return os.path.exists(os.path.join(NLLB_DIR, "model.bin"))

    def translate_plain(self, text, src, tgt, local=False):
        try:
            from sv import glossary
            masked, found = glossary.protect(text)
        except Exception:
            masked, found = text, {}
        if found and src != tgt:                                  # общий словарь: «не переводить» и свои замены
            return glossary.restore(self._translate_plain(masked, src, tgt, local), found)
        return self._translate_plain(text, src, tgt, local)

    def _translate_plain(self, text, src, tgt, local=False):
        r = None if local else self._online_tr(text, src, tgt)
        if r is not None:
            return r
        self._ensure(False)
        s_code, t_code = LANGS[src][1], LANGS[tgt][1]
        out = []
        for sent in self._sentences(text):
            toks = [s_code] + self.sp.encode(sent, out_type=str) + ["</s>"]
            res = self.nllb.translate_batch([toks], target_prefix=[[t_code]], beam_size=2, max_decoding_length=200)
            hyp = res[0].hypotheses[0]
            if hyp and hyp[0] == t_code:
                hyp = hyp[1:]
            out.append(self.sp.decode(hyp))
        return " ".join(out)

    def translate_aligned(self, text, src, tgt):
        """Перевод + список (слово перевода, слово оригинала) по вниманию модели; слово оригинала может быть None."""
        r = self._online_tr(text, src, tgt)
        if r is not None:
            return r, [(w, None) for w in r.split()]
        self._ensure(False)
        s_code, t_code = LANGS[src][1], LANGS[tgt][1]
        pairs, parts = [], []
        for sent in self._sentences(text):
            toks = self.sp.encode(sent, out_type=str)
            source = [s_code] + toks + ["</s>"]
            kw = dict(target_prefix=[[t_code]], beam_size=2, max_decoding_length=200)
            try:
                res = self.nllb.translate_batch([source], return_attention=True, **kw)
            except TypeError:
                res = self.nllb.translate_batch([source], **kw)
            r = res[0]
            hyp = list(r.hypotheses[0])
            skip = 1 if hyp and hyp[0] == t_code else 0
            att = None
            try:
                a = getattr(r, "attention", None)
                if a:
                    a = a[0]
                if a and len(a) in (len(hyp), len(hyp) - skip):
                    att = a
            except Exception:
                att = None
            offset = len(hyp) - len(att) if att else 0
            s_groups = self._words(toks)
            s_words = [self.sp.decode([toks[i] for i in g]).strip() for g in s_groups]
            tok2word = {}
            for wi, g in enumerate(s_groups):
                for i in g:
                    tok2word[i + 1] = wi                  # +1: в начале стоит код языка
            for g in self._words(hyp, skip):
                tw = self.sp.decode([hyp[i] for i in g]).strip()
                if not tw:
                    continue
                ow = None
                if att:
                    vec = {}
                    for i in g:
                        row = i - offset
                        if 0 <= row < len(att):
                            for j, v in enumerate(att[row]):
                                if j in tok2word:
                                    vec[j] = vec.get(j, 0.0) + float(v)
                    if vec:
                        ow = s_words[tok2word[max(vec, key=vec.get)]]
                pairs.append((tw, ow))
            parts.append(self.sp.decode(hyp[skip:]))
        return " ".join(parts), pairs

    def reverse_word(self, word, src, tgt):
        """Запасной способ для подсказки: перевести слово субтитров обратно на язык оригинала."""
        key = (word, src, tgt)
        if key not in self.rev_cache:
            w = re.sub(r"^[^\w]+|[^\w]+$", "", word) or word
            self.rev_cache[key] = self.translate_plain(w, tgt, src).strip(" .!?…")
        return self.rev_cache[key]

HUB = ModelHub()
NLLB_DL = {"busy": False, "pct": 0, "error": ""}      # загрузка модели перевода по просьбе ScreenTranslator

# ---------------------------------------------------------------- нейросетевые голоса
def neural_list(lang):
    return NEURAL_VOICES.get(lang, [])

def neural_id(lang):
    lst = neural_list(lang)
    if not lst:
        return None
    for label, mid in lst:
        if label == CFG.get("voice"):
            return mid
    return lst[0][1]

def neural_root():
    """Папка голосов. Нейроголос не читает пути с русскими буквами (имя пользователя Windows), поэтому тогда — C:\\Users\\Public."""
    try:
        NEURAL_DIR.encode("ascii")
        return NEURAL_DIR
    except UnicodeEncodeError:
        return os.path.join(os.environ.get("PUBLIC") or r"C:\Users\Public", "Babelo", "voices")

def neural_dir(mid):
    return os.path.join(neural_root(), mid)

def _voice_ok(d, mid):
    return (os.path.exists(os.path.join(d, mid + ".onnx")) and os.path.exists(os.path.join(d, "tokens.txt"))
            and os.path.isdir(os.path.join(d, "espeak-ng-data")))

def neural_ready(mid):
    d = neural_dir(mid)
    if not _voice_ok(d, mid):
        old = os.path.join(NEURAL_DIR, mid)
        if neural_root() != NEURAL_DIR and _voice_ok(old, mid):          # голос скачан раньше в папку с русскими буквами
            import shutil
            try:
                shutil.copytree(old, d, dirs_exist_ok=True)
                log("голос %s перенесён в %s" % (mid, d))
            except Exception as e:
                log("перенос голоса: %s" % e)
    return _voice_ok(d, mid)

def download_neural(mid, progress, cancel):
    """Скачивает голос (архив ~60 МБ) с GitHub: с докачкой и прогрессом."""
    import requests, tarfile, shutil
    if neural_ready(mid):
        return
    os.makedirs(neural_root(), exist_ok=True)
    url = "https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/vits-piper-%s.tar.bz2" % mid
    try:                                                   # сначала своя копия, потом оригинал
        from sv import mirror
        url = mirror.pick([mirror.asset_url("k2-fsa/sherpa-onnx/tts-models", "vits-piper-%s.tar.bz2" % mid), url])
    except Exception:
        pass
    part = os.path.join(neural_root(), mid + ".tar.bz2.part")
    title = "Голос %s" % mid
    attempts = 0
    while True:
        if cancel.is_set():
            raise Cancelled()
        have = os.path.getsize(part) if os.path.exists(part) else 0
        try:
            hdr = {"User-Agent": "Babelo/2"}
            if have:
                hdr["Range"] = "bytes=%d-" % have
            with requests.get(url, headers=hdr, stream=True, timeout=(20, 40), allow_redirects=True) as r:
                if r.status_code == 416:
                    break
                r.raise_for_status()
                if have and r.status_code != 206:
                    have = 0
                total = have + int(r.headers.get("Content-Length") or 0)
                last = 0.0
                with open(part, "ab" if have else "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        if cancel.is_set():
                            raise Cancelled()
                        f.write(chunk)
                        have += len(chunk)
                        if time.time() - last > 0.4:
                            last = time.time()
                            progress("%s: %d%% (%d из %d МБ)" % (title, have * 100 // max(total, 1), have >> 20, total >> 20),
                                     have / float(max(total, 1)))
            break
        except Cancelled:
            raise
        except Exception as e:
            attempts += 1
            if attempts >= 6:
                raise
            log("обрыв связи при загрузке голоса: %s — продолжаю (попытка %d)" % (str(e)[:80], attempts))
            time.sleep(3)
    progress("%s: распаковываю…" % title, None)
    tmp = os.path.join(neural_root(), "_unpack_" + mid)
    shutil.rmtree(tmp, ignore_errors=True)
    with tarfile.open(part, "r:bz2") as tf:
        base = os.path.realpath(tmp)
        for m in tf.getmembers():
            if not os.path.realpath(os.path.join(tmp, m.name)).startswith(base):
                raise RuntimeError("небезопасный архив голоса")
        tf.extractall(tmp)
    src = os.path.join(tmp, "vits-piper-" + mid)
    if not os.path.isdir(src):
        subs = os.listdir(tmp)
        src = os.path.join(tmp, subs[0]) if subs else src
    dst = neural_dir(mid)
    shutil.rmtree(dst, ignore_errors=True)
    os.replace(src, dst)
    shutil.rmtree(tmp, ignore_errors=True)
    try:
        os.remove(part)
    except OSError:
        pass
    if not neural_ready(mid):
        raise RuntimeError("в архиве голоса нет нужных файлов")
    progress("%s: готово ✓" % title, 1.0)

def _short_path(p):
    """Короткий ASCII-путь Windows (8.3); если не получилось — как есть."""
    try:
        buf = ctypes.create_unicode_buffer(520)
        n = ctypes.windll.kernel32.GetShortPathNameW(p, buf, 520)
        return buf.value if n else p
    except Exception:
        return p

def _neural_variant(d, mid, v):
    """Четыре способа передать голосу пути: библиотека фонем на Windows капризна к ним."""
    model, tokens, data = os.path.join(d, mid + ".onnx"), os.path.join(d, "tokens.txt"), os.path.join(d, "espeak-ng-data")
    if v == 1:
        return tuple(x.replace("\\", "/") for x in (model, tokens, data))
    if v == 2:
        return _short_path(model), _short_path(tokens), _short_path(data)
    if v == 3:
        os.chdir(d)                                              # относительные пути, как в примерах sherpa-onnx
        return mid + ".onnx", "tokens.txt", "espeak-ng-data"
    return model, tokens, data

def neural_worker_log_path():
    return os.path.join(DATA, "neural_worker.log")

def neural_worker_main(port):
    """Отдельный процесс озвучки: sherpa-onnx живёт здесь, чтобы не конфликтовать с остальными моделями программы."""
    import socket, wave
    import sherpa_onnx
    sock = socket.create_connection(("127.0.0.1", port))
    f = sock.makefile("rwb")
    cache, best = {}, {}
    ver = str(getattr(sherpa_onnx, "__version__", "0"))
    too_new = ver.split(".")[0].isdigit() and int(ver.split(".")[0]) >= 2      # в версии 2.x убран модуль фонем: Piper молчит
    for line in f:
        try:
            req = json.loads(line.decode("utf-8"))
            d, mid = req["dir"], req["id"]
            if too_new:
                raise RuntimeError("установлена библиотека озвучки sherpa-onnx %s: в версии 2.x убраны фонемы, нужен 1.x (пересоберите программу)" % ver)
            audio, notes = None, []
            for v in [best.get(d, 0)] + [x for x in range(4) if x != best.get(d, 0)]:
                try:
                    if (d, v) not in cache:
                        model, tokens, data = _neural_variant(d, mid, v)
                        cfg = sherpa_onnx.OfflineTtsConfig(model=sherpa_onnx.OfflineTtsModelConfig(
                            vits=sherpa_onnx.OfflineTtsVitsModelConfig(model=model, lexicon="", data_dir=data, tokens=tokens),
                            num_threads=int(req.get("threads", 2)), debug=False, provider="cpu"))
                        cache[(d, v)] = sherpa_onnx.OfflineTts(cfg)
                    a = cache[(d, v)].generate(req["text"], sid=int(req.get("sid", 0)), speed=float(req.get("speed", 1.0)))
                    if len(a.samples) > 0 and int(a.sample_rate) > 0:
                        audio, best[d] = a, v
                        break
                    notes.append("способ %d: пустой звук" % v)
                except Exception as e:
                    notes.append("способ %d: %s" % (v, str(e)[:100]))
            if audio is None:
                names = ("phontab", "phondata", "phonindex", "intonations", "ru_dict")
                dd = os.path.join(d, "espeak-ng-data")
                have = {n: os.path.exists(os.path.join(dd, n)) for n in names}
                tail = ""
                try:
                    with open(neural_worker_log_path(), "rb") as lf:
                        lf.seek(0, 2)
                        lf.seek(max(0, lf.tell() - 700))
                        tail = lf.read().decode("utf-8", "replace")
                except Exception:
                    pass
                raise RuntimeError("голос не вернул звук. sherpa-onnx %s; %s; файлы данных: %s; в папке данных %d элементов; "
                                   "вывод библиотеки: %s" % (getattr(sherpa_onnx, "__version__", "?"), "; ".join(notes), have,
                                                             len(os.listdir(dd)) if os.path.isdir(dd) else -1, tail.strip()[-500:]))
            x = np.clip(np.asarray(audio.samples, dtype=np.float32) * float(req.get("gain", 1.0)), -1.0, 1.0)
            with wave.open(req["out"], "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(int(audio.sample_rate))
                w.writeframes((x * 32767).astype("<i2").tobytes())
            reply = {"ok": True}
        except Exception as e:
            reply = {"ok": False, "error": str(e)[:1500]}
        f.write((json.dumps(reply) + "\n").encode("utf-8"))
        f.flush()

class NeuralWorker:
    """Клиент отдельного процесса озвучки. Запускается при первой фразе, закрывается вместе с программой."""
    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None
        self.f = None
        self.sock = None

    def close(self):
        for o in (self.f, self.sock):
            try:
                o.close()
            except Exception:
                pass
        self.f = self.sock = None
        if self.proc is not None:
            try:
                self.proc.kill()
            except Exception:
                pass
        self.proc = None

    def _start(self):
        import socket
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        port = srv.getsockname()[1]
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--neural-worker", str(port)]
        else:
            cmd = [sys.executable, os.path.abspath(__file__), "--neural-worker", str(port)]
        self.proc = subprocess.Popen(cmd, creationflags=0x08000000)
        srv.settimeout(90)
        self.sock, _ = srv.accept()
        srv.close()
        self.sock.settimeout(120)
        self.f = self.sock.makefile("rwb")

    def synth(self, d, mid, text, speed, gain, threads, out):
        with self.lock:
            for attempt in (1, 2):
                try:
                    if self.proc is None or self.proc.poll() is not None or self.f is None:
                        self.close()
                        self._start()
                    req = {"dir": d, "id": mid, "text": text, "speed": speed, "gain": gain, "threads": threads, "out": out}
                    self.f.write((json.dumps(req) + "\n").encode("utf-8"))
                    self.f.flush()
                    line = self.f.readline()
                    if not line:
                        raise OSError("процесс озвучки закрылся")
                    r = json.loads(line.decode("utf-8"))
                    if not r.get("ok"):
                        raise RuntimeError(r.get("error") or "ошибка озвучки")
                    return
                except (OSError, ValueError) as e:
                    self.close()
                    if attempt == 2:
                        raise RuntimeError("нейроголос: %s" % e)

NEURAL = NeuralWorker()

# ---------------------------------------------------------------- озвучка
_mci = None

def mci(cmd):
    global _mci
    if _mci is None:
        _mci = ctypes.windll.winmm.mciSendStringW
    buf = ctypes.create_unicode_buffer(256)
    err = _mci(cmd, buf, 255, 0)
    return err, buf.value

def mci_open(path, alias, volume):
    wav = path.lower().endswith(".wav")
    err, _ = mci('open "%s" type %s alias %s' % (path, "waveaudio" if wav else "mpegvideo", alias))
    if err:
        raise RuntimeError("не удалось открыть звук (MCI %d)" % err)
    if not wav:
        mci("setaudio %s volume to %d" % (alias, max(0, min(1000, int(volume) * 10))))

def play_mp3(path, volume, stop_evt):
    alias = "bab%d" % (time.time_ns() % 10 ** 9)
    mci_open(path, alias, volume)
    try:
        mci("play " + alias)
        time.sleep(0.15)
        t0 = time.time()
        while time.time() - t0 < 60 and not stop_evt.is_set():
            _, mode = mci("status %s mode" % alias)
            if mode != "playing":
                break
            time.sleep(0.05)
    finally:
        mci("stop " + alias)
        mci("close " + alias)

def sapi_rate(pct):
    return max(-10, min(10, round(10 * math.log(max(int(pct), 10) / 100.0, 3))))

def play_mp3_async(path, volume):
    alias = "bab%d" % (time.time_ns() % 10 ** 9)
    if not os.path.exists(path) or os.path.getsize(path) < 200:
        raise RuntimeError("файл озвучки пустой")
    mci_open(path, alias, volume)
    err, _ = mci("play " + alias)
    if err:
        mci("close " + alias)
        raise RuntimeError("не удалось проиграть звук (MCI %d)" % err)
    return alias

def mp3_playing(alias):
    _, mode = mci("status %s mode" % alias)
    return mode == "playing"

def mp3_close(alias):
    mci("stop " + alias)
    mci("close " + alias)

EDGE_SLOT = threading.Semaphore(3)
EDGE_FAILS = [0]
EDGE_PAUSE = [0.0]                                      # до какого момента онлайн-голос не трогаем (после подряд идущих отказов)

class Tts:
    """Голос Windows (SAPI, офлайн) или Edge (онлайн, качественнее). Один объект — на один поток."""
    def __init__(self):
        self.sapi = None
        self.alias = None

    def _sapi(self):
        if self.sapi is None:
            import win32com.client
            self.sapi = win32com.client.Dispatch("SAPI.SpVoice")
        return self.sapi

    def _prepare(self, lang, pct):
        sp = self._sapi()
        voices = sp.GetVoices()
        chosen = None
        want = CFG.get("voice", "")
        for i in range(voices.Count):
            v = voices.Item(i)
            if want and v.GetDescription() == want:
                chosen = v
                break
        if chosen is None:
            prim = LANGS[lang][2]
            for i in range(voices.Count):
                v = voices.Item(i)
                try:
                    lid = int(v.GetAttribute("Language").split(";")[0], 16)
                except Exception:
                    continue
                if (lid & 0x3FF) == prim:
                    chosen = v
                    break
            if chosen is None:
                log("В Windows нет голоса для языка «%s»: Параметры → Время и язык → Речь" % LANGS[lang][0])
        if chosen is not None:
            sp.Voice = chosen
        sp.Rate = sapi_rate(pct)
        sp.Volume = int(CFG["volume"])
        return sp

    def edge_file(self, text, lang, pct):
        import edge_tts
        names = LANGS[lang][3]
        voice = CFG.get("voice", "") if CFG.get("voice", "") in names else names[0]
        path = os.path.join(tempfile.gettempdir(), "babelo_%d.mp3" % time.time_ns())
        rate = "%+d%%" % max(-50, min(100, int(pct) - 100))

        async def gen():
            await asyncio.wait_for(edge_tts.Communicate(text, voice, rate=rate).save(path), 10)
        last = None
        if time.time() < EDGE_PAUSE[0]:
            raise RuntimeError("Edge временно отключён после отказов — говорит запасной голос")
        with EDGE_SLOT:                                    # не больше двух запросов сразу: иначе сервер начинает отказывать
            for k in range(2):
                try:
                    asyncio.run(gen())
                    if os.path.exists(path) and os.path.getsize(path) > 200:
                        EDGE_FAILS[0] = 0
                        return path
                    last = RuntimeError("пустой ответ")
                except Exception as e:
                    last = e
                try:
                    os.remove(path)
                except Exception:
                    pass
                time.sleep(0.4 * (k + 1))
        EDGE_FAILS[0] += 1
        if EDGE_FAILS[0] >= 2:                                  # онлайн-голос не отвечает: 3 минуты не мучаем сеть и говорим голосом Windows
            EDGE_PAUSE[0] = time.time() + 180
            EDGE_FAILS[0] = 0
            log("Edge-голос не отвечает — 3 минуты говорит запасной голос")
        raise RuntimeError("Edge: %s" % (last or "нет ответа"))

    def neural_file(self, text, lang, pct):
        mid = neural_id(lang)
        if not mid:
            raise RuntimeError("для этого языка нет нейросетевого голоса")
        if not neural_ready(mid):
            raise RuntimeError("голос %s ещё не скачан" % mid)
        path = os.path.join(tempfile.gettempdir(), "babelo_%d.wav" % time.time_ns())
        gain = max(0.0, min(1.5, int(CFG["volume"]) / 100.0))
        NEURAL.synth(neural_dir(mid), mid, text, max(0.5, min(2.5, int(pct) / 100.0)), gain, max(1, int(CFG["threads"]) // 2), path)
        return path

    def prefile(self, text, lang, pct):
        """Звуковой файл заранее (Edge или нейроголос); None — говорит голос Windows."""
        eng = CFG["engine"]
        try:
            if eng == "edge":
                return self.edge_file(text, lang, pct)
            if eng == "neural":
                return self.neural_file(text, lang, pct)
        except Exception as e:
            log("озвучка (%s): %s" % (eng, e))
            if eng == "edge":                              # онлайн-голос не отвечает: пробуем нейроголос, иначе голос Windows
                try:
                    return self.neural_file(text, lang, pct)
                except Exception:
                    pass
        return None

    def speak(self, text, lang, stop_evt, pct=None):
        """Говорит и ждёт конца."""
        pct = int(pct or CFG["speed"])
        if CFG["engine"] == "neural":
            try:
                path = self.neural_file(text, lang, pct)
                try:
                    play_mp3(path, int(CFG["volume"]), stop_evt)
                finally:
                    try:
                        os.remove(path)
                    except Exception:
                        pass
                return
            except Exception as e:
                log("Нейроголос недоступен (%s), говорю голосом Windows" % e)
        if CFG["engine"] == "edge":
            try:
                path = self.edge_file(text, lang, pct)
                try:
                    play_mp3(path, int(CFG["volume"]), stop_evt)
                finally:
                    try:
                        os.remove(path)
                    except Exception:
                        pass
                return
            except Exception as e:
                log("Edge недоступен (%s), говорю голосом Windows" % e)
        sp = self._prepare(lang, pct)
        sp.Speak(text, 1)                                  # асинхронно, ждём сами
        while not sp.WaitUntilDone(80):
            if stop_evt.is_set():
                sp.Speak("", 3)
                break

    def say_now(self, text, lang, pct, mp3=None):
        """Начинает говорить сразу и не ждёт (для режимов с перемоткой видео)."""
        self.stop_now()
        self.t_start = time.time()
        if mp3:
            try:
                self.alias = play_mp3_async(mp3, int(CFG["volume"]))
                return
            except Exception as e:
                log("звук не проигрался (%s) — говорю голосом Windows" % e)
                self.alias = None
        for attempt in (1, 2):
            try:
                sp = self._prepare(lang, pct)
                sp.Speak(text, 3)                          # асинхронно, предыдущую фразу обрезает
                return
            except Exception as e:
                log("голос Windows (попытка %d): %s" % (attempt, e))
                self.sapi = None                           # пересоздаём голос: сбой COM бывает разовым
                try:
                    com_init()
                except Exception:
                    pass
        raise RuntimeError("ни один голос не смог заговорить")

    def busy(self):
        try:
            if time.time() - getattr(self, "t_start", time.time()) > 45:
                self.stop_now()                            # фраза «зависла» — освобождаем голос, чтобы озвучка не вставала
                self.t_start = time.time()
                return False
            if self.alias:
                return mp3_playing(self.alias)
            if self.sapi is not None:
                return not self.sapi.WaitUntilDone(0)
        except Exception:
            pass
        return False

    def wait_done(self, stop_evt, timeout=30):
        t0 = time.time()
        while time.time() - t0 < timeout and not stop_evt.is_set() and self.busy():
            time.sleep(0.05)

    def stop_now(self):
        try:
            if self.alias:
                mp3_close(self.alias)
                self.alias = None
            if self.sapi is not None:
                self.sapi.Speak("", 3)
        except Exception:
            pass

def list_sapi_voices(lang):
    try:
        import win32com.client
        voices = win32com.client.Dispatch("SAPI.SpVoice").GetVoices()
        prim = LANGS[lang][2]
        match, other = [], []
        for i in range(voices.Count):
            v = voices.Item(i)
            d = v.GetDescription()
            try:
                lid = int(v.GetAttribute("Language").split(";")[0], 16)
                (match if (lid & 0x3FF) == prim else other).append(d)
            except Exception:
                other.append(d)
        return match or other
    except Exception:
        return []

# ---------------------------------------------------------------- заглушение оригинала
# ---------------------------------------------------------------- отделение голоса от музыки и шума (модель HT-Demucs, ONNX)
SEP_URL = "https://huggingface.co/StemSplitio/htdemucs-onnx/resolve/main/htdemucs_fp16weights.onnx"
SEP_DIR = os.path.join(MODELS_DIR, "sep")
SEP_FILE = os.path.join(SEP_DIR, "htdemucs_fp16weights.onnx")

def sep_ready():
    try:
        return os.path.exists(SEP_FILE) and os.path.getsize(SEP_FILE) > (100 << 20)
    except OSError:
        return False

def download_sep(progress, cancel):
    """Скачивает модель разделения звука (~170 МБ): с докачкой и прогрессом."""
    import requests
    if sep_ready():
        return
    os.makedirs(SEP_DIR, exist_ok=True)
    part = SEP_FILE + ".part"
    sep_url_cache = []
    attempts = 0
    while True:
        if cancel.is_set():
            raise Cancelled()
        have = os.path.getsize(part) if os.path.exists(part) else 0
        try:
            hdr = {"User-Agent": "VideoTranslation/2"}
            if have:
                hdr["Range"] = "bytes=%d-" % have
            if not sep_url_cache:
                try:
                    from sv import mirror
                    sep_url_cache.append(mirror.pick([mirror.asset_url("StemSplitio/htdemucs-onnx", "htdemucs_fp16weights.onnx"), SEP_URL]))
                except Exception:
                    sep_url_cache.append(SEP_URL)
            with requests.get(sep_url_cache[0], headers=hdr, stream=True, timeout=(20, 40), allow_redirects=True) as r:
                if r.status_code == 416:
                    break
                r.raise_for_status()
                if have and r.status_code != 206:
                    have = 0
                total = have + int(r.headers.get("Content-Length") or 0)
                last = 0.0
                with open(part, "ab" if have else "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        if cancel.is_set():
                            raise Cancelled()
                        f.write(chunk)
                        have += len(chunk)
                        if time.time() - last > 0.4:
                            last = time.time()
                            progress("Модель разделения звука: %d%% (%d из %d МБ)" % (have * 100 // max(total, 1), have >> 20, total >> 20),
                                     have / float(max(total, 1)))
            break
        except Cancelled:
            raise
        except Exception as e:
            attempts += 1
            if attempts >= 6:
                raise
            log("обрыв связи при загрузке модели разделения: %s — продолжаю (попытка %d)" % (str(e)[:80], attempts))
            time.sleep(3)
    os.replace(part, SEP_FILE)
    progress("Модель разделения звука скачана ✓", 1.0)

def _resample2(x, sr_from, sr_to):
    """x: (каналы, отсчёты). Линейная передискретизация (для оценки голоса её достаточно)."""
    if sr_from == sr_to or x.shape[1] == 0:
        return x
    n_to = int(round(x.shape[1] * sr_to / float(sr_from)))
    pos = np.linspace(0, x.shape[1] - 1, n_to)
    base = np.arange(x.shape[1])
    return np.stack([np.interp(pos, base, ch).astype(np.float32) for ch in x])

class Separator:
    """HT-Demucs в формате ONNX: вход — стерео 44,1 кГц отрезками по 7,8 с, выход — барабаны, бас, прочее, голос.
    Нужен только голос: «фон» = исходный звук минус голос (музыка, шум, эффекты остаются как были)."""
    SEG = 343980
    SR = 44100

    def __init__(self):
        self.sess = None
        self.inp = self.out = None

    def load(self, threads):
        if self.sess is not None:
            return
        import onnxruntime as ort
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(2, int(threads))
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        self.sess = ort.InferenceSession(SEP_FILE, so, providers=["CPUExecutionProvider"])
        self.inp = self.sess.get_inputs()[0].name
        self.out = self.sess.get_outputs()[0].name

    def release(self):
        self.sess = None
        gc.collect()

    def vocals(self, stereo, sr, progress=None, cancel=None):
        """stereo: (отсчёты, 2) float32 на частоте sr. Возвращает голос той же формы."""
        n0 = stereo.shape[0]
        x = _resample2(np.ascontiguousarray(stereo.T.astype(np.float32)), sr, self.SR)
        n, seg = x.shape[1], self.SEG
        stride = int(seg * 0.75)                                  # перекрытие 25 %, как в самом Demucs
        w = np.concatenate([np.arange(1, seg // 2 + 1), np.arange(seg - seg // 2, 0, -1)]).astype(np.float32)
        w /= w.max()
        out = np.zeros((2, n), np.float32)
        wsum = np.zeros(n, np.float32)
        offs, o = [], 0
        while True:
            offs.append(o)
            if o + seg >= n:
                break
            o += stride
        for i, off in enumerate(offs):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            chunk = x[:, off:off + seg]
            valid = chunk.shape[1]
            if valid < seg:
                chunk = np.pad(chunk, ((0, 0), (0, seg - valid)))
            y = self.sess.run([self.out], {self.inp: chunk[None].astype(np.float32)})[0]
            y = np.asarray(y)[0, 3, :, :valid]                   # порядок: барабаны, бас, прочее, голос
            out[:, off:off + valid] += y * w[:valid]
            wsum[off:off + valid] += w[:valid]
            if progress:
                progress((i + 1) / float(len(offs)))
        out /= np.maximum(wsum, 1e-6)
        v = _resample2(out, self.SR, sr)
        if v.shape[1] < n0:
            v = np.pad(v, ((0, 0), (0, n0 - v.shape[1])))
        return np.ascontiguousarray(v[:, :n0].T)

SEP = Separator()

class BgPlayer:
    """Играет «фон» (звук без голоса) через устройство воспроизведения по умолчанию; положение подстраивается под видео."""
    def __init__(self, audio, sr):
        self.audio, self.sr = audio.astype(np.float32), int(sr)
        self.idx = 0
        self.playing = False
        self.p = None
        self.stream = None
        self.lat = 0.0

    def start(self, first_idx):
        import pyaudiowpatch as pa
        self.pa = pa
        self.p = pa.PyAudio()
        wasapi = self.p.get_host_api_info_by_type(pa.paWASAPI)
        dev = self.p.get_device_info_by_index(wasapi["defaultOutputDevice"])
        self.stream = self.p.open(format=pa.paFloat32, channels=2, rate=self.sr, output=True,
                                  output_device_index=dev["index"], frames_per_buffer=int(self.sr * 0.03),
                                  stream_callback=self._cb)
        try:
            self.lat = float(self.stream.get_output_latency())
        except Exception:
            self.lat = 0.08
        self.idx = int(first_idx + self.lat * self.sr)
        self.stream.start_stream()

    def _cb(self, in_data, frames, time_info, status):
        out = np.zeros((frames, 2), np.float32)
        if self.playing:
            i = self.idx
            self.idx = i + frames
            lo = max(0, i)
            seg = self.audio[lo:i + frames]
            if len(seg):
                out[lo - i: lo - i + len(seg)] = seg
        return (out.tobytes(), self.pa.paContinue)

    def sync(self, want_idx):
        want = int(want_idx + self.lat * self.sr)
        if abs(self.idx - want) > 0.25 * self.sr:                  # разошлись больше чем на 0,25 с — подтягиваем
            self.idx = want

    def stop(self):
        try:
            if self.stream is not None:
                self.stream.stop_stream()
                self.stream.close()
            if self.p is not None:
                self.p.terminate()
        except Exception:
            pass
        self.stream = self.p = None

class Muter:
    """Выключает звук ВСЕХ других программ на время озвучки (звук самого Video Translation остаётся)."""
    def __init__(self):
        self.ids = set()

    def _sessions(self):
        from pycaw.pycaw import AudioUtilities
        return AudioUtilities.GetAllSessions()

    def _save(self):
        try:
            if self.ids:
                with open(MUTED_FILE, "w", encoding="utf-8") as f:
                    json.dump(sorted(self.ids), f)
            elif os.path.exists(MUTED_FILE):
                os.remove(MUTED_FILE)
        except Exception:
            pass

    def mute(self):
        try:
            me = os.getpid()
            for s in self._sessions():
                try:
                    if s.ProcessId == me:
                        continue
                    v = s.SimpleAudioVolume
                    if not v.GetMute():
                        v.SetMute(1, None)
                        self.ids.add(s.Identifier)
                except Exception:
                    continue
            self._save()
        except Exception as e:
            log("не удалось заглушить оригинал: %s" % e)

    def restore(self):
        if not self.ids:
            return
        try:
            n = 0
            for s in self._sessions():
                try:
                    if s.Identifier in self.ids:
                        s.SimpleAudioVolume.SetMute(0, None)
                        n += 1
                except Exception:
                    pass
            if n < len(self.ids):
                log("звук других программ: возвращено %d из %d (остальные сессии закрылись)" % (n, len(self.ids)))
        except Exception as e:
            log("не удалось вернуть звук: %s" % e)
        finally:
            self.ids.clear()
            self._save()

    def recover(self):
        """После аварийного закрытия: вернуть звук тому, что осталось заглушённым."""
        try:
            with open(MUTED_FILE, encoding="utf-8") as f:
                self.ids = set(json.load(f))
        except Exception:
            return
        self.restore()

# ---------------------------------------------------------------- общая громкость и управление плеером
class MasterMute:
    """Выключает звук колонок целиком. Запись звука компьютера (loopback) при этом продолжает всё слышать."""
    def _endpoint(self):
        from pycaw.pycaw import AudioUtilities
        dev = AudioUtilities.GetSpeakers()
        try:
            return dev.EndpointVolume                      # новые версии pycaw
        except Exception:
            pass
        from pycaw.pycaw import IAudioEndpointVolume
        from comtypes import CLSCTX_ALL
        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return ctypes.cast(iface, ctypes.POINTER(IAudioEndpointVolume))

    def info(self):
        """Для журнала: выключен ли звук колонок и какая громкость (чтобы понять, почему не слышно озвучку)."""
        try:
            ep = self._endpoint()
            return "общий звук %s, громкость %d %%" % ("ВЫКЛЮЧЕН" if ep.GetMute() else "включён", int(round(ep.GetMasterVolumeLevelScalar() * 100)))
        except Exception as e:
            return "общий звук: не удалось узнать (%s)" % e

    def set(self, mute):
        try:
            ep = self._endpoint()
            if mute:
                if ep.GetMute():
                    return False                           # пользователь сам выключил звук — не трогаем
                ep.SetMute(1, None)
                with open(MASTER_FILE, "w") as f:
                    f.write("1")
            else:
                if os.path.exists(MASTER_FILE):
                    ep.SetMute(0, None)
                    os.remove(MASTER_FILE)
            return True
        except Exception as e:
            log("общий звук: %s" % e)
            return False

    def recover(self):
        if os.path.exists(MASTER_FILE):
            self.set(False)

class Bridge:
    """Состояние видео и команды (пауза, пуск, перемотка) через расширение Video Translation в браузере.
    Каждая вкладка присылает своё состояние отдельно; программа «прикрепляется» к той вкладке и тому видео, которое переводит,
    команды уходят только туда, а появление другого играющего видео (новая вкладка, следующее видео) замечается."""
    def __init__(self):
        self.lock = threading.Lock()
        self.tabs = {}              # id вкладки -> {"state": ..., "t": время}
        self.cmds = []
        self.done = set()
        self.next_id = 1
        self.results = {}
        self.pinned = None
        self.pinned_vkey = None
        self.session = int(time.time() * 1000) % 1000000007

    def update(self, st):
        tid = str(st.get("tab") or "legacy")
        ack = int(st.get("ack") or 0)
        with self.lock:
            now = time.time()
            self.tabs[tid] = {"state": st, "t": now}
            for k in [k for k, v in self.tabs.items() if now - v["t"] > 120]:
                del self.tabs[k]
            for c in self.cmds:
                if c["tab"] in (None, tid) and c["id"] <= ack:
                    self.done.add(c["id"])
            self.cmds = [c for c in self.cmds if c["id"] not in self.done]
            if len(self.done) > 1000:
                self.done = set(sorted(self.done)[-300:])
            for c in self.cmds:
                if c["tab"] in (None, tid) and c["id"] > ack:
                    return c
            return None

    def _best(self, now):
        fresh = [(k, v) for k, v in self.tabs.items() if now - v["t"] < 1.5]
        if not fresh:
            return None
        playing = [x for x in fresh if x[1]["state"].get("playing")]
        return max(playing or fresh, key=lambda x: x[1]["t"])[0]

    def active(self):
        with self.lock:
            now = time.time()
            k = self.pinned if self.pinned is not None else self._best(now)
            v = self.tabs.get(k) if k is not None else None
            if v is None or now - v["t"] >= 1.5:
                return None
            return v["state"], v["t"], k

    def fresh(self):
        return self.active() is not None

    def ad_active(self):
