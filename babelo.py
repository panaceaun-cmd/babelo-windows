# -*- coding: utf-8 -*-
"""
Babelo для Windows — живой перевод любого звука, который играет на компьютере.
F10: первое нажатие — перевод включён; ещё раз — выезжает меню; два раза подряд — полный перезапуск программы (Esc выключает перевод).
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
    print("Babelo работает только в Windows")
    sys.exit(1)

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
WHISPER_SIZES = ["tiny", "base", "small", "medium", "large-v3"]
TEST_PHRASE = {"ru": "Привет! Это проверка голоса Babelo.", "en": "Hello! This is a Babelo voice test."}

DEFAULTS = {"target": "ru", "source": "auto", "whisper": "small", "phrase_sec": 5, "pause_ms": 400,
            "speed": 100, "volume": 100, "mute_original": True, "engine": "sapi", "voice": "", "threads": 4, "github_token": "",
            "mode": "continuous", "pause_s": 2, "repeats": 1, "block_sec": 60, "subs": "translated",
            "esc_stops": True, "orig_vol": 15, "text_src": "auto", "ext_prompted": False,
            "br_home": "https://www.google.com", "br_auto": True, "br_remember": True,
            "br_mode": "full", "br_which": "auto", "br_search": "google", "br_ask_dir": True, "br_dl_dir": "",
            "br_adblock": True, "br_adv": True, "voice_by": {}, "geom": {}, "pause_speech": False, "speed_hint": True,
            "autostart": True, "br_bar": True, "shortcuts_done": False}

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
_LAST_LOGGED = {k: v for k, v in CFG.items() if not isinstance(v, (dict, list))}
APP_REF = None
_SAVE_LOCK = threading.Lock()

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
    """Скачивает файлы модели с huggingface.co: с докачкой, с прогрессом, без tqdm и без Xet (они у вас зависали)."""
    import requests, fnmatch, urllib.parse
    headers = {"User-Agent": "Babelo/2"}
    progress("%s: связываюсь с huggingface.co…" % title, None)
    r = requests.get("https://huggingface.co/api/models/%s" % repo, params={"blobs": "true"}, headers=headers, timeout=30)
    r.raise_for_status()
    files = [(s["rfilename"], int(s.get("size") or 0)) for s in r.json().get("siblings", [])
             if any(fnmatch.fnmatch(s["rfilename"], p) for p in patterns)]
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
                url = "https://huggingface.co/%s/resolve/main/%s" % (repo, urllib.parse.quote(name))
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
    """(номер последней сборки, файл Babelo-windows.zip) из последнего релиза на GitHub."""
    import requests
    r = requests.get("https://api.github.com/repos/%s/releases/latest" % UPDATE_REPO, headers=gh_headers(), timeout=20)
    if r.status_code == 404:
        raise RuntimeError("релизы недоступны: репозиторий закрытый. Сделайте его публичным "
                           "(Settings → Change visibility) или впишите токен GitHub в окне программы")
    r.raise_for_status()
    j = r.json()
    m = re.search(r"(\d+)\s*$", j.get("tag_name", ""))
    build = int(m.group(1)) if m else 0
    asset = next((a for a in j.get("assets", []) if a["name"] == "Babelo-windows.zip"), None)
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
    Get-Process -Name Babelo -ErrorAction SilentlyContinue | Where-Object { $_.Id -ne $PID } | Stop-Process -Force -ErrorAction SilentlyContinue
}
try {
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
} catch {}
$host.UI.RawUI.WindowTitle = "Обновление Babelo — не закрывайте это окно"
Write-Host ""
Write-Host "  Обновляю Babelo. Это займёт 1-2 минуты, окно закроется само." -ForegroundColor Cyan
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
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $tmp "Babelo\Babelo.exe"))) {
        L "tar не справился, распаковываю другим способом (дольше)..."
        Expand-Archive -LiteralPath $Zip -DestinationPath $tmp -Force
    }
    $src = Join-Path $tmp "Babelo"
    if (-not (Test-Path (Join-Path $src "Babelo.exe"))) { throw "в скачанном архиве нет Babelo.exe" }
    L "Заменяю файлы программы (настройки и модели не трогаю)..."
    $ok = $false
    for ($i = 1; $i -le 6; $i++) {
        & robocopy $src $App /E /R:2 /W:1 /NFL /NDL /NJH /NJS /NP | Out-Null
        if ($LASTEXITCODE -lt 8) { $ok = $true; break }
        L ("попытка " + $i + ": файлы заняты (код " + $LASTEXITCODE + "), повторяю...")
        KillBabelo
        Start-Sleep -Seconds 3
    }
    if (-not $ok) { throw "не удалось заменить файлы: они заняты другой программой (закройте Babelo в диспетчере задач и повторите обновление)" }
    $n = (Get-Item (Join-Path $src "Babelo.exe")).Length
    $o = (Get-Item (Join-Path $App "Babelo.exe")).Length
    if ($n -ne $o) { throw "Babelo.exe не заменился (размер не совпал)" }
    L "Готово. Запускаю обновлённую программу..."
    Start-Process -FilePath (Join-Path $App "Babelo.exe") -WorkingDirectory $App
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    Remove-Item -Force $Zip -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    exit 0
} catch {
    L ("ОШИБКА ОБНОВЛЕНИЯ: " + $_)
    Write-Host ""
    Write-Host "  Обновление не удалось. Подробности: $log" -ForegroundColor Red
    Write-Host "  Запускаю прежнюю версию. Нажмите Enter, чтобы закрыть это окно."
    try { Start-Process -FilePath (Join-Path $App "Babelo.exe") -WorkingDirectory $App } catch {}
    try { [void][Console]::ReadLine() } catch { Start-Sleep -Seconds 30 }
    exit 1
}
"""

def launch_updater(zip_path):
    """Отдельное видимое окно PowerShell: ждёт выхода программы, убивает зависшие процессы Babelo, распаковывает новую версию
    ПОВЕРХ старой, проверяет замену и запускает её. Модели и настройки не трогает. Журнал: %LOCALAPPDATA%\\Babelo\\update.log"""
    app_dir = os.path.dirname(os.path.abspath(sys.executable))
    os.makedirs(DATA, exist_ok=True)
    ps1 = os.path.join(DATA, "update.ps1")
    with open(ps1, "w", encoding="utf-8-sig") as f:
        f.write(UPDATER_PS1)
    subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1, "-AppPid", str(os.getpid()),
                      "-Zip", zip_path, "-App", app_dir, "-Data", DATA],
                     creationflags=0x00000010, close_fds=True)                  # CREATE_NEW_CONSOLE: окно видно

class ModelHub:
    def __init__(self):
        self.whisper = None
        self.wkey = None
        self.nllb = None
        self.sp = None
        self.lock = threading.Lock()
        self.rev_cache = {}

    @staticmethod
    def whisper_dir(size):
        return os.path.join(MODELS_DIR, "whisper-" + size)

    def ready(self, size):
        return (os.path.exists(os.path.join(self.whisper_dir(size), "model.bin"))
                and os.path.exists(os.path.join(NLLB_DIR, "model.bin")))

    def translator_ready(self):
        return os.path.exists(os.path.join(NLLB_DIR, "model.bin"))

    def whisper_ready(self, size):
        return os.path.exists(os.path.join(self.whisper_dir(size), "model.bin"))

    def download(self, size, progress, cancel, whisper=True):
        if whisper:
            fetch_repo("Systran/faster-whisper-%s" % size,
                       ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"],
                       self.whisper_dir(size), "Распознавание речи (Whisper %s)" % size, progress, cancel)
        fetch_repo("skywood/nllb-200-distilled-600M-ct2-int8",
                   ["config.json", "model.bin", "sentencepiece.bpe.model", "shared_vocabulary.json"],
                   NLLB_DIR, "Модель перевода (NLLB)", progress, cancel)
        progress("Модели готовы ✓", 1.0)

    def load(self, size, threads):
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

    def transcribe(self, audio, language):
        segs, info = self.whisper.transcribe(audio.astype(np.float32), language=language, beam_size=1, best_of=1,
                                             temperature=0.0, vad_filter=False, condition_on_previous_text=False,
                                             without_timestamps=True)
        text = " ".join(s.text.strip() for s in segs).strip()
        return text, info.language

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

    def translate_plain(self, text, src, tgt):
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
    mci_open(path, alias, volume)
    mci("play " + alias)
    return alias

def mp3_playing(alias):
    _, mode = mci("status %s mode" % alias)
    return mode == "playing"

def mp3_close(alias):
    mci("stop " + alias)
    mci("close " + alias)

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
            await edge_tts.Communicate(text, voice, rate=rate).save(path)
        asyncio.run(gen())
        return path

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
        if mp3:
            self.alias = play_mp3_async(mp3, int(CFG["volume"]))
            return
        sp = self._prepare(lang, pct)
        sp.Speak(text, 3)                                  # асинхронно, предыдущую фразу обрезает

    def busy(self):
        try:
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
class Muter:
    """Выключает звук ВСЕХ других программ на время озвучки (звук самого Babelo остаётся)."""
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
            for s in self._sessions():
                try:
                    if s.Identifier in self.ids:
                        s.SimpleAudioVolume.SetMute(0, None)
                except Exception:
                    pass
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
    """Состояние видео и команды (пауза, пуск, перемотка) через расширение Babelo в браузере.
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
        """В переводимом видео сейчас идёт реклама."""
        a = self.active()
        return bool(a and a[0].get("ad"))

    def snapshot(self):
        a = self.active()
        return (dict(a[0]), a[1]) if a else ({}, 0.0)

    def external_tabs(self):
        """Вкладки обычных браузеров пользователя (расширение Babelo установлено в них): играющие первыми."""
        with self.lock:
            now = time.time()
            ks = [k for k, v in self.tabs.items() if not k.startswith("bi-") and now - v["t"] < 3.0]
            return sorted(ks, key=lambda k: (not self.tabs[k]["state"].get("playing"), -self.tabs[k]["t"]))

    def builtin_tabs(self):
        with self.lock:
            now = time.time()
            return [k for k, v in self.tabs.items() if k.startswith("bi-") and now - v["t"] < 3.0]

    def tab_state(self, tid):
        with self.lock:
            v = self.tabs.get(tid)
            return dict(v["state"]) if v else {}

    def pin_best(self, prefer=None):
        """Прикрепляемся к вкладке с играющим видео (или самой свежей): её и переводим."""
        with self.lock:
            now = time.time()
            k = prefer if (prefer in self.tabs and now - self.tabs[prefer]["t"] < 3.0) else self._best(now)
            self.pinned = k
            self.pinned_vkey = self.tabs[k]["state"].get("vkey") if k is not None else None
            return k

    def unpin(self):
        with self.lock:
            self.pinned = None
            self.pinned_vkey = None
            self.cmds = []

    def switch_candidate(self):
        """("video", вкладка) — в той же вкладке открыто другое видео; ("tab", вкладка) — заиграло видео в другой вкладке."""
        with self.lock:
            if self.pinned is None:
                return None
            now = time.time()
            p = self.tabs.get(self.pinned)
            pinned_fresh = p is not None and now - p["t"] < 1.5
            if pinned_fresh and p["state"].get("vkey") != self.pinned_vkey:
                return ("video", self.pinned)
            if pinned_fresh and p["state"].get("playing"):
                return None
            for k, v in self.tabs.items():
                if k != self.pinned and now - v["t"] < 1.5 and v["state"].get("playing"):
                    return ("tab", k)
            return None

    def playing_tab(self, prefix):
        """(вкладка, видео) играющей вкладки с таким началом номера — например "bi-" у встроенного браузера."""
        with self.lock:
            now = time.time()
            for k, v in self.tabs.items():
                if k.startswith(prefix) and now - v["t"] < 1.5 and v["state"].get("playing"):
                    return (k, v["state"].get("vkey"))
            return None

    def send(self, typ, t=None, extra=None):
        with self.lock:
            cid = self.next_id
            self.next_id += 1
            cmd = {"id": cid, "type": typ, "t": t, "tab": self.pinned if self.pinned is not None else self._best(time.time())}
            if extra:
                cmd.update(extra)
            self.cmds.append(cmd)
            return cid

    def put_result(self, cid, data):
        with self.lock:
            self.results[cid] = data

    def request(self, typ, payload=None, timeout=15.0):
        """Команда расширению с ответом (например, получить субтитры видео)."""
        cid = self.send(typ, None, payload or {})
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if cid in self.results:
                    return self.results.pop(cid)
            time.sleep(0.05)
        return None

    def wait_ack(self, cid, timeout):
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if cid in self.done:
                    return True
            time.sleep(0.03)
        return False

BRIDGE = Bridge()

class MediaCtl:
    """Управление плеером Windows (YouTube в Chrome/Edge, Spotify и др.): позиция, пауза, перемотка."""
    def __init__(self):
        self.err = ""
        self.src = "win"
        self.seek_broken = False
        self.mgr = None
        self.state = None
        self.state_t = 0.0
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        threading.Thread(target=self._poll, daemon=True).start()

    def _run(self, coro, timeout=3.0):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    async def _session(self):
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
        if self.mgr is None:
            self.mgr = await M.request_async()
        return self.mgr.get_current_session()

    async def _info(self):
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as PS
        s = await self._session()
        if s is None:
            return None
        pb = s.get_playback_info()
        tl = s.get_timeline_properties()
        playing = pb.playback_status == PS.PLAYING
        pos = tl.position.total_seconds()
        rate = float(pb.playback_rate or 1.0)
        try:
            if playing:
                pos += max(0.0, (datetime.datetime.now(datetime.timezone.utc) - tl.last_updated_time).total_seconds()) * rate
        except Exception:
            pass
        seek = bool(pb.controls.is_playback_position_enabled) and tl.end_time.total_seconds() > 0
        return {"pos": int(pos * 1000), "playing": playing, "seek": seek, "rate": rate}

    def refresh(self):
        if BRIDGE.fresh():                                   # расширение браузера: точная позиция и перемотка
            snap, t = BRIDGE.snapshot()
            self.state = {"pos": int(float(snap.get("pos", 0)) * 1000), "playing": bool(snap.get("playing")),
                          "seek": bool(snap.get("seek")), "rate": float(snap.get("rate") or 1.0), "ad": bool(snap.get("ad"))}
            self.state_t = t
            if self.src != "ext":
                self.src = "ext"
                self.seek_broken = False
            self.err = ""
            return
        self.src = "win"
        try:
            self.state = self._run(self._info())
            self.state_t = time.time()
            self.err = ""
        except Exception as e:
            self.state = None
            self.err = str(e)[:100]

    def _poll(self):
        while True:
            self.refresh()
            time.sleep(0.25)

    def info(self):
        return self.state

    def available(self):
        return self.state is not None

    def can_seek(self):
        return self.state is not None and self.state["seek"]

    def position_ms(self):
        st = self.state
        if st is None:
            return None
        pos = st["pos"]
        if st["playing"]:
            pos += int((time.time() - self.state_t) * 1000 * st["rate"])
        return pos

    def pause_system(self):
        """Пауза через Windows (мультимедиа-сеанс браузера) — работает и без расширения."""
        return self._call("try_pause_async", force_win=True)

    def _call(self, name, *args, force_win=False):
        if self.src == "ext" and BRIDGE.fresh() and not force_win:
            typ = {"try_play_async": "play", "try_pause_async": "pause",
                   "try_change_playback_position_async": "seek"}[name]
            cid = BRIDGE.send(typ, (args[0] / 1e7) if args else None)      # 100-нс тики -> секунды
            ok = BRIDGE.wait_ack(cid, 1.2)
            self.refresh()
            return ok

        async def go():
            s = await self._session()
            if s is None:
                return False
            return await getattr(s, name)(*args)
        try:
            ok = self._run(go())
        except Exception as e:
            log("плеер: %s" % e)
            ok = False
        self.refresh()
        return ok

    def play(self):
        return self._call("try_play_async")

    def pause(self):
        return self._call("try_pause_async")

    def seek(self, ms):
        return self._call("try_change_playback_position_async", int(ms) * 10000)

    def wait_near(self, ms, timeout=3.0, tol=None):
        """Ждёт, пока позиция плеера окажется рядом с ms (после перемотки). False — перемотка не сработала."""
        tol = tol if tol is not None else (700 if self.src == "ext" else 2500)
        t0 = time.time()
        while time.time() - t0 < timeout:
            p = self.position_ms()
            if p is not None and abs(p - ms) < tol:
                return True
            time.sleep(0.05)
            self.refresh()
        return False

# ---------------------------------------------------------------- движок перевода
def com_init():
    for mod in ("pythoncom", "comtypes"):
        try:
            __import__(mod).CoInitialize()
        except Exception:
            pass

SENT_END_RE = re.compile(r'[.!?…。！？]["\')»”]*\s*$')

class Phrase:
    def __init__(self, audio, t, prep, start, end):
        self.audio, self.t, self.prep, self.start, self.end = audio, t, prep, start, end

class AnyEvent:
    """Событие «остановить»: срабатывает, если сработало любое из переданных."""
    def __init__(self, *evts):
        self.evts = evts

    def is_set(self):
        return any(e.is_set() for e in self.evts)

class Restart(Exception):
    """Видео обновили, запустили заново или перемотали: подгрузка начинается с нового места."""

class Item:
    """Подготовленная фраза непрерывного перевода: когда она звучит в видео и что сказать."""
    def __init__(self, start, end, sub, speak, mp3, pct):
        self.start, self.end, self.sub, self.speak, self.mp3, self.pct = start, end, sub, speak, mp3, pct

class Engine:
    def __init__(self, app):
        self.app = app
        self.stop_evt = threading.Event()
        self.gate = False                  # True: свой голос играет, звук не слушаем
        self.phase = 0                     # 0 обычный, 1 подготовка блока, 2 показ блока с переводом
        self.ad_until = 0.0                # реклама в плеере: пока она идёт (и чуть после), «паузу» и «перемотку» не считаем
        self.slow_blocks = 0
        self.phrase_q = queue.Queue()
        self.speak_q = queue.Queue()
        self.hist = []
        self.items = []
        self.pending = 0
        self.plock = threading.Lock()
        self.loud_prep = 0
        self.stats = {"heard": 0, "recognised": 0, "translated": 0, "spoken": 0, "errors": 0}
        self.last_loud = 0.0
        self.listening = False
        self.guard_until = 0.0             # до этого момента свои команды плееру не считаем действиями пользователя
        self.spoken = set()
        self.silent_prep = False
        self.hold = threading.Event()      # видео поставил на паузу пользователь: перевод ждёт
        self.halt = AnyEvent(self.stop_evt, self.hold)
        self.autoplay = True               # при включении перевода видео запускается само (один раз)

    def start(self):
        for fn in (self.capture, self.worker, self.speaker, self.controller, self.pause_watch):
            threading.Thread(target=fn, daemon=True).start()

    def stop(self):
        self.stop_evt.set()

    def wait(self, sec):
        t0 = time.time()
        while time.time() - t0 < sec and not self.halt.is_set():
            time.sleep(0.05)

    # --- пауза пользователя: перевод останавливается и ждёт, пока видео не включат снова
    def clear_queues(self):
        for q in (self.phrase_q, self.speak_q):
            try:
                while True:
                    q.get_nowait()
            except queue.Empty:
                pass

    def pause_watch(self):
        com_init()
        media = self.app.media
        was, off_since = None, None
        while not self.stop_evt.is_set():
            st = media.info()
            if st is not None:
                if st.get("ad"):                                       # реклама сама «заканчивается» — это не пауза пользователя
                    self.ad_until = time.time() + 2.5
                    was, off_since = None, None
                    time.sleep(0.12)
                    continue
                playing = st["playing"]
                if playing or time.time() < self.guard_until or time.time() < self.ad_until:
                    off_since = None
                elif off_since is None:
                    off_since = time.time()
                paused_long = off_since is not None and time.time() - off_since >= 0.7          # короткие провалы не в счёт
                if was is True and not playing and not paused_long:
                    time.sleep(0.12)
                    continue
                if was is True and not playing and time.time() >= self.guard_until and not self.hold.is_set():
                    self.hold.set()                                   # пользователь поставил видео на паузу
                    self.clear_queues()
                    self.app.muter.restore()
                    self.app.master.set(False)
                    self.app.ui(self.app.subs.hide)
                    self.app.ui(self.app.banner.status, "Видео на паузе — перевод ждёт. Включите воспроизведение, и перевод продолжится.")
                    log("пользователь поставил видео на паузу — перевод ждёт")
                elif was is False and playing and self.hold.is_set():
                    self.hold.clear()                                 # пользователь продолжил просмотр
                    self.app.ui(self.app.banner.status, None)
                    log("видео снова идёт — перевод продолжается")
                was = playing
            time.sleep(0.12)

    # --- слушаем звук компьютера (WASAPI loopback) и режем на фразы
    def capture(self):
        p = None
        stream = None
        media = self.app.media
        try:
            import pyaudiowpatch as pa
            p = pa.PyAudio()
            wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
            spk = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
            if not spk.get("isLoopbackDevice"):
                for lb in p.get_loopback_device_info_generator():
                    if spk["name"] in lb["name"]:
                        spk = lb
                        break
                else:
                    raise RuntimeError("не найдено устройство захвата звука (loopback)")
            ch = int(spk["maxInputChannels"])
            sr = int(spk["defaultSampleRate"])
            raw_q = queue.Queue()

            def cb(in_data, frame_count, time_info, status):
                raw_q.put(in_data)
                return (None, pa.paContinue)

            stream = p.open(format=pa.paInt16, channels=ch, rate=sr, frames_per_buffer=int(sr * 0.1), input=True,
                            input_device_index=spk["index"], stream_callback=cb)
            stream.start_stream()
            self.listening = True
            log("слушаю: %s (%d Гц, %d кан.)" % (spk["name"], sr, ch))
            buf, n_samples, silent, start_pos = [], 0, 0, None
            while not self.stop_evt.is_set():
                try:
                    data = raw_q.get(timeout=0.15)
                except queue.Empty:
                    data = None                                   # тишина: Windows не присылает пакеты
                if data is None:
                    m = np.zeros(1600, dtype=np.float32)
                else:
                    a = np.frombuffer(data, dtype=np.int16)
                    a = a[: len(a) // ch * ch].reshape(-1, ch).astype(np.float32) / 32768.0
                    m = to16k(a.mean(axis=1), sr)
                if self.gate or self.hold.is_set() or BRIDGE.ad_active():      # свой голос, пауза или реклама
                    buf, n_samples, silent = [], 0, 0
                    continue
                loud = len(m) > 0 and float(np.abs(m).mean()) > 0.010
                if loud:
                    self.last_loud = time.time()
                    if self.phase == 1:
                        self.loud_prep += 1
                if loud and not buf:
                    pos = None if CFG["mode"] == "live" else media.position_ms()
                    start_pos = None if pos is None else max(0, pos - 150)
                silent = 0 if loud else silent + 1
                if loud or buf:
                    buf.append(m)
                    n_samples += len(m)
                if not buf:
                    continue
                prep = self.phase == 1
                max_sec = max(int(CFG["phrase_sec"]), 12) if (prep or CFG["mode"] == "interrupted") else int(CFG["phrase_sec"])
                pause_frames = max(1, int(CFG["pause_ms"] // 100))
                if silent < pause_frames and n_samples <= max_sec * 16000:
                    continue
                audio = np.concatenate(buf)
                trail = silent * 100
                buf, n_samples, silent = [], 0, 0
                if len(audio) < 6400:
                    continue
                end_pos = None
                if CFG["mode"] != "live":
                    pos = media.position_ms()
                    if pos is not None:
                        end_pos = max(pos - trail + 200, (start_pos or 0) + 500)
                self.stats["heard"] += 1
                if prep:
                    with self.plock:
                        self.pending += 1
                self.phrase_q.put(Phrase(audio, time.time(), prep, start_pos, end_pos))
                if CFG["mode"] == "live" and self.phase == 0:
                    while self.phrase_q.qsize() > 2:              # медленный ПК: держим только свежие фразы
                        try:
                            self.phrase_q.get_nowait()
                        except queue.Empty:
                            break
        except Exception as e:
            self.app.fail("захват звука", e)
        finally:
            try:
                if stream is not None:
                    stream.stop_stream(); stream.close()
                if p is not None:
                    p.terminate()
            except Exception:
                pass

    # --- общие шаги: понять фразу и перевести
    def understand(self, audio):
        secs = len(audio) / 16000.0
        target = CFG["target"]
        forced = None if CFG["source"] == "auto" else CFG["source"]
        if forced is None and secs < 4 and self.hist:                # короткие фразы: держимся языка предыдущих
            maj = max(set(self.hist), key=self.hist.count)
            if self.hist.count(maj) >= 2:
                forced = maj
        text, det = HUB.transcribe(audio, forced)
        frm = forced or det
        if forced is None:
            self.hist = (self.hist + [det])[-5:]
        if not text:
            return None
        text = collapse_repeats(text)                                # слабые модели зацикливаются: «gracias gracias gracias…»
        low, now = text.lower().strip(" .,!?¡¿"), time.time()
        last = getattr(self, "last_said", ("", 0.0))
        if low and low == last[0] and now - last[1] < 8:             # та же фраза подряд — второй раз не переводим
            log("[%s] «%s» — повтор, пропущено" % (frm, text[:50]))
            return None
        self.last_said = (low, now)
        if frm == target:
            log("[%s] %s — язык уже целевой" % (frm, text[:60]))
            return None
        if len(text) > secs * 25 + 40 or frm not in LANGS:
            log("[%s] «%s» — отброшено (мусор или язык не поддерживается)" % (frm, text[:60]))
            return None
        self.stats["recognised"] += 1
        return text, frm

    def make_sub(self, text, frm):
        target = CFG["target"]
        tr, pairs = HUB.translate_aligned(text, frm, target)
        speak = clean_text(tr)[:500]
        if not any(c.isalpha() for c in speak):
            return None
        self.stats["translated"] += 1
        log("[%s→%s] %s → %s" % (frm, target, text[:60], speak[:60]))
        return {"orig": text, "tr": tr, "pairs": pairs, "frm": frm, "to": target}, speak

    # --- распознавание и перевод в потоке
    def worker(self):
        com_init()
        tts = Tts()
        try:
            self.app.ui(self.app.subs.show, "Babelo: загрузка моделей…")
            HUB.load(CFG["whisper"], int(CFG["threads"]))
            self.app.ui(self.app.subs.hide)
        except Exception as e:
            self.app.fail("загрузка моделей", e)
            return
        notified = False
        while not self.stop_evt.is_set():
            try:
                ph = self.phrase_q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if self.hold.is_set():
                    pass
                elif ph.prep:
                    self.prepare(ph, tts)
                elif time.time() - ph.t > 25:
                    pass
                else:
                    mode = CFG["mode"]
                    if mode == "interrupted":
                        if self.app.media.available():
                            self.process_interrupted(ph, tts)
                        else:
                            if not notified:
                                notified = True
                                self.app.ui(self.app.subs.flash, "Прерывистый режим: плеер с управлением не найден, фразы озвучиваются по ходу без пауз видео", 5000)
                            self.process_live(ph)
                    elif mode == "live":
                        self.process_live(ph)
            except Exception as e:
                self.stats["errors"] += 1
                log("ошибка фразы: %s" % e)
                log(traceback.format_exc())
                self.app.ui(self.app.subs.flash, "⚠ " + str(e)[:80], 3500)
            finally:
                if ph.prep:
                    with self.plock:
                        self.pending -= 1
        tts.stop_now()

    # --- обычный режим: говорим, пока следующая фраза уже распознаётся
    def process_live(self, ph):
        res = self.understand(ph.audio)
        if not res:
            return
        made = self.make_sub(*res)
        if made:
            self.speak_q.put((made[0], made[1], time.time()))

    def speaker(self):
        com_init()
        tts = Tts()
        while not self.stop_evt.is_set():
            try:
                sub, text, t = self.speak_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if time.time() - t > 20 or self.hold.is_set():
                continue
            try:
                self.gate = True
                if CFG["mute_original"]:
                    self.app.muter.mute()
                self.app.ui(self.app.subs.show_sub, sub, "tr")
                tts.speak(text, CFG["target"], self.halt)
                self.stats["spoken"] += 1
            except Exception as e:
                self.stats["errors"] += 1
                log("ошибка озвучки: %s" % e)
                self.app.ui(self.app.subs.flash, "⚠ озвучка: " + str(e)[:70], 3500)
            finally:
                if self.speak_q.empty():
                    self.app.muter.restore()
                    self.app.ui(self.app.subs.hide)
                    time.sleep(0.4)
                    if self.speak_q.empty() and self.phase == 0:
                        self.gate = False
        self.app.muter.restore()
        self.gate = False
        self.app.ui(self.app.subs.hide)
        tts.stop_now()

    # --- прерывистый режим: оригинал, потом тот же отрывок с переводом (повторы и паузы настраиваются)
    def notice(self, text, sec=9):
        self.app.ui(self.app.banner.status, text)
        t = threading.Timer(sec, lambda: self.app.ui(self.app.banner.status, None))
        t.daemon = True
        t.start()

    def seek_to(self, ms, tol=None):
        """Перемотка с проверкой: возвращает False, если плеер остался на прежнем месте."""
        media = self.app.media
        self.guard(3.0)
        media.seek(ms)
        ok = media.wait_near(ms, 3.0, tol)
        self.guard(1.5)
        if not ok:
            media.seek_broken = True
            log("перемотка не сработала (источник: %s)" % media.src)
            self.notice("Перемотка видео не сработала. Установите расширение Babelo в браузер или откройте видео в проигрывателе Babelo.")
        return ok

    def fragment(self, start, end, say, tts, mute_others):
        media = self.app.media
        if not self.seek_to(start, max(500, min(2500, int((end - start) * 0.45)))):
            return False
        if mute_others and CFG["mute_original"]:
            self.app.muter.mute()
        if say:
            try:
                tts.say_now(say[0], CFG["target"], int(CFG["speed"]), say[1])
            except Exception as e:
                log("озвучка отрывка: %s" % e)
        self.guard(1.5)
        media.play()
        t0 = time.time()
        limit = (end - start) / 1000.0 + 4
        while not self.halt.is_set() and time.time() - t0 < limit:
            pos = media.position_ms()
            if pos is not None and pos >= end:
                break
            time.sleep(0.03)
        self.guard(2.0)
        media.pause()
        if say:
            tts.wait_done(self.halt, 40)
        if mute_others:
            self.app.muter.restore()
        return True

    def fragment_full(self, start, end, say, tts, mute_others):
        """Отрывок с переводом; если пользователь поставил паузу — ждём «Пуск» и проходим отрывок заново целиком."""
        while True:
            ok = self.fragment(start, end, say, tts, mute_others)
            if not self.hold.is_set():
                return ok
            tts.stop_now()
            self.notice("Пауза. После «Пуск» отрывок с переводом прозвучит заново, целиком.", 30)
            while self.hold.is_set() and not self.stop_evt.is_set():
                time.sleep(0.1)
            if self.stop_evt.is_set():
                return False

    def process_interrupted(self, ph, tts):
        media = self.app.media
        target = CFG["target"]
        self.gate = True
        mp3 = None
        try:
            self.guard(3.0)
            media.pause()
            res = self.understand(ph.audio)
            if not res:
                return
            text0, frm0 = res
            carry = getattr(self, "carry", None)
            if carry and time.time() - carry["t"] > 8:
                carry = None
            full = (carry["text"] + " " + text0) if carry else text0
            if not SENT_END_RE.search(full.strip()) and len(full) < 220:   # предложение не закончено: ждём продолжение
                self.carry = {"text": full, "start": carry["start"] if carry else ph.start, "t": time.time()}
                return
            if carry:
                ph.start = carry["start"]                                    # отрывок для повтора — с начала предложения
            self.carry = None
            made = self.make_sub(full, frm0)
            if not made:
                return
            sub, speak = made
            n = max(1, int(CFG["repeats"]))
            gap = float(CFG["pause_s"])
            seek_ok = (media.can_seek() and not media.seek_broken and ph.start is not None and ph.end is not None
                       and ph.end > ph.start)
            if not seek_ok:
                self.notice("Нельзя перемотать видео назад (плеер: %s). Перевод звучит на паузе. Установите расширение Babelo "
                            "в браузер или откройте файл в проигрывателе Babelo." % ("расширение" if media.src == "ext" else "Windows"))
            mp3 = tts.prefile(speak, target, int(CFG["speed"]))
            for i in range(n):
                if self.halt.is_set():
                    break
                if seek_ok and i > 0:                            # оригинал ещё раз
                    self.app.ui(self.app.subs.show_sub, sub, "orig")
                    if not self.fragment_full(ph.start, ph.end, None, tts, False):
                        seek_ok = False
                self.wait(gap)                                   # пауза между фразой и переводом
                self.app.ui(self.app.subs.show_sub, sub, "tr")
                spoke = False
                if seek_ok:                                      # тот же отрывок, но с голосом перевода
                    spoke = self.fragment_full(ph.start, ph.end, (speak, mp3), tts, True)
                    if not spoke:
                        seek_ok = False
                if not spoke:                                    # перематывать нельзя: говорим на паузе
                    if CFG["mute_original"]:
                        self.app.muter.mute()
                    tts.speak(speak, target, self.halt)
                    self.app.muter.restore()
                self.stats["spoken"] += 1
                self.wait(gap)
            self.app.ui(self.app.subs.hide)
            if seek_ok and not self.hold.is_set():
                self.seek_to(ph.end, 1500)
        finally:
            self.app.muter.restore()
            if not self.hold.is_set():                           # на паузе пользователя видео не трогаем
                self.guard(2.0)
                media.play()
            if mp3:
                try:
                    os.remove(mp3)
                except Exception:
                    pass
            time.sleep(0.4)
            self.gate = False

    # --- непрерывный режим: отрезок подгружается вперёд, потом видео идёт только с переводом
    def prepare(self, ph, tts):
        res = self.understand(ph.audio)
        if not res or ph.start is None or ph.end is None:
            return
        made = self.make_sub(*res)
        if not made:
            return
        sub, speak = made
        win = max(1.0, (ph.end - ph.start) / 1000.0)
        pct = int(min(220, max(int(CFG["speed"]), len(speak) / (13.0 * win) * 100)))   # успеть за окном фразы
        mp3 = tts.prefile(speak, CFG["target"], pct)
        self.items.append(Item(ph.start, ph.end, sub, speak, mp3, pct))
        if self.phase == 1 and self.silent_prep:                        # беззвучная подгрузка: перевод хотя бы в субтитрах
            self.app.ui(self.app.subs.show_sub, sub, "tr")

    def controller(self):
        com_init()
        tts = Tts()
        while not self.stop_evt.is_set():
            if CFG["mode"] == "continuous":
                try:
                    self.continuous(tts)
                except Exception as e:
                    log("непрерывный режим: %s" % e)
                    log(traceback.format_exc())
                    CFG["mode_fallback_from"] = CFG.get("mode_fallback_from") or CFG["mode"]     # выбранный режим сохраняется
                    CFG["mode"] = "interrupted"
                    self.app.ui(self.app.sync_ui)
                    self.app.ui(self.app.subs.flash, "Непрерывный режим остановлен: %s" % str(e)[:80], 5000)
            else:
                time.sleep(0.3)
        tts.stop_now()

    def guard(self, sec=2.0):
        self.guard_until = time.time() + sec

    def make_watch(self):
        """Замечает, что видео обновили, запустили заново или перемотали (не считая наших собственных команд)."""
        media = self.app.media
        w = {"playing": None, "pos": None, "t": None, "lost": None}

        def watch():
            if self.hold.is_set():
                return "пауза"
            st = media.info()
            now = time.time()
            if st is None:
                if w["lost"] is None:
                    w["lost"] = now
                return None
            if w["lost"] is not None:
                gone = now - w["lost"]
                w["lost"] = None
                w["t"] = None
                if gone > 0.7:
                    return "страница или видео обновлены"
            pos = media.position_ms()
            if st.get("ad"):
                self.ad_until = now + 2.5
            if now < self.guard_until or now < self.ad_until:
                w.update(playing=st["playing"], pos=pos, t=None)
                return None
            reason = None
            if w["t"] is not None:
                if st["playing"] and not w["playing"]:
                    reason = "видео запущено"
                elif w["playing"] and pos is not None and w["pos"] is not None:
                    expected = w["pos"] + (now - w["t"]) * 1000 * st["rate"]
                    if abs(pos - expected) > 2500:
                        reason = "видео перемотано"
            w.update(playing=st["playing"], pos=pos, t=now)
            return reason
        return watch

    def continuous(self, tts):
        app = self.app
        media = app.media
        st = media.info()
        if st is None or not st["seek"]:
            app.ui(app.subs.flash, "Непрерывный режим: нужен плеер с перемоткой. Установите расширение Babelo в Chrome или Edge "
                                   "(YouTube и другие сайты) либо откройте файл в проигрывателе Babelo. Включён прерывистый режим.", 8000)
            CFG["mode_fallback_from"] = CFG.get("mode_fallback_from") or CFG["mode"]         # выбранный режим сохраняется
            CFG["mode"] = "interrupted"
            app.ui(app.sync_ui)
            return

        def alive():
            return not self.stop_evt.is_set() and CFG["mode"] == "continuous"
        first, next_start = True, None
        try:
            while alive():
                watch = self.make_watch()
                try:
                    next_start = self.cycle(tts, first, next_start, watch, alive)
                    first = False                                  # дальше отрезки идут подряд: оригинал больше не слышен
                except Restart as r:
                    log("непрерывный режим: %s — подгрузка начинается заново" % r)
                    first, next_start = True, None
                    tts.stop_now()
                    app.muter.restore()
                    app.master.set(False)
                    self.gate = False
                    self.phase = 0
                    app.ui(app.subs.hide)
                    if str(r) == "пауза":                            # ждём, пока пользователь сам включит видео
                        while not self.stop_evt.is_set() and CFG["mode"] == "continuous" and self.hold.is_set():
                            time.sleep(0.15)
                        self.wait(0.3)
                    else:
                        app.ui(app.banner_idle)
                        self.wait(0.3)
        finally:
            app.master.set(False)
            app.muter.restore()
            tts.stop_now()
            self.phase = 0
            self.gate = False
            self.silent_prep = False
            app.ui(app.banner_idle)
            for it in self.items:
                if it.mp3:
                    try:
                        os.remove(it.mp3)
                    except Exception:
                        pass

    def cycle(self, tts, first, start_at, watch, alive):
        """Один отрезок: подгрузка -> возврат на начало -> показ с переводом. Возвращает, откуда начнётся следующий."""
        app = self.app
        media = app.media
        target = CFG["target"]
        block = max(1, int(CFG["block_sec"])) * 1000
        # --- 1. подгрузка. Первый отрезок идёт со слышимым оригиналом, следующие — без звука
        if start_at is not None:
            cur = media.position_ms()
            if cur is not None and abs(cur - start_at) > 800:
                if not self.seek_to(start_at, 1500):
                    raise RuntimeError("перемотка видео не сработала")
            p0 = start_at
        else:
            p0 = media.position_ms() or 0
        self.items = []
        self.spoken = set()
        self.loud_prep = 0
        self.gate = False
        self.silent_prep = not first
        self.phase = 1
        muted = False if first else app.master.set(True)
        if first and self.autoplay:
            self.autoplay = False
            self.guard(2.0)
            media.play()                                           # при включении перевода видео запускается само
        t_play, last, unmuted = 0.0, time.time(), False
        while alive():
            now = time.time()
            st = media.info()
            if st and st["playing"]:
                t_play += now - last
            last = now
            r = watch()
            if r:
                raise Restart(r)
            pos = media.position_ms() or p0
            if pos >= p0 + block or t_play > block / 1000.0 * 2 + 30:
                break
            pct = max(0, min(100, int((pos - p0) * 100 / block)))
            app.ui(app.banner.status, "Непрерывный перевод: подгрузка %d %% %s" % (
                pct, "(оригинал слышно один раз)" if first else "(без звука, перевод — в субтитрах)"))
            if muted and not unmuted and pos - p0 > 6000 and self.loud_prep == 0:
                app.master.set(False)                              # без звука запись ничего не слышит — включаем
                unmuted = True
            time.sleep(0.15)
        if not alive():
            return None
        # --- 2. ждём, пока ВЕСЬ отрезок будет распознан, переведён и озвучен заранее — иначе фразы пропадают. Видео на паузе
        t0 = time.time()
        limit = 1800.0                                             # без короткого лимита: модель любая, просто дольше
        held_wait = False
        hinted = False
        while alive() and time.time() - t0 < limit:
            with self.plock:
                left = self.pending
            if left <= 0:
                break
            if not held_wait:
                held_wait = True
                self.guard(3.0)
                media.pause()
            r = watch()
            if r:
                raise Restart(r)
            app.ui(app.banner.status, "Непрерывный перевод: перевожу отрезок, осталось фраз: %d" % left)
            if not hinted and time.time() - t0 > 20:               # распознавание медленнее речи: предлагаем другую модель (сами не меняем)
                hinted = True
                app.ui(app.show_model_help, True)
            time.sleep(0.2)
        app.master.set(False)
        self.phase = 2
        self.gate = True
        app.muter.mute()                                           # оригинал выключен, остаётся только голос перевода
        app.ui(app.subs.hide)
        if not self.seek_to(p0, 1500):
            raise RuntimeError("перемотка видео не сработала: вернуться к началу отрезка не удалось")
        if held_wait:
            self.guard(3.0)
            media.play()
        app.ui(app.banner_idle)
        # --- 3. показ с переводом; фразы, которые ещё доделываются, берутся по мере готовности
        t_play, last, shown = 0.0, time.time(), None
        line, held, held_t = SpeechLine(app, tts), False, 0.0
        while alive():
            now = time.time()
            st = media.info()
            if st and st["playing"]:
                t_play += now - last
            last = now
            r = watch()
            if r:
                raise Restart(r)
            pos = media.position_ms()
            if pos is None or pos >= p0 + block or t_play > block / 1000.0 * 2 + 30:
                break
            for it in sorted(list(self.items), key=lambda x: x.start):
                if id(it) in self.spoken or pos < it.start - 250:
                    continue
                self.spoken.add(id(it))
                if pos <= it.end + 1500:                           # не опоздавшие фразы
                    line.add(it)
            line.pump(pos)
            over = line.busy() and (bool(line.q) or (line.current is not None and pos > line.current.end + 200))
            if over and CFG.get("pause_speech"):                   # приостанавливаем видео, пока фраза не договорит
                if not held:
                    held, held_t = True, now
                    self.guard(2.0)
                    media.pause()
                elif now - held_t > 40:
                    tts.stop_now()
                    line.q.clear()
            elif held and not over:
                held = False
                self.guard(2.0)
                media.play()
            if line.current is not None and not tts.busy() and not line.q and pos > line.current.end + 300:
                app.ui(app.subs.hide)
                line.current = None
            time.sleep(0.03)
        self.stats["spoken"] += len(self.spoken)
        if held:
            self.guard(2.0)
            media.play()
        line.drain(self.halt, 25)                                  # договорить всё, что накопилось, пока видео идёт дальше
        app.ui(app.subs.hide)
        app.muter.restore()
        for it in self.items:
            if it.mp3:
                try:
                    os.remove(it.mp3)
                except Exception:
                    pass
        return p0 + block

# ---------------------------------------------------------------- окна
import tkinter.font as tkfont

BG = "#1c1c20"
TEXT_SRC = [("auto", "Авто: субтитры видео, а если их нет — распознавание звука"),
            ("captions", "Только субтитры видео (нужно расширение в браузере)"), ("sound", "Только распознавание звука")]
BR_MODES = [("full", "Полный браузер: вкладки, адресная строка, закладки, загрузки (как Chrome)"),
            ("app", "Компактное окно: только страница")]
BR_WHICH = [("auto", "Авто: Google Chrome, а если его нет — Microsoft Edge"), ("chrome", "Google Chrome"), ("edge", "Microsoft Edge")]
MODES = [("continuous", "Непрерывный: сначала подгрузка, потом только перевод"),
         ("interrupted", "Прерывистый: оригинал, потом тот же отрывок с переводом")]
SUBS = [("off", "Не показывать субтитры"), ("translated", "Переведённые субтитры"),
        ("original", "Субтитры на языке оригинала"), ("both", "Перевод и оригинал вместе")]

def label_of(pairs, key):
    return next((t for k, t in pairs if k == key), pairs[0][1])

def key_of(pairs, text):
    return next((k for k, t in pairs if t == text), pairs[0][0])

def make_scroll(parent, bg=None):
    """Прокручиваемая область: всё содержимое доступно колёсиком мыши, даже на маленьком экране."""
    kw = {"bg": bg} if bg else {}
    outer = tk.Frame(parent, **kw)
    canvas = tk.Canvas(outer, highlightthickness=0, **kw)
    sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    inner = tk.Frame(canvas, **kw)
    win = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.configure(yscrollcommand=sb.set)
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))

    def wheel(e):
        canvas.yview_scroll(int(-e.delta / 120), "units")
    canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", wheel))
    canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
    sb.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    return outer, inner, canvas

def add_slider(parent, dark, title, lo, hi, key):
    kw = dict(bg=BG, fg="white") if dark else {}
    lbl = tk.Label(parent, text="", anchor="w", justify="left", **kw)
    lbl.pack(fill="x", padx=12, pady=(6, 0))

    def upd(v):
        CFG[key] = int(float(v))
        lbl.config(text="%s: %d" % (title, CFG[key]))
    skw = dict(bg=BG, fg="white", troughcolor="#444", highlightthickness=0) if dark else {}
    sc = tk.Scale(parent, from_=lo, to=hi, orient="horizontal", showvalue=False, command=upd, sliderlength=18,
                  width=12, **skw)
    sc.set(int(CFG[key]))
    sc.bind("<ButtonRelease-1>", lambda e: save_settings())
    sc.pack(fill="x", padx=12)
    upd(CFG[key])
    return lambda: sc.set(int(CFG[key]))

def add_controls(parent, dark, app):
    """Общий набор настроек для короткого и для главного меню. Возвращает функцию «обновить из настроек»."""
    kw = dict(bg=BG, fg="white") if dark else {}
    refresh = []

    def lab(text):
        tk.Label(parent, text=text, anchor="w", justify="left", **kw).pack(fill="x", padx=12, pady=(8, 0))

    lab("Режим перевода")
    cm = ttk.Combobox(parent, state="readonly", values=[t for _, t in MODES])
    cm.pack(fill="x", padx=12)

    def pick_mode(_=None):
        CFG["mode"] = key_of(MODES, cm.get())
        CFG.pop("mode_fallback_from", None)
        save_settings()
        app.on_mode_changed()
    cm.bind("<<ComboboxSelected>>", pick_mode)
    refresh.append(lambda: cm.set(label_of(MODES, CFG["mode"])))

    lab("Откуда брать текст для перевода")
    ct = ttk.Combobox(parent, state="readonly", values=[t for _, t in TEXT_SRC])
    ct.pack(fill="x", padx=12)

    def pick_text(_=None):
        CFG["text_src"] = key_of(TEXT_SRC, ct.get())
        save_settings()
    ct.bind("<<ComboboxSelected>>", pick_text)
    refresh.append(lambda: ct.set(label_of(TEXT_SRC, CFG["text_src"])))

    var = tk.BooleanVar()
    ckw = dict(selectcolor="#333", activebackground=BG, activeforeground="white", **kw) if dark else {}

    def chg():
        CFG["mute_original"] = bool(var.get())
        save_settings()
    tk.Checkbutton(parent, text="Заглушать оригинал на время перевода", variable=var, command=chg, anchor="w",
                   **ckw).pack(fill="x", padx=8, pady=(8, 0))
    refresh.append(lambda: var.set(bool(CFG["mute_original"])))

    lab("Субтитры")
    cs = ttk.Combobox(parent, state="readonly", values=[t for _, t in SUBS])
    cs.pack(fill="x", padx=12)

    def pick_subs(_=None):
        CFG["subs"] = key_of(SUBS, cs.get())
        save_settings()
    cs.bind("<<ComboboxSelected>>", pick_subs)
    refresh.append(lambda: cs.set(label_of(SUBS, CFG["subs"])))

    refresh.append(add_slider(parent, dark, "Прерывистый: пауза между фразой и переводом, с", 0, 10, "pause_s"))
    refresh.append(add_slider(parent, dark, "Прерывистый: сколько раз повторить (оригинал и перевод)", 1, 10, "repeats"))
    refresh.append(add_slider(parent, dark, "Непрерывный: длина отрезка подгрузки вперёд, с (1–180)", 1, 180, "block_sec"))
    refresh.append(add_slider(parent, dark, "Слушать фразу не дольше, с", 2, 15, "phrase_sec"))
    refresh.append(add_slider(parent, dark, "Пауза конца фразы, мс", 200, 1000, "pause_ms"))
    refresh.append(add_slider(parent, dark, "Скорость озвучки, %", 70, 150, "speed"))
    refresh.append(add_slider(parent, dark, "Громкость перевода, %", 10, 100, "volume"))
    for r in refresh:
        r()
    return lambda: [r() for r in refresh]

def exstyle(win, clickthrough):
    """Окно без фокуса; clickthrough=True — мышь проходит сквозь него."""
    try:
        u = ctypes.windll.user32
        hwnd = u.GetParent(win.winfo_id()) or win.winfo_id()
        style = u.GetWindowLongW(hwnd, -20) | 0x80 | 0x08000000
        style = (style | 0x20) if clickthrough else (style & ~0x20)
        u.SetWindowLongW(hwnd, -20, style)
    except Exception:
        pass

HINT = "Перевод включён · F10 — меню · Esc — выключить · дважды F10 — перезапуск программы"

class Banner:
    """Подсказка самого вверху экрана (всё время, пока идёт перевод) и под ней строка состояния."""
    def __init__(self, root):
        self.root = root
        self.win = None
        self.hint = None
        self.stat = None
        self.active = False
        self.stat_text = None

    def _ensure(self):
        if self.win is not None:
            return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.97)
        w.configure(bg="black")
        self.hint = tk.Label(w, text="", fg="white", bg="black", font=("Segoe UI", 14, "bold"), padx=18, pady=6)
        self.hint.pack()
        self.stat = tk.Label(w, text="", fg="#ffd400", bg="black", font=("Segoe UI", 12, "bold"), padx=18, pady=2)
        w.withdraw()
        w.update_idletasks()
        exstyle(w, True)
        self.win = w

    def _place(self):
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        sw = self.win.winfo_screenwidth()
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), 4))
        self.win.deiconify()
        self.win.lift()

    def on(self, text):
        """Включить подсказку: она видна, пока идёт перевод."""
        self._ensure()
        self.active = True
        self.hint.config(text=text)
        self.status(self.stat_text)

    def status(self, text):
        self.stat_text = text
        if not self.active or self.win is None:
            return
        if text:
            self.stat.config(text=text)
            self.stat.pack()
        else:
            self.stat.pack_forget()
        self._place()

    def hide(self):
        self.active = False
        self.stat_text = None
        if self.win is not None:
            self.stat.pack_forget()
            self.win.withdraw()

class Subtitles:
    """Субтитры внизу экрана: белое на чёрном. Наведите мышь на слово перевода — сверху появится слово оригинала жёлтым."""
    def __init__(self, root):
        self.root = root
        self.win = None
        self.holder = None
        self.tip = None
        self.tip_lbl = None
        self.cur = None
        self.job = None

    def _ensure(self):
        if self.win is not None:
            return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.97)
        w.configure(bg="black")
        self.holder = tk.Frame(w, bg="black")
        self.holder.pack(padx=28, pady=12)
        w.withdraw()
        w.update_idletasks()
        self.win = w

    def _begin(self):
        self._ensure()
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        self._hide_tip()
        for c in self.holder.winfo_children():
            c.destroy()

    def _place(self, hover):
        exstyle(self.win, not hover)
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, sh - h - 90)))
        self.win.deiconify()
        self.win.lift()

    def show(self, text):
        self._begin()
        sw = self.win.winfo_screenwidth()
        tk.Label(self.holder, text=text, fg="white", bg="black", font=("Segoe UI", 22, "bold"),
                 wraplength=int(sw * 0.8), justify="center").pack()
        self._place(False)

    def show_sub(self, sub, kind="tr"):
        mode = CFG.get("subs", "translated")
        if kind == "orig":
            lines = ["orig"] if mode in ("original", "both") else []
        else:
            lines = {"translated": ["tr"], "original": ["orig"], "both": ["orig", "tr"]}.get(mode, [])
        if not lines:
            self.hide()
            return
        self._begin()
        maxw = int(self.win.winfo_screenwidth() * 0.8)
        hover = False
        for ln in lines:
            if ln == "orig":
                two = len(lines) > 1
                tk.Label(self.holder, text=sub["orig"], fg="#dddddd" if two else "white", bg="black",
                         font=("Segoe UI", 18 if two else 22, "bold"), wraplength=maxw, justify="center").pack()
            elif sub.get("pairs"):
                self._flow(sub, maxw)
                hover = True
            else:
                tk.Label(self.holder, text=sub["tr"], fg="white", bg="black", font=("Segoe UI", 22, "bold"),
                         wraplength=maxw, justify="center").pack()
        self._place(hover)

    def _flow(self, sub, maxw):
        font = ("Segoe UI", 22, "bold")
        f = tkfont.Font(font=font)
        line, used = None, 0
        for tw, ow in sub["pairs"]:
            w = f.measure(tw + " ")
            if line is None or used + w > maxw:
                line = tk.Frame(self.holder, bg="black")
                line.pack(anchor="center")
                used = 0
            lbl = tk.Label(line, text=tw + " ", font=font, fg="white", bg="black", padx=0, pady=2)
            lbl.pack(side="left")
            lbl.bind("<Enter>", lambda e, l=lbl, o=ow, t=tw: self._enter(l, o, t, sub))
            lbl.bind("<Leave>", lambda e, l=lbl: self._leave(l))
            used += w

    def _enter(self, lbl, ow, tw, sub):
        try:
            lbl.config(bg="#333333")
        except tk.TclError:
            return
        self.cur = lbl
        if ow:
            self._tip(lbl, ow)
            return

        def work():                                          # слова нет в выравнивании: переводим слово обратно
            try:
                w = HUB.reverse_word(tw, sub["to"], sub["frm"])
            except Exception:
                w = ""
            if w:
                self.root.after(0, lambda: self._tip(lbl, w))
        threading.Thread(target=work, daemon=True).start()

    def _leave(self, lbl):
        try:
            lbl.config(bg="black")
        except tk.TclError:
            pass
        if self.cur is lbl:
            self.cur = None
        self._hide_tip()

    def _tip(self, lbl, text):
        if self.cur is not lbl:
            return
        try:
            if self.tip is None:
                t = tk.Toplevel(self.root)
                t.overrideredirect(True)
                t.attributes("-topmost", True)
                t.attributes("-alpha", 0.97)
                t.configure(bg="black")
                self.tip_lbl = tk.Label(t, text="", fg="#ffd400", bg="black", font=("Segoe UI", 22, "bold"), padx=14, pady=6)
                self.tip_lbl.pack()
                t.withdraw()
                t.update_idletasks()
                exstyle(t, True)
                self.tip = t
            self.tip_lbl.config(text=text)
            self.tip.update_idletasks()
            tw, th = self.tip.winfo_reqwidth(), self.tip.winfo_reqheight()
            sw = self.tip.winfo_screenwidth()
            x = min(max(0, lbl.winfo_rootx() + lbl.winfo_width() // 2 - tw // 2), sw - tw)
            y = max(0, self.win.winfo_rooty() - th - 8)
            self.tip.geometry("%dx%d+%d+%d" % (tw, th, x, y))
            self.tip.deiconify()
            self.tip.lift()
        except tk.TclError:
            pass

    def _hide_tip(self):
        if self.tip is not None:
            try:
                self.tip.withdraw()
            except tk.TclError:
                pass

    def hide(self):
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        self.cur = None
        self._hide_tip()
        if self.win is not None:
            self.win.withdraw()

    def flash(self, text, ms=3000):
        self.show(text)
        self.job = self.root.after(ms, self.hide)

def enable_clipboard(w, root):
    """Ctrl+V/C/X/A по КОДУ клавиши (работает и с русской раскладкой), Shift+Insert и меню правой кнопки."""
    def paste(_=None):
        try:
            text = root.clipboard_get()
        except Exception:
            return "break"
        text = " ".join(str(text).split())
        try:
            if w.selection_present():
                w.delete("sel.first", "sel.last")
        except Exception:
            pass
        w.insert("insert", text)
        return "break"

    def copy(_=None, cut=False):
        try:
            if w.selection_present():
                root.clipboard_clear()
                root.clipboard_append(w.selection_get())
                if cut:
                    w.delete("sel.first", "sel.last")
        except Exception:
            pass
        return "break"

    def select_all(_=None):
        w.select_range(0, "end")
        w.icursor("end")
        return "break"

    def on_ctrl(e):
        return {86: paste, 67: copy, 88: lambda: copy(cut=True), 65: select_all}.get(e.keycode, lambda: None)()
    w.bind("<Control-KeyPress>", on_ctrl)
    w.bind("<Shift-Insert>", paste)
    w.bind("<Button-1>", lambda e: w.focus_force(), add="+")
    menu = tk.Menu(w, tearoff=0)
    menu.add_command(label="Вставить", command=paste)
    menu.add_command(label="Копировать", command=copy)
    menu.add_command(label="Вырезать", command=lambda: copy(cut=True))
    menu.add_command(label="Выделить всё", command=select_all)
    w.bind("<Button-3>", lambda e: (w.focus_force(), menu.tk_popup(e.x_root, e.y_root)))

def enable_clipboard_all(parent, root):
    for c in parent.winfo_children():
        try:
            if c.winfo_class() == "TEntry":
                enable_clipboard(c, root)
        except Exception:
            pass
        enable_clipboard_all(c, root)

class SettingsView:
    """Виджеты одного экземпляра панели настроек (главное окно или меню по F10)."""
    dead = False

def restyle(w):
    """Тёмная тема для ttk-виджетов внутри меню."""
    for c in w.winfo_children():
        try:
            k = c.winfo_class()
            if k == "TLabel":
                c.configure(style="D.TLabel")
            elif k == "TFrame":
                c.configure(style="D.TFrame")
            elif k == "TCheckbutton":
                c.configure(style="D.TCheckbutton")
        except Exception:
            pass
        restyle(c)

class Menu:
    """Единое серое меню со всеми настройками: выезжает справа по второму нажатию F10. Заголовок и нижняя кнопка всегда видны,
    середина прокручивается."""
    W = 560
    GREY = "#f0f0f0"

    def __init__(self, app):
        self.app = app
        self.win = None

    @property
    def shown(self):
        return self.win is not None

    def toggle(self):
        self.hide() if self.shown else self.show()

    def show(self):
        if self.win is not None:
            return
        G = self.GREY
        w = tk.Toplevel(self.app.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=G, highlightbackground="#8a8a8a", highlightthickness=1)
        hdr = tk.Frame(w, bg=G)
        hdr.pack(side="top", fill="x", padx=14, pady=(10, 2))
        tk.Label(hdr, text="Babelo — настройки", fg="#111", bg=G, font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Button(hdr, text="✕", fg="#111", bg=G, bd=0, font=("Segoe UI", 14), activebackground="#d8d8d8",
                  command=self.hide).pack(side="right")
        foot = tk.Frame(w, bg=G)
        foot.pack(side="bottom", fill="x", padx=14, pady=(4, 10))
        tk.Button(foot, text="Полное закрытие программы", command=self.app.full_close, pady=5).pack(fill="x", pady=2)
        outer, inner, canvas = make_scroll(w, bg=G)
        outer.pack(side="top", fill="both", expand=True)
        self.view = self.app.build_settings(inner, False)            # те же настройки, что в главном окне
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        h = sh - 60                                                  # во всю высоту экрана, над панелью задач
        y = 8
        self.win = w
        self._anim(w, sw, sw - self.W, y, h, 0, None)

    def _anim(self, w, x0, x1, y, h, step, done):
        try:
            x = x0 + (x1 - x0) * step // 10
            w.geometry("%dx%d+%d+%d" % (self.W, h, x, y))
            if step < 10:
                w.after(15, lambda: self._anim(w, x0, x1, y, h, step + 1, done))
            elif done:
                done()
        except tk.TclError:
            pass

    def hide(self):
        w = self.win
        if w is None:
            return
        self.win = None
        v = getattr(self, "view", None)
        if v is not None:
            v.dead = True
            try:
                self.app.views.remove(v)
            except ValueError:
                pass
            self.view = None
        try:
            sw = w.winfo_screenwidth()
            geo = w.geometry()
            h = int(geo.split("x")[1].split("+")[0])
            y = int(geo.split("+")[2])
            self._anim(w, sw - self.W, sw, y, h, 0, w.destroy)
        except Exception:
            try:
                w.destroy()
            except Exception:
                pass

# ---------------------------------------------------------------- расширение браузера: файлы и версия
def ext_version(path=None):
    try:
        with open(os.path.join(path or EXT_DIR, "manifest.json"), encoding="utf-8") as f:
            return json.load(f).get("version", "")
    except Exception:
        return ""

def install_extension_files():
    """Кладёт актуальные файлы расширения в %LOCALAPPDATA%\\Babelo\\extension (при установке и обновлении программы)."""
    import shutil
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    for src in (os.path.join(getattr(sys, "_MEIPASS", ""), "extension"), os.path.join(exe_dir, "extension"),
                os.path.join(exe_dir, "_internal", "extension"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "extension")):
        if os.path.exists(os.path.join(src, "manifest.json")):
            if ext_version(src) != ext_version():
                shutil.copytree(src, EXT_DIR, dirs_exist_ok=True)
                log("файлы расширения браузера обновлены: %s (версия %s)" % (EXT_DIR, ext_version()))
            return True
    return False

# ---------------------------------------------------------------- сервер для расширения браузера
class LocalServer:
    """Расширение Chrome/Edge просит у Babelo перевод (NLLB) с выравниванием слов. Только 127.0.0.1."""
    PORT = 47831

    def __init__(self):
        self.httpd = None

    def translate(self, body):
        src, tgt = body.get("src"), body.get("tgt")
        if src not in LANGS or tgt not in LANGS:
            raise ValueError("язык не поддерживается")
        if not os.path.exists(os.path.join(NLLB_DIR, "model.bin")):
            raise RuntimeError("модель перевода ещё не скачана — нажмите «Скачать модели» в Babelo")
        HUB.load_nllb(int(CFG["threads"]))
        out = []
        for t in body.get("texts", []):
            tr, pairs = HUB.translate_aligned(str(t)[:1500], src, tgt)
            out.append({"tr": tr, "pairs": pairs})
        return {"results": out}

    def start(self):
        import http.server
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/ping":
                    self._send(200, {"ok": True, "build": APP_BUILD, "ext": ext_version(),
                                     "models": os.path.exists(os.path.join(NLLB_DIR, "model.bin"))})
                else:
                    self._send(404, {})

            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(n) or b"{}")
                    if self.path == "/translate":
                        self._send(200, outer.translate(body))
                    elif self.path == "/media/state":
                        cmd = BRIDGE.update(body)
                        self._send(200, {"cmd": cmd, "session": BRIDGE.session, "ext": ext_version(), "pinned": BRIDGE.pinned})
                    elif self.path == "/media/result":
                        BRIDGE.put_result(int(body.get("id", 0)), body.get("data"))
                        self._send(200, {})
                    elif self.path == "/app/show":
                        if APP_REF is not None:
                            APP_REF.ui(APP_REF.show_main)
                        self._send(200, {"ok": True})
                    elif self.path == "/reverse":
                        HUB.load_nllb(int(CFG["threads"]))
                        self._send(200, {"word": HUB.reverse_word(str(body.get("word", ""))[:80], body["src"], body["tgt"])})
                    else:
                        self._send(404, {})
                except Exception as e:
                    log("сервер расширения: %s" % e)
                    self._send(500, {"error": str(e)})
        try:
            self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", self.PORT), Handler)
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
            log("сервер для расширения браузера: http://127.0.0.1:%d" % self.PORT)
        except Exception as e:
            log("сервер для расширения не запущен: %s" % e)

# ---------------------------------------------------------------- проигрыватель файлов (libmpv)
class Mpv:
    """Минимальная обёртка над libmpv-2.dll через ctypes (без python-mpv)."""
    def __init__(self, wid):
        dll = None
        dirs = [os.path.dirname(os.path.abspath(sys.executable)), getattr(sys, "_MEIPASS", ""),
                os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "_internal"),
                os.path.dirname(os.path.abspath(__file__)), os.getcwd()]
        for d in dirs:
            if d and os.path.exists(os.path.join(d, "libmpv-2.dll")):
                dll = os.path.join(d, "libmpv-2.dll")
                try:
                    os.add_dll_directory(d)
                except Exception:
                    pass
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
                break
        if dll is None:
            raise RuntimeError("не найден libmpv-2.dll: проигрыватель недоступен в этой сборке")
        L = ctypes.CDLL(dll)
        c_void_p, c_char_p = ctypes.c_void_p, ctypes.c_char_p
        L.mpv_create.restype = c_void_p
        L.mpv_initialize.argtypes = [c_void_p]
        L.mpv_set_option_string.argtypes = [c_void_p, c_char_p, c_char_p]
        L.mpv_set_property_string.argtypes = [c_void_p, c_char_p, c_char_p]
        L.mpv_get_property_string.argtypes = [c_void_p, c_char_p]
        L.mpv_get_property_string.restype = c_void_p
        L.mpv_free.argtypes = [c_void_p]
        L.mpv_command.argtypes = [c_void_p, ctypes.POINTER(c_char_p)]
        L.mpv_terminate_destroy.argtypes = [c_void_p]
        self.L = L
        self.h = L.mpv_create()
        if not self.h:
            raise RuntimeError("libmpv не создан")
        for k, v in (("wid", str(int(wid))), ("keep-open", "yes"), ("osc", "no"), ("input-default-bindings", "no"),
                     ("input-vo-keyboard", "no"), ("sub-auto", "no"), ("hwdec", "auto-safe"), ("idle", "yes")):
            L.mpv_set_option_string(self.h, k.encode(), v.encode())
        if L.mpv_initialize(self.h) < 0:
            raise RuntimeError("libmpv не запустился")

    def get(self, name):
        p = self.L.mpv_get_property_string(self.h, name.encode())
        if not p:
            return None
        s = ctypes.cast(p, ctypes.c_char_p).value.decode("utf-8", "ignore")
        self.L.mpv_free(p)
        return s

    def getf(self, name):
        try:
            return float(self.get(name))
        except (TypeError, ValueError):
            return None

    def set(self, name, value):
        self.L.mpv_set_property_string(self.h, name.encode(), str(value).encode("utf-8"))

    def command(self, *args):
        arr = (ctypes.c_char_p * (len(args) + 1))(*[str(a).encode("utf-8") for a in args], None)
        return self.L.mpv_command(self.h, arr)

    def destroy(self):
        try:
            if self.h:
                self.L.mpv_terminate_destroy(self.h)
        finally:
            self.h = None

def collapse_repeats(text):
    """«Gracias gracias gracias…» и «con esto con esto» -> одно повторение (слабые модели зацикливаются)."""
    w = text.split()
    norm = lambda x: x.lower().strip(".,;:!?¿¡")
    changed = True
    while changed:
        changed = False
        for n in range(1, 9):
            i = 0
            while i + 2 * n <= len(w):
                reps = 1
                while i + (reps + 1) * n <= len(w) and [norm(x) for x in w[i + reps * n:i + (reps + 1) * n]] == [norm(x) for x in w[i:i + n]]:
                    reps += 1
                if reps >= (3 if n == 1 else 2):
                    del w[i + n:i + reps * n]
                    changed = True
                else:
                    i += 1
    return " ".join(w)

class SpeechLine:
    """Очередь озвучки: фраза договаривается до конца, следующая ждёт своей очереди (раньше её обрывала следующая).
    Если голос не успевает, предлагается ускорить озвучку или приостанавливать видео."""
    def __init__(self, app, tts):
        self.app, self.tts = app, tts
        self.q = []
        self.current = None
        self.last_hint = 0.0

    def add(self, it):
        self.q.append((it, time.time()))

    def requeue(self, it):
        self.q.insert(0, (it, time.time()))

    def busy(self):
        return bool(self.q) or self.tts.busy()

    def hint(self):
        if not CFG.get("speed_hint", True) or time.time() - self.last_hint < 60:
            return
        self.last_hint = time.time()
        self.app.ui(self.app.show_speed_help, True)

    def pump(self, pos_ms, rate=1.0):
        """Вызывать часто: когда голос свободен, берёт следующую фразу."""
        if self.tts.busy():
            if self.q and time.time() - self.q[0][1] > 1.5:
                self.hint()
            return
        while self.q:
            it, t0 = self.q.pop(0)
            if not CFG.get("pause_speech") and pos_ms is not None and pos_ms > it.end + 8000:
                self.hint()                                            # слишком отстали: фразу пропускаем, а не говорим невпопад
                continue
            self.current = it
            self.app.ui(self.app.subs.show_sub, it.sub, "tr")
            try:
                self.tts.say_now(it.speak, CFG["target"], int(min(220, max(it.pct, int(CFG["speed"])) * max(1.0, rate))), it.mp3)
            except Exception as e:
                log("озвучка: %s" % e)
            if time.time() - t0 > 1.5:
                self.hint()
            return

    def drain(self, stop_evt, timeout=25):
        """Договорить всё, что накопилось."""
        t0 = time.time()
        while self.busy() and not stop_evt.is_set() and time.time() - t0 < timeout:
            self.pump(None)
            time.sleep(0.05)

class MpvBackend:
    """Управление видео в проигрывателе Babelo (libmpv)."""
    def __init__(self, mpv):
        self.m = mpv

    def pos(self):
        return self.m.getf("time-pos")

    def paused(self):
        return self.m.get("pause") == "yes"

    def set_pause(self, on):
        self.m.set("pause", "yes" if on else "no")

    def seek(self, sec):
        self.m.command("seek", sec, "absolute+exact")
        time.sleep(0.15)
        return True

    def volume(self, v):
        self.m.set("volume", int(v))

    def rate(self):
        return self.m.getf("speed") or 1.0

    def in_ad(self):
        return False

    def restore(self):
        pass

class BridgeBackend:
    """Управление видео на странице в браузере через расширение Babelo."""
    def __init__(self, media):
        self.media = media

    def pos(self):
        p = self.media.position_ms()
        return None if p is None else p / 1000.0

    def paused(self):
        st = self.media.info()
        return st is None or not st["playing"]

    def set_pause(self, on):
        if on:
            self.media.pause()
        else:
            self.media.play()

    def seek(self, sec):
        ms = int(sec * 1000)
        self.media.seek(ms)
        return self.media.wait_near(ms, 3.0, 900)

    def volume(self, v):
        BRIDGE.send("volume", None, {"v": None if v is None else v / 100.0})

    def rate(self):
        st = self.media.info()
        return (st or {}).get("rate") or 1.0

    def in_ad(self):
        return BRIDGE.ad_active()

    def restore(self):
        BRIDGE.send("volume", None, {"v": None})

class ItemPlayer:
    """Общая часть проигрывателя файла и перевода по субтитрам видео: переведённые фразы готовятся ВПЕРЁД,
    видео идёт без повторов. Режимы: непрерывный, прерывистый."""
    def init_player(self, app, be):
        self.app = app
        self.be = be
        self.stop_evt = threading.Event()
        self.lock = threading.Lock()
        self.items = {}
        self.ver = 0
        self.cov = []
        self.done = False
        self.duration = 0.0
        self.pipe_id = 0
        self.last_restart = 0.0
        self.buffering = True
        self.elastic = False
        self.guard_until = 0.0
        self.closed = False
        self.error = None
        self.status = "Подготовка перевода…"
        self.src_lang = "…"

    def guard(self, sec=1.5):
        self.guard_until = time.time() + sec

    # --- покрытие: какие участки уже переведены
    def extend_cov(self, a, b):
        with self.lock:
            for iv in self.cov:
                if iv[0] - 0.5 <= a <= iv[1] + 0.5:
                    iv[0] = min(iv[0], a)
                    iv[1] = max(iv[1], b)
                    return
            self.cov.append([a, b])

    def in_cov(self, pos):
        with self.lock:
            return any(iv[0] - 0.6 <= pos <= iv[1] for iv in self.cov)

    def covered(self, pos, lead):
        with self.lock:
            return any(iv[0] - 0.6 <= pos and (iv[1] >= pos + lead or (self.duration and iv[1] >= self.duration - 0.5))
                       for iv in self.cov)

    def restart_pipeline(self, from_s):
        raise NotImplementedError

    def add_segment(self, s0, s1, text, frm, tts):
        target = CFG["target"]
        sents = HUB._sentences(text) or [text]
        lens = [max(1, len(s)) for s in sents]
        total = float(sum(lens))
        t = s0
        for s, ln in zip(sents, lens):
            a, b = t, t + (s1 - s0) * ln / total
            t = b
            try:
                tr, pairs = HUB.translate_aligned(s, frm, target)
            except Exception as e:
                log("перевод фразы: %s" % e)
                continue
            speak = clean_text(tr)[:500]
            if not any(c.isalpha() for c in speak):
                continue
            win = max(1.0, b - a + 0.8)
            pct = int(min(220, max(int(CFG["speed"]), len(speak) / (13.0 * win) * 100)))
            mp3 = tts.prefile(speak, target, pct)
            sub = {"orig": s, "tr": tr, "pairs": pairs, "frm": frm, "to": target}
            it = Item(int(a * 1000), int(b * 1000), sub, speak, mp3, pct)
            with self.lock:
                self.items[it.start] = it
                self.ver += 1

    def wait(self, sec):
        t0 = time.time()
        while time.time() - t0 < sec and not self.stop_evt.is_set():
            time.sleep(0.05)

    def play_until(self, end_s, timeout):
        """Проигрывает до end_s. Возвращает "ok", "paused" (пользователь поставил паузу) или "stop"."""
        t0 = time.time()
        while not self.stop_evt.is_set() and time.time() - t0 < timeout:
            p = self.be.pos()
            if p is not None and p >= end_s:
                return "ok"
            if time.time() - t0 > 0.8 and self.be.paused():
                return "paused"
            time.sleep(0.03)
        return "stop" if self.stop_evt.is_set() else "ok"

    def wait_resume(self):
        """Пользователь на паузе: ждём, пока он снова включит воспроизведение."""
        while not self.stop_evt.is_set():
            if not self.be.paused():
                return True
            time.sleep(0.1)
        return False

    def seek_failed(self):
        log("перемотка видео не сработала")
        self.app.ui(self.app.banner.status, "Перемотка видео не сработала — повтор отрывка пропущен")

    def replay(self, it, tts, speak):
        """Один проход отрывка (с голосом перевода или с оригиналом). Если пользователь ставит паузу, стоим на паузе,
        а после «Пуск» проходим отрывок заново ПОЛНОСТЬЮ — перевод не обрывается."""
        be = self.be
        st, en = it.start / 1000.0, it.end / 1000.0
        target = CFG["target"]
        while not self.stop_evt.is_set():
            self.guard(4)
            be.volume(0 if (speak and CFG["mute_original"]) else 100)
            if not be.seek(st):
                self.seek_failed()
                return False
            if speak:
                try:
                    tts.say_now(it.speak, target, it.pct, it.mp3)
                except Exception as e:
                    log("озвучка: %s" % e)
            be.set_pause(False)
            r = self.play_until(en, en - st + 4)
            if r == "paused":
                tts.stop_now()
                self.app.ui(self.app.banner.status, "Пауза. После «Пуск» отрывок с переводом прозвучит заново, целиком.")
                if not self.wait_resume():
                    return False
                continue
            if r == "stop":
                return False
            be.set_pause(True)
            if speak:
                tts.wait_done(self.stop_evt, 40)                       # перевод договаривается до конца
            be.volume(100)
            return True
        return False

    def run_interrupted(self, it, tts):
        be, app = self.be, self.app
        n = max(1, int(CFG["repeats"]))
        gap = float(CFG["pause_s"])
        self.guard(6)
        be.set_pause(True)
        for r in range(n):
            if self.stop_evt.is_set():
                break
            if r > 0:                                                   # оригинал ещё раз
                app.ui(app.subs.show_sub, it.sub, "orig")
                if not self.replay(it, tts, False):
                    break
            self.wait(gap)                                              # пауза между фразой и переводом
            app.ui(app.subs.show_sub, it.sub, "tr")
            if not self.replay(it, tts, True):
                break
            self.wait(gap)
        app.ui(app.subs.hide)
        app.ui(app.banner.status, None)
        if self.stop_evt.is_set():
            return
        self.guard(4)
        be.seek(it.end / 1000.0)
        be.set_pause(False)

    def play_loop(self):
        com_init()
        tts = Tts()
        be, app = self.be, self.app
        items, starts, ptr, last_ver = [], [], 0, -1
        done_start, seen = -1, set()                                      # что уже поставлено в очередь озвучки
        last_pos, last_t, shown = None, time.time(), None
        elastic_t, last_status, vol_set, pause_item = 0.0, None, None, None
        line = SpeechLine(app, tts)
        while not self.stop_evt.is_set():
            time.sleep(0.04)
            try:
                pos = be.pos()
                if pos is None:
                    if self.error:
                        app.ui(app.banner.status, "Ошибка: %s" % self.error)
                        time.sleep(0.5)
                    continue
                if be.in_ad():                                               # реклама: не переводим, время не сравниваем
                    tts.stop_now()
                    if shown is not None:
                        app.ui(app.subs.hide)
                        shown = None
                    last_pos = None
                    if last_status != "реклама":
                        last_status = "реклама"
                        app.ui(app.banner.status, "Реклама — перевод ждёт основное видео")
                    continue
                now = time.time()
                paused = be.paused()
                mode = CFG["mode"]
                if last_ver != self.ver:
                    with self.lock:
                        items = sorted(self.items.values(), key=lambda x: x.start)
                    starts = [i.start for i in items]
                    last_ver = self.ver
                    ptr = bisect.bisect_right(starts, done_start) if done_start >= 0 else bisect.bisect_left(starts, int(pos * 1000) - 250)
                if last_pos is not None and now > self.guard_until:       # перемотка пользователя
                    expected = last_pos if (paused or self.buffering) else last_pos + (now - last_t) * be.rate()
                    if abs(pos - expected) > 1.5:
                        tts.stop_now()
                        line.q.clear()
                        line.current = None
                        app.ui(app.subs.hide)
                        shown = None
                        done_start = -1
                        seen.clear()
                        ptr = bisect.bisect_left(starts, int(pos * 1000) - 250)
                        if not self.in_cov(pos) and now - self.last_restart > 2:
                            self.restart_pipeline(pos)
                last_pos, last_t = pos, now
                # --- запас вперёд: без готового перевода видео ждёт
                lead = max(3, min(int(CFG["block_sec"]), 60))
                if not self.done and not self.error:
                    if not self.covered(pos, 1.0):
                        if not self.buffering:
                            self.buffering = True
                            self.guard(2.0)
                            be.set_pause(True)
                            tts.stop_now()
                        if not self.in_cov(pos) and now - self.last_restart > 3:
                            self.restart_pipeline(pos)
                    elif self.buffering and self.covered(pos, lead):
                        self.buffering = False
                        self.guard(2.0)
                        be.set_pause(False)
                elif self.buffering and (self.done or self.error):
                    self.buffering = False
                    self.guard(2.0)
                    be.set_pause(False)
                with self.lock:
                    top = max([iv[1] for iv in self.cov] or [0.0])
                pct = int(top * 100 / self.duration) if self.duration else 0
                eta_fn = getattr(self, "eta_text", None) if getattr(self, "eta_on", False) else None
                if self.buffering:
                    if eta_fn:
                        text = "Идёт перевод — это займёт %s. Готово: %d %%" % (eta_fn(top), pct)
                    else:
                        text = "%s %d %%" % (self.status if not self.cov else "Подготовка перевода", pct)
                elif eta_fn and not self.done and not self.error:           # видео уже идёт, перевод дальше готовится в фоне
                    text = "Перевод готовится: %d %% (осталось %s)" % (pct, eta_fn(top))
                else:
                    text = None
                if text != last_status:
                    last_status = text
                    app.ui(app.banner.status, text)
                if self.buffering:
                    continue
                if paused and not self.elastic:                              # пользователь на паузе: перевод ждёт
                    if line.current is not None and pause_item is None:
                        pause_item = line.current                             # эта фраза должна прозвучать целиком после «Пуск»
                    tts.stop_now()
                    continue
                if pause_item is not None:
                    it, pause_item = pause_item, None
                    if pos * 1000 <= it.end + 1500:
                        line.requeue(it)
                target = CFG["target"]
                if mode == "interrupted":
                    if vol_set != 100:
                        be.volume(100)
                        vol_set = 100
                    if ptr < len(items) and pos * 1000 >= items[ptr].end:
                        it = items[ptr]
                        ptr += 1
                        done_start = max(done_start, it.start)
                        if pos * 1000 - it.end < 4000:                 # ни одну фразу не пропускаем
                            self.run_interrupted(it, tts)
                            last_pos = None
                    continue
                v = int(CFG["orig_vol"]) if (mode == "live" and CFG["mute_original"]) else (0 if mode == "continuous" or CFG["mute_original"] else 100)
                if vol_set != v:
                    be.volume(v)
                    vol_set = v
                while ptr < len(items) and pos * 1000 >= items[ptr].start - 250:
                    it = items[ptr]
                    ptr += 1
                    done_start = max(done_start, it.start)
                    if it.start in seen:
                        continue
                    seen.add(it.start)
                    if pos * 1000 <= it.end + 1500:
                        line.add(it)                                        # в очередь: фразу никто не перебьёт
                line.pump(pos * 1000, be.rate())
                over = line.busy() and (bool(line.q) or (line.current is not None and pos * 1000 > line.current.end + 200))
                if over and CFG.get("pause_speech"):                        # галочка «приостанавливать видео»
                    if not self.elastic:
                        self.elastic, elastic_t = True, now
                        self.guard(2.0)
                        be.set_pause(True)
                    elif now - elastic_t > 40:                              # зависший голос не держит видео вечно
                        tts.stop_now()
                        line.q.clear()
                elif self.elastic and not over:
                    self.elastic = False
                    self.guard(2.0)
                    be.set_pause(False)
                if line.current is not None and not tts.busy() and not line.q and pos * 1000 > line.current.end + 200:
                    app.ui(app.subs.hide)
                    line.current = None
            except Exception as e:
                log("воспроизведение: %s" % e)
                time.sleep(0.3)
        tts.stop_now()

class CaptionSession(ItemPlayer):
    """Перевод по субтитрам видео из браузера: субтитры известны заранее, перевод готовится вперёд, видео идёт без повторов.
    Расширение отдаёт субтитры и управляет видео, вся озвучка, субтитры и меню — в программе Babelo."""
    def __init__(self, app, cues, lang):
        self.init_player(app, BridgeBackend(app.media))
        self.cues = sorted([c for c in cues if not c.get("skip")], key=lambda c: c["start"])
        self.src_lang = lang
        self.eta_on = True
        self.t0 = time.time()
        self.duration = max([c["end"] for c in self.cues] or [0.0]) + 1.0
        self.status = "Перевожу субтитры вперёд…"
        start = self.be.pos() or 0.0
        self.start_pos = start
        self.guard(3.0)
        if not self.be.in_ad():
            self.be.set_pause(True)                             # видео ждёт, пока готов первый запас перевода
        threading.Thread(target=self.pipeline, args=(max(0.0, start - 1.0), self.pipe_id), daemon=True).start()
        threading.Thread(target=self.play_loop, daemon=True).start()

    def eta_text(self, top=None):
        """Сколько примерно ещё готовить перевод (по скорости уже сделанного; сначала — по числу фраз)."""
        el = time.time() - self.t0
        done = (top or 0.0) - getattr(self, "start_pos", 0.0)
        if top is not None and el > 3 and done > 3:
            remaining = max(0.0, self.duration - top) / (done / el)
        else:
            per = {"sapi": 0.5, "edge": 1.0, "neural": 1.3}.get(CFG.get("engine"), 0.8)
            remaining = len(self.cues) * per
        return fmt_eta(remaining)

    def restart_pipeline(self, from_s):
        self.pipe_id += 1
        self.last_restart = time.time()
        threading.Thread(target=self.pipeline, args=(max(0.0, from_s - 1.0), self.pipe_id), daemon=True).start()

    def pipeline(self, from_s, pid):
        try:
            if self.src_lang not in LANGS:
                raise RuntimeError("язык видео «%s» не поддерживается" % self.src_lang)
            if self.src_lang == CFG["target"]:
                raise RuntimeError("язык видео уже совпадает с языком перевода")
            HUB.load_nllb(int(CFG["threads"]))
            com_init()
            tts = Tts()
            for c in self.cues:
                if c["end"] < from_s - 0.5:
                    continue
                if self.stop_evt.is_set() or pid != self.pipe_id:
                    return
                self.add_segment(c["start"], c["end"], c["text"], self.src_lang, tts)
                self.extend_cov(from_s, c["end"])
            self.extend_cov(from_s, self.duration + 1.0)
            if from_s <= 1.0:
                self.done = True
            self.status = "Перевод готов"
        except Exception as e:
            self.error = str(e)
            log("субтитры: %s" % e)
            log(traceback.format_exc())
            self.app.ui(self.app.subs.flash, "Субтитры: %s" % str(e)[:100], 6000)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop_evt.set()
        try:
            self.be.restore()
            if self.buffering or self.elastic:
                self.be.set_pause(False)                       # не оставляем видео на паузе
        except Exception:
            pass

class FileSession(ItemPlayer):
    """Проигрыватель файла: звук читается вперёд быстрее реального времени (Whisper), перевод готов заранее."""
    def __init__(self, app, source):
        self.source = source
        self.audio = None
        self.dragging = False
        self.app = app
        self._build_window()
        self.mpv = Mpv(self.vid.winfo_id())
        self.init_player(app, MpvBackend(self.mpv))
        self.mpv.command("loadfile", source)
        self.mpv.set("pause", "yes")
        self.mpv.set("volume", 0)
        threading.Thread(target=self.pipeline, args=(0.0, self.pipe_id), daemon=True).start()
        threading.Thread(target=self.play_loop, daemon=True).start()
        self.app.root.after(300, self._tick_ui)

    # --- окно
    def _build_window(self):
        root = self.app.root
        w = tk.Toplevel(root)
        w.title("Babelo — проигрыватель")
        restore_geom("player", w, "1000x640")
        track_geom("player", w)
        w.configure(bg="black")
        self.win = w
        self.vid = tk.Frame(w, bg="black")
        self.vid.pack(fill="both", expand=True)
        bar = tk.Frame(w, bg="#222")
        bar.pack(fill="x")
        tk.Button(bar, text="⏯", width=4, command=self.toggle_pause).pack(side="left", padx=4, pady=4)
        self.scale = ttk.Scale(bar, from_=0, to=1000, orient="horizontal")
        self.scale.pack(side="left", fill="x", expand=True, padx=6)
        self.scale.bind("<ButtonPress-1>", lambda e: setattr(self, "dragging", True))
        self.scale.bind("<ButtonRelease-1>", self._seek_release)
        self.lbl = tk.Label(bar, text="0:00 / 0:00", fg="white", bg="#222", width=14)
        self.lbl.pack(side="left")
        tk.Button(bar, text="Меню F10", command=self.app.menu.toggle).pack(side="left", padx=4)
        tk.Button(bar, text="⛶", width=3, command=self.fullscreen).pack(side="left", padx=4)
        w.protocol("WM_DELETE_WINDOW", self.app.stop)
        w.update_idletasks()

    def fullscreen(self):
        self.win.attributes("-fullscreen", not bool(self.win.attributes("-fullscreen")))

    def toggle_pause(self):
        if self.buffering:
            return
        self.be.set_pause(not self.be.paused())

    def _seek_release(self, _e):
        self.dragging = False
        if self.duration > 0:
            self.guard()
            self.mpv.command("seek", self.scale.get() / 1000.0 * self.duration, "absolute+exact")

    def _tick_ui(self):
        if self.closed:
            return
        try:
            pos = self.mpv.getf("time-pos") or 0.0
            dur = self.duration or (self.mpv.getf("duration") or 0.0)
            if not self.dragging and dur > 0:
                self.scale.set(pos / dur * 1000)
            fmt = lambda s: "%d:%02d" % (int(s) // 60, int(s) % 60)
            self.lbl.config(text="%s / %s" % (fmt(pos), fmt(dur)))
            self.win.after(300, self._tick_ui)
        except Exception:
            pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop_evt.set()
        try:
            self.mpv.destroy()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass

    def restart_pipeline(self, from_s):
        self.pipe_id += 1
        self.last_restart = time.time()
        threading.Thread(target=self.pipeline, args=(max(0.0, from_s - 1.0), self.pipe_id), daemon=True).start()

    def pipeline(self, from_s, pid):
        try:
            self.status = "Загружаю модели…"
            HUB.load(CFG["whisper"], int(CFG["threads"]))
            if self.audio is None:
                self.status = "Читаю звук файла…"
                from faster_whisper.audio import decode_audio
                self.audio = decode_audio(self.source, sampling_rate=16000)
                self.duration = len(self.audio) / 16000.0
            forced = None if CFG["source"] == "auto" else CFG["source"]
            audio = self.audio[int(from_s * 16000):]
            kw = dict(language=forced, beam_size=1, best_of=1, temperature=0.0, condition_on_previous_text=False)
            try:
                segs, info = HUB.whisper.transcribe(audio, vad_filter=True,
                                                    vad_parameters={"min_silence_duration_ms": 350}, **kw)
            except Exception as e:
                log("без VAD: %s" % e)
                segs, info = HUB.whisper.transcribe(audio, **kw)
            frm = forced or info.language
            self.src_lang = frm
            if frm not in LANGS:
                raise RuntimeError("язык файла «%s» не поддерживается" % frm)
            if frm == CFG["target"]:
                raise RuntimeError("язык файла уже совпадает с языком перевода")
            com_init()
            tts = Tts()
            cov_a = from_s
            for seg in segs:
                if self.stop_evt.is_set() or pid != self.pipe_id:
                    return
                s0, s1 = from_s + seg.start, from_s + seg.end
                text = seg.text.strip()
                if text and len(text) <= (s1 - s0) * 25 + 40:
                    self.add_segment(s0, s1, text, frm, tts)
                self.extend_cov(cov_a, s1)
            self.extend_cov(cov_a, self.duration)
            if from_s <= 1.0:
                self.done = True
            self.status = "Перевод файла готов"
        except Exception as e:
            self.error = str(e)
            log("файл: %s" % e)
            log(traceback.format_exc())
            self.app.ui(self.app.subs.flash, "Файл: %s" % str(e)[:100], 6000)

# ---------------------------------------------------------------- полноценная блокировка рекламы (списки фильтров как у AdBlock/uBlock)
AD_LISTS = [
    ("easylist", ["https://easylist.to/easylist/easylist.txt", "https://easylist-downloads.adblockplus.org/easylist.txt"]),
    ("ruadlist", ["https://easylist-downloads.adblockplus.org/advblock.txt"]),
    ("ublock", ["https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/filters.txt"]),
    ("unbreak", ["https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/unbreak.txt"]),
]
AD_TYPE_MAP = {"Stylesheet": "stylesheet", "Image": "image", "Media": "media", "Font": "font", "Script": "script",
               "XHR": "xmlhttprequest", "Fetch": "xmlhttprequest", "Ping": "ping", "WebSocket": "websocket"}
AD_OPT_TYPES = {"script", "image", "stylesheet", "object", "xmlhttprequest", "subdocument", "ping", "media", "font", "websocket",
                "other", "document"}
AD_TYPE_ALIAS = {"xhr": "xmlhttprequest", "frame": "subdocument", "css": "stylesheet", "doc": "document", "beacon": "ping"}
AD_PROC_RE = re.compile(r":(has-text|-abp-contains|contains|-abp-has|matches-css(?:-before|-after)?|matches-attr|matches-media|"
                        r"matches-path|min-text-length|upward|nth-ancestor|xpath|watch-attr|remove|style)\(")
AD_UNSUPPORTED_SEL = (":others(", ":-abp-properties(", ":matches-property(", ":not-inline(")
AD_SCRIPTLETS = {"abort-on-property-read", "aopr", "abort-on-property-write", "aopw", "abort-current-script", "acs", "acis",
                 "abort-current-inline-script", "abort-on-stack-trace", "aost", "set-constant", "set", "json-prune",
                 "json-prune-fetch-response", "no-fetch-if", "prevent-fetch", "no-xhr-if", "prevent-xhr", "no-setTimeout-if",
                 "nostif", "prevent-setTimeout", "no-setInterval-if", "nosiif", "prevent-setInterval", "nano-setTimeout-booster",
                 "nano-stb", "nano-setInterval-booster", "nano-sib", "addEventListener-defuser", "aeld", "ael-defuser",
                 "prevent-addEventListener", "window.open-defuser", "nowoif", "no-window-open-if", "window-open-defuser",
                 "remove-attr", "ra", "remove-class", "rc", "set-attr", "set-cookie", "set-local-storage-item",
                 "set-session-storage-item", "disable-newtab-links", "alert-buster", "noeval", "href-sanitizer"}
_GIF = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
_JS_NOOP = b"(function(){})();"
AD_STUBS = {
    "noopjs": ("application/javascript", _JS_NOOP), "noop.js": ("application/javascript", _JS_NOOP),
    "noopcss": ("text/css", b""), "noop.css": ("text/css", b""),
    "noopframe": ("text/html", b"<!DOCTYPE html><html><head></head><body></body></html>"),
    "noop.html": ("text/html", b"<!DOCTYPE html><html><head></head><body></body></html>"),
    "nooptext": ("text/plain", b""), "noop.txt": ("text/plain", b""), "empty": ("text/plain", b""),
    "noopmp3-0.1s": ("audio/mpeg", b""), "noop-0.1s.mp3": ("audio/mpeg", b""),
    "noopmp4-1s": ("video/mp4", b""), "noop-1s.mp4": ("video/mp4", b""),
    "1x1.gif": ("image/gif", __import__("base64").b64decode(_GIF)), "1x1-transparent.gif": ("image/gif", __import__("base64").b64decode(_GIF)),
    "2x2.png": ("image/png", __import__("base64").b64decode(_PNG)), "2x2-transparent.png": ("image/png", __import__("base64").b64decode(_PNG)),
    "3x2.png": ("image/png", __import__("base64").b64decode(_PNG)), "3x2-transparent.png": ("image/png", __import__("base64").b64decode(_PNG)),
    "32x32.png": ("image/png", __import__("base64").b64decode(_PNG)), "32x32-transparent.png": ("image/png", __import__("base64").b64decode(_PNG)),
    "google-analytics_analytics.js": ("application/javascript", b"window.ga=window.ga||function(){};window.ga.loaded=true;window.dataLayer=window.dataLayer||[];"),
    "google-analytics_ga.js": ("application/javascript", b"window._gaq=window._gaq||{push:function(){}};"),
    "googletagmanager_gtm.js": ("application/javascript", b"window.dataLayer=window.dataLayer||[];window.google_tag_manager=window.google_tag_manager||{};"),
    "googlesyndication_adsbygoogle.js": ("application/javascript", b"window.adsbygoogle=window.adsbygoogle||[];window.adsbygoogle.loaded=true;window.adsbygoogle.push=function(){};"),
    "googletagservices_gpt.js": ("application/javascript", b"(function(){var c=function(){return c};var g=window.googletag=window.googletag||{};g.cmd=g.cmd||[];g.cmd.push=function(f){try{f()}catch(e){}};g.apiReady=true;g.pubadsReady=true;['pubads','defineSlot','defineOutOfPageSlot','enableServices','display','addService','setTargeting','collapseEmptyDivs','disableInitialLoad','enableSingleRequest','companionAds','sizeMapping','refresh','destroySlots'].forEach(function(n){g[n]=c});})();"),
    "doubleclick_instream_ad_status.js": ("application/javascript", _JS_NOOP),
}

def ad_stub(name):
    return AD_STUBS.get((name or "").lower())

_AD_TOKEN = re.compile(r"[a-z0-9%]{3,}")
_AD_COMMON = {"http", "https", "www", "com", "html", "net", "org"}

def reg_domain(host):
    parts = host.split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "org", "net", "gov", "ac", "edu"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])

def host_suffixes(host):
    parts = host.split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]

def host_in(host, dset):
    return any(host == d or host.endswith("." + d) for d in dset)

def abp_regex(pat, left, right):
    if left == "re":
        return re.compile(pat, re.I)
    rx = re.escape(pat).replace(r"\*", ".*").replace(r"\^", r"(?:[^\w.%-]|$)")
    prefix = r"^(?:[\w-]+:)?//(?:[^/?#]*\.)?" if left == "host" else ("^" if left == "start" else "")
    return re.compile(prefix + rx + ("$" if right else ""), re.I)

def abp_token(pat, left, right):
    """Самый длинный «безопасный» кусок правила: по нему правило ищется быстро, а не перебором всех."""
    best = ""
    for m in re.finditer(r"[a-z0-9%]+", pat):
        tok, a, b = m.group(0), m.start(), m.end()
        if len(tok) < 3 or tok in _AD_COMMON:
            continue
        if a == 0 and not left:
            continue
        if a > 0 and pat[a - 1] == "*":
            continue
        if b == len(pat) and not right:
            continue
        if b < len(pat) and pat[b] == "*":
            continue
        if len(tok) > len(best):
            best = tok
    return best

def abp_opts(o):
    """Параметры правила после «$». None — правило использует то, что мы не умеем (csp, replace, header…): пропускаем его."""
    third, inc, exc, dinc, dexc, ex = None, set(), set(), set(), set(), {}
    for x in o.split(","):
        x = x.strip().lower()
        if not x:
            continue
        neg = x.startswith("~")
        k = x[1:] if neg else x
        k = AD_TYPE_ALIAS.get(k, k)
        if k in ("third-party", "3p"):
            third = not neg
        elif k in ("first-party", "1p"):
            third = neg
        elif k in AD_OPT_TYPES:
            (exc if neg else inc).add(k)
        elif k in ("important", "match-case"):
            if k == "important":
                ex["important"] = True
        elif k == "all":
            ex["all"] = True
        elif k in ("generichide", "ghide"):
            ex["gh"] = True
        elif k in ("elemhide", "ehide"):
            ex["eh"] = True
        elif k in ("specifichide", "shide"):
            ex["sh"] = True
        elif k == "badfilter":
            ex["badfilter"] = True
        elif k == "empty":
            ex["redirect"] = "nooptext"
        elif k == "mp4":
            ex["redirect"] = "noopmp4-1s"
        elif k.startswith(("domain=", "from=")):
            for d in k.split("=", 1)[1].split("|"):
                if d.startswith("~"):
                    dexc.add(d[1:])
                elif d:
                    dinc.add(d)
        elif k.startswith("denyallow="):
            ex["denyallow"] = set(k[10:].split("|"))
        elif k.startswith("to="):
            ex["to_inc"] = {d for d in k[3:].split("|") if d and not d.startswith("~")}
            ex["to_exc"] = {d[1:] for d in k[3:].split("|") if d.startswith("~")}
        elif k.startswith("method="):
            ex["method"] = set(k[7:].split("|"))
        elif k.startswith(("redirect=", "redirect-rule=")):
            ex["redirect"] = k.split("=", 1)[1]
        elif k.startswith("removeparam="):
            ex["removeparam"] = x.split("=", 1)[1]                 # регистр значения сохраняем
        else:
            return None
    return (third, frozenset(inc) or None, frozenset(exc), frozenset(dinc), frozenset(dexc), ex or None)

def abp_opts_ok(o, third, kind, page_host, host="", method="", docs=False):
    t, inc, exc, dinc, dexc, ex = o
    if t is not None and t != third:
        return False
    if kind == "document":
        if docs:                                                   # вырезание параметров касается и самих страниц
            if inc is not None and "document" not in inc:
                return False
        elif not ((inc and "document" in inc) or (ex and ex.get("all"))):
            return False                                           # обычные правила главные страницы не трогают
    elif inc is not None and kind not in inc:
        return False
    if kind in exc:
        return False
    if dinc and not (page_host and host_in(page_host, dinc)):
        return False
    if dexc and page_host and host_in(page_host, dexc):
        return False
    if ex:
        if ex.get("denyallow") and host_in(host, ex["denyallow"]):
            return False
        if ex.get("to_inc") and not host_in(host, ex["to_inc"]):
            return False
        if ex.get("to_exc") and host_in(host, ex["to_exc"]):
            return False
        if ex.get("method") and method.lower() not in ex["method"]:
            return False
    return True

NO_OPTS = (None, None, frozenset(), frozenset(), frozenset(), None)

def scriptlet_bundle(host, rules):
    """Скрипт для документов этого сайта: вызывает скриптлеты (библиотека уже вставлена в страницу)."""
    return ("(function(){var H=%s;if(location.hostname!==H&&!location.hostname.endsWith('.'+H))return;var S=window.__babeloSL;"
            "if(!S)return;%s.forEach(function(r){S.run(r[0],r.slice(1));});})();" % (json.dumps(host), json.dumps(rules)))

class AdEngine:
    """Блокировщик рекламы: сетевые правила (EasyList/RU AdList/uBlock), перенаправления на заглушки, вырезание параметров,
    скрытие блоков (в том числе по тексту и сложным условиям) и скриптлеты uBlock."""
    def __init__(self):
        self.ready = False
        self.loading = False
        self.info = "Фильтры ещё не загружены"
        self.blocked = 0
        self._reset()

    def _reset(self):
        self.hosts, self.idx, self.rest = {}, {}, []
        self.ex_hosts, self.ex_idx, self.ex_rest = {}, {}, []
        self.param_rules = []
        self.c_idx, self.c_always, self.c_dom, self.c_exc = {}, [], {}, {}
        self.p_dom, self.p_gen = {}, []
        self.s_dom, self.s_gen, self.s_exc = {}, [], {}
        self.site_allow, self.site_gh, self.site_eh = set(), set(), set()
        self.n_net = self.n_cos = self.n_scr = 0

    # ---------- разбор строки списка
    def add_line(self, line):
        if not line or line[0] in "![":
            return
        for sep in ("#?#", "#@#", "##"):
            if sep in line:
                self._cosmetic(line, sep)
                return
        if "#$#" in line:
            self._cosmetic_css(line)
            return
        if "#%#" in line or "#@$#" in line or "#@%#" in line or "$$" in line:
            return                                                   # фрагменты ABP и фильтры HTML — не поддерживаем
        exc = line.startswith("@@")
        if exc:
            line = line[2:]
        opts = None
        j = line.lower().find("removeparam=")
        i = line.rfind("$", 0, j) if j > 0 else line.rfind("$")        # значение removeparam может быть регулярным выражением
        ok = i > 0 and (j > 0 or (re.match(r"^[~\w\-,=|.*:/%!]+$", line[i + 1:]) and not (line[0] == "/" and line.endswith("/"))))
        if ok:
            opts = abp_opts(line[i + 1:])
            if opts is None:
                return
            line = line[:i]
        elif i == 0:
            return
        if opts is None:
            opts = NO_OPTS
        ex = opts[5] or {}
        if ex.get("badfilter"):
            return
        if len(line) >= 2 and line[0] == "/" and line[-1] == "/":
            left, core, right = "re", line[1:-1], False                # регулярное выражение
        else:
            left = "host" if line.startswith("||") else ("start" if line.startswith("|") else "")
            core = line[2:] if left == "host" else (line[1:] if left == "start" else line)
            right = core.endswith("|")
            if right:
                core = core[:-1]
            core = core.lower()
        if not core:
            if not ex.get("removeparam"):
                return
            core = "*"
        if exc and left == "host":
            m = re.match(r"^([a-z0-9.-]+)\^?$", core)
            if m and opts[1] and "document" in opts[1]:              # @@||сайт^$document — сайт без блокировки
                self.site_allow.add(m.group(1))
                return
            if m and (ex.get("gh") or ex.get("eh") or ex.get("sh")):   # @@||сайт^$generichide и т. п.
                (self.site_eh if ex.get("eh") else self.site_gh).add(m.group(1))
                return
        if ex.get("removeparam"):
            if not exc:
                self.n_net += 1
                self.param_rules.append([core, left, right, opts, None, ex["removeparam"]])
            return
        hosts, idx, rest = (self.ex_hosts, self.ex_idx, self.ex_rest) if exc else (self.hosts, self.idx, self.rest)
        self.n_net += 1
        m = re.match(r"^([a-z0-9.-]+)\^?$", core) if left == "host" and not right else None
        if m and "." in m.group(1):
            hosts.setdefault(m.group(1), []).append(opts)
            return
        rule = [core, left, right, opts, None]                       # [шаблон, якорь, конец, параметры, скомпилированный]
        tok = abp_token(core, left, right) if left != "re" else ""
        if tok:
            idx.setdefault(tok, []).append(rule)
        else:
            rest.append(rule)

    def _cosmetic(self, line, sep):
        exc = sep == "#@#"
        dom, sel = line.split(sep, 1)
        sel = sel.strip()
        if not sel:
            return
        domains = [d.lower() for d in dom.split(",") if d and not d.startswith("~")]
        if sel.startswith("+js("):
            self._scriptlet(domains, sel, exc)
            return
        if sel.startswith("^") or any(b in sel for b in AD_UNSUPPORTED_SEL):
            return
        if exc:
            for d in domains or ["*"]:
                self.c_exc.setdefault(d, set()).add(sel)
            return
        self.n_cos += 1
        if AD_PROC_RE.search(sel):                                  # «процедурное» правило: сложные условия решает страница
            if domains:
                for d in domains:
                    self.p_dom.setdefault(d, []).append(sel)
            elif len(self.p_gen) < 3000:
                self.p_gen.append(sel)
            return
        if domains:
            for d in domains:
                self.c_dom.setdefault(d, []).append(sel)
            return
        m = re.search(r"[.#]([A-Za-z_][\w-]*)", sel)
        if m:
            self.c_idx.setdefault(sel[m.start()] + m.group(1), []).append(sel)
        elif len(self.c_always) < 4000:
            self.c_always.append(sel)

    def _cosmetic_css(self, line):
        """domain#$#селектор { свойства } — то же, что :style(...)"""
        dom, body = line.split("#$#", 1)
        m = re.match(r"^(.+?)\s*\{\s*(.+?)\s*\}\s*$", body.strip())
        if not m or "abp-" in body:
            return
        sel = "%s:style(%s)" % (m.group(1), m.group(2))
        domains = [d.lower() for d in dom.split(",") if d and not d.startswith("~")]
        self.n_cos += 1
        for d in domains or ["*"]:
            if d == "*":
                if len(self.p_gen) < 3000:
                    self.p_gen.append(sel)
            else:
                self.p_dom.setdefault(d, []).append(sel)

    def _scriptlet(self, domains, sel, exc):
        inner = sel[4:]
        if inner.endswith(")"):
            inner = inner[:-1]
        args = [a.strip().replace("\\,", ",") for a in re.split(r"(?<!\\),", inner)]
        if exc:
            for d in domains or ["*"]:
                self.s_exc.setdefault(d, set()).add(json.dumps(args) if args and args[0] else "ALL")
            return
        if not args or args[0] not in AD_SCRIPTLETS:
            return                                                   # неизвестные и «trusted-…» скриптлеты пропускаем
        self.n_scr += 1
        if domains:
            for d in domains:
                self.s_dom.setdefault(d, []).append(args)
        else:
            self.s_gen.append(args)

    # ---------- проверка запроса
    def _match(self, low, host, kind, third, page_host, method, hosts, idx, rest):
        """Возвращает параметры сработавшего правила или None."""
        for suf in host_suffixes(host):
            for o in hosts.get(suf, ()):
                if abp_opts_ok(o, third, kind, page_host, host, method):
                    return o
        cands = []
        for tok in set(_AD_TOKEN.findall(low)):
            r = idx.get(tok)
            if r:
                cands.extend(r)
        for rule in cands + rest:
            if not abp_opts_ok(rule[3], third, kind, page_host, host, method):
                continue
            if rule[4] is None:
                try:
                    rule[4] = abp_regex(rule[0], rule[1], rule[2])
                except re.error:
                    rule[4] = False
            if rule[4] and rule[4].search(low):
                return rule[3]
        return None

    def site_allowed(self, page_host):
        return bool(page_host) and any(x in self.site_allow for x in host_suffixes(page_host))

    def decide(self, url, kind, page_host, method="GET"):
        """None — пропустить; ("block",); ("redirect", имя заглушки); ("url", новый адрес без лишних параметров)."""
        if not self.ready or self.site_allowed(page_host):
            return None
        import urllib.parse
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if not host:
            return None
        third = bool(page_host) and reg_domain(host) != reg_domain(page_host)
        low = url.lower()
        m = self._match(low, host, kind, third, page_host, method, self.hosts, self.idx, self.rest)
        if m is not None and not (m[5] or {}).get("important"):
            if self._match(low, host, kind, third, page_host, method, self.ex_hosts, self.ex_idx, self.ex_rest) is not None:
                m = None
        if m is not None:
            red = (m[5] or {}).get("redirect")
            return ("redirect", red) if red else ("block",)
        if self.param_rules and "?" in url:
            new = self._strip_params(url, low, host, kind, third, page_host, method)
            if new:
                return ("url", new)
        return None

    def _strip_params(self, url, low, host, kind, third, page_host, method):
        import urllib.parse
        sp = urllib.parse.urlsplit(url)
        pairs = sp.query.split("&")
        out = pairs
        for rule in self.param_rules:
            if not abp_opts_ok(rule[3], third, kind, page_host, host, method, docs=True):
                continue
            if rule[4] is None:
                try:
                    rule[4] = abp_regex(rule[0], rule[1], rule[2])
                except re.error:
                    rule[4] = False
            if not rule[4] or not rule[4].search(low):
                continue
            spec = rule[5]
            m = re.match(r"^/(.+)/(i?)$", spec)
            if m:
                try:
                    rx = re.compile(m.group(1), re.I if m.group(2) else 0)
                except re.error:
                    continue
                out = [p for p in out if not rx.search(urllib.parse.unquote_plus(p))]
            elif spec.startswith("~"):
                keep = set(spec[1:].split("|"))
                out = [p for p in out if p.split("=", 1)[0] in keep]
            else:
                names = set(spec.split("|"))
                out = [p for p in out if p.split("=", 1)[0] not in names]
        if len(out) == len(pairs):
            return None
        return urllib.parse.urlunsplit((sp.scheme, sp.netloc, sp.path, "&".join(p for p in out if p), sp.fragment))

    def should_block(self, url, kind, page_host):
        d = self.decide(url, kind, page_host)
        return d is not None and d[0] in ("block", "redirect")

    def cosmetic(self, host, classes, ids, first):
        """(обычные селекторы, процедурные правила) для страницы: по её классам и id плюс правила для этого сайта."""
        host = (host or "").lower()
        if not self.ready or self.site_allowed(host):
            return [], []
        sufs = host_suffixes(host) if host else []
        if any(x in self.site_eh for x in sufs):
            return [], []
        generic = not any(x in self.site_gh for x in sufs)
        out, proc = [], []
        if first:
            if generic:
                out += self.c_always
                proc += self.p_gen
            for d in sufs:
                out += self.c_dom.get(d, [])
                proc += self.p_dom.get(d, [])
        if generic:
            for c in classes[:3000]:
                out += self.c_idx.get("." + c, [])
            for i in ids[:3000]:
                out += self.c_idx.get("#" + i, [])
        exc = set(self.c_exc.get("*", set()))
        for d in sufs:
            exc |= self.c_exc.get(d, set())
        return [x for x in out if x not in exc][:8000], [x for x in proc if x not in exc][:1500]

    def scriptlets_for(self, host):
        host = (host or "").lower()
        if not self.ready or not host or self.site_allowed(host):
            return []
        sufs = host_suffixes(host)
        exc = set(self.s_exc.get("*", set()))
        for d in sufs:
            exc |= self.s_exc.get(d, set())
        if "ALL" in exc:
            return []
        rules = list(self.s_gen)
        for d in sufs:
            rules += self.s_dom.get(d, [])
        return [r for r in rules if json.dumps(r) not in exc][:200]

    # ---------- загрузка и обновление списков (в фоне; сначала берутся сохранённые)
    def load(self, force=False):
        if self.loading:
            return
        self.loading = True
        try:
            import requests
            d = os.path.join(DATA, "adblock")
            os.makedirs(d, exist_ok=True)
            texts, newest = [], 0.0
            for name, urls in AD_LISTS:
                path = os.path.join(d, name + ".txt")
                stale = force or not os.path.exists(path) or time.time() - os.path.getmtime(path) > 3 * 86400
                if stale:
                    for u in urls:
                        try:
                            r = requests.get(u, timeout=60, headers={"User-Agent": "Babelo-adblock/2"})
                            r.raise_for_status()
                            if len(r.content) < 2000:
                                continue
                            with open(path + ".tmp", "wb") as f:
                                f.write(r.content)
                            os.replace(path + ".tmp", path)
                            break
                        except Exception as e:
                            log("список фильтров %s: %s" % (name, str(e)[:80]))
                if os.path.exists(path):
                    with open(path, encoding="utf-8", errors="replace") as f:
                        texts.append(f.read())
                    newest = max(newest, os.path.getmtime(path))
            self.ready = False
            self._reset()
            bad = set()                                               # $badfilter отменяет такое же правило
            for text in texts:
                for line in text.splitlines():
                    if "badfilter" in line and "$" in line and "##" not in line:
                        t = re.sub(r",badfilter|badfilter,", "", line.strip())
                        bad.add(t[:-10] if t.endswith("$badfilter") else t)
            for text in texts:
                for line in text.splitlines():
                    l = line.strip()
                    if bad and l in bad:
                        continue
                    try:
                        self.add_line(l)
                    except Exception:
                        pass
            try:
                with open(os.path.join(DATA, "adblock-user.txt"), encoding="utf-8") as f:     # свои правила (синтаксис AdBlock)
                    for line in f:
                        self.add_line(line.strip())
            except OSError:
                pass
            try:
                with open(os.path.join(DATA, "adblock-allow.txt"), encoding="utf-8") as f:
                    for line in f:
                        h = line.split("#")[0].strip().lower()
                        if h:
                            self.site_allow.add(h)
            except OSError:
                pass
            for dom in ad_domains():
                self.hosts.setdefault(dom, []).append(NO_OPTS)
            self.ready = self.n_net > 100 or bool(self.hosts)
            when = time.strftime("%d.%m.%Y", time.localtime(newest)) if newest else "—"
            self.info = ("Фильтры: %d правил блокировки, %d правил скрытия, %d скриптлетов, списки от %s" % (self.n_net, self.n_cos, self.n_scr, when)
                         if self.n_net > 100 else "Списки фильтров не скачались — работает запасной список доменов")
            log(self.info)
        except Exception as e:
            self.info = "Фильтры: ошибка (%s)" % str(e)[:80]
            log(traceback.format_exc())
        finally:
            self.loading = False

ADBLOCK = AdEngine()

# ---------------------------------------------------------------- свой браузер Babelo
BROWSER_SHIM = r"""
const pend = {};
let seq = 0;
window.__babeloReply = (id, js) => { const cb = pend[id]; if (cb) { delete pend[id]; try { cb(JSON.parse(js)); } catch (e) { cb(null); } } };
const chrome = {
  runtime: {
    lastError: null,
    getManifest: () => ({ version: "__EXTVER__" }),
    sendMessage: (msg, cb) => {
      cb = cb || (() => {});
      if (!msg || msg.type !== "local") { cb({ ok: false }); return; }
      const id = ++seq;
      pend[id] = (data) => cb(data ? { ok: true, data } : { ok: false });
      try { window.babeloPost(JSON.stringify({ id, path: msg.path, body: msg.body || null })); }
      catch (e) { delete pend[id]; cb({ ok: false, error: String(e) }); return; }
      setTimeout(() => { if (pend[id]) { delete pend[id]; cb({ ok: false, error: "timeout" }); } }, 20000);
    }
  },
  storage: { local: { get: (k, cb) => cb({}), set: (o, cb) => { if (cb) cb(); } } }
};
"""

def media_endpoint(path, body):
    """Тот же обмен, что у расширения: состояние видео -> команда; результат команды; проверка связи."""
    if path == "/media/state":
        cmd = BRIDGE.update(body)
        return {"cmd": cmd, "session": BRIDGE.session, "ext": ext_version(), "pinned": BRIDGE.pinned}
    if path == "/media/result":
        BRIDGE.put_result(int(body.get("id", 0)), body.get("data"))
        return {}
    if path == "/adblock/cosmetic":
        sel, proc = ADBLOCK.cosmetic(body.get("host", ""), body.get("classes") or [], body.get("ids") or [], bool(body.get("first")))
        return {"sel": sel, "proc": proc}
    if path == "/ping":
        return {"ok": True, "build": APP_BUILD, "ext": ext_version()}
    return None

AD_DOMAINS = [
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "googletagservices.com", "adservice.google.com",
    "2mdn.net", "adnxs.com", "adsrvr.org", "criteo.com", "criteo.net", "taboola.com", "outbrain.com", "rubiconproject.com",
    "pubmatic.com", "openx.net", "casalemedia.com", "amazon-adsystem.com", "moatads.com", "advertising.com", "adform.net",
    "smartadserver.com", "teads.tv", "mgid.com", "revcontent.com", "bidswitch.net", "contextweb.com", "lijit.com",
    "sharethrough.com", "33across.com", "indexww.com", "triplelift.com", "media.net", "adcolony.com", "applovin.com",
    "inmobi.com", "vungle.com", "chartboost.com", "adsafeprotected.com", "doubleverify.com", "serving-sys.com",
    "popads.net", "popcash.net", "propellerads.com", "exoclick.com", "trafficjunky.com", "juicyads.com", "adsterra.com",
    "clickadu.com", "onclickads.net", "hilltopads.net", "yandexadexchange.net", "an.yandex.ru", "adfox.ru", "begun.ru",
    "adriver.ru", "ad.mail.ru"]

def ad_domains():
    """Встроенный список + свои домены из %LOCALAPPDATA%\\Babelo\\adblock-extra.txt (по одному в строке)."""
    doms = list(AD_DOMAINS)
    try:
        with open(os.path.join(DATA, "adblock-extra.txt"), encoding="utf-8") as f:
            for line in f:
                d = line.split("#")[0].strip().lower()
                if d:
                    doms.append(d)
    except OSError:
        pass
    return doms

def ad_block_patterns():
    pats = []
    for d in ad_domains():
        pats += ["*://%s/*" % d, "*://*.%s/*" % d]
    return pats + ["*://*.youtube.com/pagead/*", "*://www.youtube.com/api/stats/ads*", "*://www.youtube.com/ptracking*",
                   "*://www.youtube.com/get_midroll_info*", "*://*/pagead/ads?*"]

def is_ad_url(url):
    import urllib.parse
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if any(host == d or host.endswith("." + d) for d in ad_domains()):
        return True
    try:
        return ADBLOCK.should_block(url, "other", "")
    except Exception:
        return False

def browser_inject_script():
    """Тот же код, что у расширения (субтитры, управление видео), но внутри собственного окна: без расширений."""
    def rd(name):
        with open(os.path.join(EXT_DIR, name), encoding="utf-8") as f:
            return f.read()
    ads = ""
    if CFG.get("br_adblock", True):
        try:
            safe = lambda js: "try{\n" + js + "\n}catch(e){}\n"           # сбой одной части не должен ломать остальные
            if CFG.get("br_adv", True):
                ads += safe(rd("scriptlets.js")) + safe(rd("procedural.js"))
            ads += safe(rd("adblock.js"))
        except OSError:
            log("файлы блокировщика не найдены")
    return ("window.__babeloBuiltin = true;\n(function(){\n" + BROWSER_SHIM.replace("__EXTVER__", ext_version()) + "\n" +
            rd("core.js") + "\n" + rd("content_main.js") + "\n" + ads + rd("content.js") + "\n})();")

def find_browser_exe(which="auto"):
    rels = {"chrome": r"Google\Chrome\Application\chrome.exe", "edge": r"Microsoft\Edge\Application\msedge.exe"}
    order = ["chrome", "edge"] if which in ("auto", "chrome") else ["edge", "chrome"]
    if which in ("chrome", "edge"):
        order = [which] + [x for x in order if x != which]          # выбранный первым, второй — запасной
    for name in order:
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
            if base and os.path.exists(os.path.join(base, rels[name])):
                return os.path.join(base, rels[name])
    return None

def normalize_url(text, search="google"):
    """Адрес, домен или слова -> ссылка; слова ищутся в Google (или на YouTube)."""
    import urllib.parse
    t = (text or "").strip()
    if not t:
        return ""
    if re.match(r"^[a-z][a-z0-9+.-]*://", t, re.I):
        return t
    if " " not in t and "." in t:
        return "https://" + t
    if search == "youtube":
        return "https://www.youtube.com/results?search_query=" + urllib.parse.quote(t)
    return "https://www.google.com/search?q=" + urllib.parse.quote(t)

def prepare_browser_profile(profile):
    """Настройки профиля до запуска: закладки на виду, вопрос «куда сохранить» при скачивании, своя папка загрузок."""
    d = os.path.join(profile, "Default")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "Preferences")
    try:
        with open(path, encoding="utf-8") as f:
            prefs = json.load(f)
    except Exception:
        prefs = {}

    def setp(dotted, value):
        cur = prefs
        parts = dotted.split(".")
        for k in parts[:-1]:
            cur = cur.setdefault(k, {})
        cur[parts[-1]] = value
    setp("bookmark_bar.show_on_all_tabs", True)
    setp("translate.enabled", True)
    if CFG.get("br_adblock", True):
        setp("profile.default_content_setting_values.popups", 2)               # всплывающие окна запрещены
    setp("download.prompt_for_download", bool(CFG.get("br_ask_dir", True)))
    folder = (CFG.get("br_dl_dir") or "").strip()
    if folder:
        os.makedirs(folder, exist_ok=True)
        setp("download.default_directory", folder)
        setp("savefile.default_directory", folder)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False)

_SENT_END = re.compile(r"[.!?…。！？][\"')»”]*$")
_SOUND_TAG = re.compile(r"^\s*(\[.*\]|\(.*\)|♪.*)\s*$")

def parse_timedtext(body):
    """Ответ YouTube с субтитрами (json3, srv3 или старый xml) -> [{start, end, text}] в секундах."""
    import html
    out = []
    t = body.lstrip()
    if t.startswith("{"):
        for ev in (json.loads(t).get("events") or []):
            text = re.sub(r"\s*\n\s*", " ", "".join(sg.get("utf8", "") for sg in (ev.get("segs") or []))).strip()
            if text:
                start = (ev.get("tStartMs") or 0) / 1000.0
                out.append({"start": start, "end": start + ((ev.get("dDurationMs") or 0) / 1000.0 or 2.0), "text": text})
    else:
        for m in re.finditer(r"<p\b([^>]*)>(.*?)</p>", t, re.S):                       # srv3
            a = m.group(1)
            ts, ds = re.search(r'\bt="(\d+)"', a), re.search(r'\bd="(\d+)"', a)
            text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))).strip()
            if ts and text:
                start = int(ts.group(1)) / 1000.0
                out.append({"start": start, "end": start + (int(ds.group(1)) / 1000.0 if ds else 2.0), "text": text})
        if not out:
            for m in re.finditer(r"<text\b([^>]*)>(.*?)</text>", t, re.S):             # старый формат
                a = m.group(1)
                ss, dd = re.search(r'\bstart="([\d.]+)"', a), re.search(r'\bdur="([\d.]+)"', a)
                text = re.sub(r"\s+", " ", html.unescape(m.group(2))).strip()
                if ss and text:
                    start = float(ss.group(1))
                    out.append({"start": start, "end": start + (float(dd.group(1)) if dd else 2.0), "text": text})
    out.sort(key=lambda c: c["start"])
    for i in range(len(out) - 1):
        if out[i]["end"] > out[i + 1]["start"] + 0.3:
            out[i]["end"] = out[i + 1]["start"] + 0.3
    return out

def group_cues(cues, spaceless=False):
    """Короткие реплики -> фразы (так перевод и озвучка звучат естественнее)."""
    groups, cur = [], None
    join = (lambda a, b: a + b) if spaceless else (lambda a, b: a + " " + b)
    for c in cues:
        if _SOUND_TAG.match(c["text"]):
            if cur:
                groups.append(cur)
                cur = None
            groups.append({"start": c["start"], "end": c["end"], "text": c["text"], "skip": True})
            continue
        if cur is None:
            cur = {"start": c["start"], "end": c["end"], "text": c["text"]}
            continue
        gap, dur = c["start"] - cur["end"], c["end"] - cur["start"]
        ended = bool(_SENT_END.search(cur["text"])) and cur["end"] - cur["start"] >= 2.5
        if gap > 1.2 or dur > 11 or ended or len(cur["text"]) > 220:
            groups.append(cur)
            cur = {"start": c["start"], "end": c["end"], "text": c["text"]}
        else:
            cur["text"] = join(cur["text"], c["text"])
            cur["end"] = c["end"]
    if cur:
        groups.append(cur)
    return groups

def video_key(url):
    import urllib.parse
    u = urllib.parse.urlparse(url or "")
    key = "%s://%s%s" % (u.scheme, u.netloc, u.path)
    if (u.hostname or "").endswith("youtube.com"):
        key += "?v=" + ((urllib.parse.parse_qs(u.query).get("v") or [""])[0])
    return key

class PageConn(threading.Thread):
    """Одна страница встроенного браузера: подключаемся по протоколу отладки, вставляем наш код, отвечаем на его запросы."""
    def __init__(self, br, target):
        super().__init__(daemon=True)
        self.br, self.target, self.ws = br, target, None
        self.lock = threading.Lock()
        self.n = 0
        self.main_frame = None
        self.page_url = ""
        self.sl_hosts = set()
        self.waiters = {}
        self.caps = None                                   # субтитры видео, которые загрузил плеер страницы

    def call(self, method, params=None, timeout=3.0):
        """Команда странице с ответом (адрес, заголовок, видимость вкладки)."""
        ev = threading.Event()
        with self.lock:
            self.n += 1
            mid = self.n
            self.waiters[mid] = [ev, None]
            self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        ev.wait(timeout)
        with self.lock:
            w = self.waiters.pop(mid, None)
        return w[1] if w and w[0].is_set() else None

    def page_host(self):
        import urllib.parse
        return (urllib.parse.urlparse(self.page_url).hostname or "").lower()

    def _grab(self, p):
        rid, url = p["requestId"], p.get("request", {}).get("url", "")
        try:
            if int(p.get("responseStatusCode") or 0) == 200:
                r = self.call("Fetch.getResponseBody", {"requestId": rid}, 8.0)
                if r and not r.get("__error"):
                    body = r.get("body", "")
                    if r.get("base64Encoded"):
                        import base64
                        body = base64.b64decode(body).decode("utf-8", "replace")
                    self.save_captions(url, body)
        except Exception as e:
            log("субтитры из сети: %s" % e)
        finally:
            r = self.call("Fetch.continueResponse", {"requestId": rid}, 3.0)
            if r is None or r.get("__error"):
                self.send("Fetch.continueRequest", {"requestId": rid})

    def save_captions(self, url, body):
        import urllib.parse
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if "tlang" in q:
            return                                                         # переведённые YouTube субтитры не нужны
        lang = ((q.get("lang") or [""])[0] or "en").split("-")[0]
        cues = parse_timedtext(body)
        if not cues:
            return
        self.caps = {"lang": lang, "cues": group_cues(cues, lang in ("zh", "ja")), "vkey": video_key(self.page_url),
                     "t": time.time(), "kind": (q.get("kind") or ["manual"])[0]}
        log("субтитры YouTube получены из сети: %s, %d реплик" % (lang, len(cues)))

    def install_scriptlets(self, host, now=False):
        """Скриптлеты для сайта вставляются в документы этого сайта ДО скриптов страницы."""
        if not (CFG.get("br_adblock", True) and CFG.get("br_adv", True) and ADBLOCK.ready) or not host or host in self.sl_hosts:
            return
        self.sl_hosts.add(host)
        rules = ADBLOCK.scriptlets_for(host)
        if not rules:
            return
        src = scriptlet_bundle(host, rules)
        self.send("Page.addScriptToEvaluateOnNewDocument", {"source": src})
        if now:
            self.send("Runtime.evaluate", {"expression": src})

    def on_paused(self, p):
        """Каждый запрос страницы: блокируется, подменяется заглушкой, очищается от лишних параметров или пропускается."""
        import urllib.parse
        if "responseStatusCode" in p or "responseErrorReason" in p:        # ответ с субтитрами YouTube — забираем тело
            threading.Thread(target=self._grab, args=(p,), daemon=True).start()
            return
        rid, rtype = p["requestId"], p.get("resourceType", "Other")
        req = p.get("request", {})
        url = req.get("url", "")
        if rtype == "Document" and self.main_frame is None:
            self.main_frame, self.page_url = p.get("frameId"), url
        kind = AD_TYPE_MAP.get(rtype, "other")
        if rtype == "Document":
            kind = "document" if p.get("frameId") == self.main_frame else "subdocument"
            self.install_scriptlets((urllib.parse.urlparse(url).hostname or "").lower())
        decision = None
        try:
            decision = ADBLOCK.decide(url, kind, self.page_host(), req.get("method", "GET"))
        except Exception as e:
            log("блокировщик: %s" % e)
        if decision is None:
            self.send("Fetch.continueRequest", {"requestId": rid})
            return
        ADBLOCK.blocked += 1
        if decision[0] == "redirect" and ad_stub(decision[1]):
            import base64
            mime, body = ad_stub(decision[1])
            self.send("Fetch.fulfillRequest", {"requestId": rid, "responseCode": 200,
                                               "responseHeaders": [{"name": "Content-Type", "value": mime},
                                                                   {"name": "Access-Control-Allow-Origin", "value": "*"}],
                                               "body": base64.b64encode(body).decode()})
        elif decision[0] == "url":
            ADBLOCK.blocked -= 1
            self.send("Fetch.continueRequest", {"requestId": rid, "url": decision[1]})
        else:
            self.send("Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"})

    def send(self, method, params=None):
        with self.lock:
            self.n += 1
            self.ws.send(json.dumps({"id": self.n, "method": method, "params": params or {}}))

    def handle(self, payload, ctx):
        req = json.loads(payload)
        data = media_endpoint(req["path"], req.get("body") or {})
        js = "window.__babeloReply(%d, %s)" % (req["id"], json.dumps(json.dumps(data if data is not None else {})))
        self.send("Runtime.evaluate", {"expression": js, "contextId": ctx} if ctx else {"expression": js})

    def run(self):
        import websocket
        try:
            self.ws = websocket.create_connection(self.target["webSocketDebuggerUrl"], suppress_origin=True, timeout=30,
                                                  enable_multithread=True)
            script = self.br.script()
            if CFG.get("br_adblock", True):
                self.send("Network.enable")
                self.send("Network.setBlockedURLs", {"urls": ad_block_patterns()})     # запросы к рекламным доменам
            self.send("Runtime.enable")
            self.send("Page.enable")
            if CFG.get("br_adblock", True) and ADBLOCK.ready:
                self.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"},
                                                        {"urlPattern": "*timedtext*", "requestStage": "Response"}]})
            self.send("Runtime.addBinding", {"name": "babeloPost"})
            self.send("Page.addScriptToEvaluateOnNewDocument", {"source": script})
            self.send("Runtime.evaluate", {"expression": script})           # страница уже загружена — вставляем сразу
            import urllib.parse
            self.install_scriptlets((urllib.parse.urlparse(self.target.get("url", "")).hostname or "").lower(), now=True)
            while not self.br.stop_evt.is_set():
                try:
                    raw = self.ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not raw:
                    break
                msg = json.loads(raw)
                if "id" in msg and msg["id"] in self.waiters:
                    w = self.waiters[msg["id"]]
                    w[1] = msg.get("result") if "error" not in msg else {"__error": msg["error"]}
                    w[0].set()
                    continue
                method = msg.get("method")
                if method == "Fetch.requestPaused":
                    try:
                        self.on_paused(msg["params"])
                    except Exception as e:
                        log("перехват запроса: %s" % e)
                    continue
                if method == "Page.navigatedWithinDocument":                    # YouTube: следующее видео без перезагрузки
                    if msg["params"].get("frameId") == self.main_frame or self.main_frame is None:
                        self.page_url = msg["params"].get("url", self.page_url)
                    continue
                if method == "Page.frameNavigated" and not msg["params"]["frame"].get("parentId"):
                    self.main_frame, self.page_url = msg["params"]["frame"]["id"], msg["params"]["frame"].get("url", "")
                    continue
                if method == "Runtime.bindingCalled" and msg["params"].get("name") == "babeloPost":
                    try:
                        self.handle(msg["params"]["payload"], msg["params"].get("executionContextId"))
                    except Exception as e:
                        log("браузер: запрос страницы: %s" % e)
        except Exception as e:
            log("браузер: страница отключилась (%s)" % str(e)[:100])
        finally:
            try:
                self.ws.close()
            except Exception:
                pass
            self.br.pages.pop(self.target.get("id"), None)

class BuiltinBrowser:
    """Собственное окно браузера Babelo: Microsoft Edge в режиме приложения со своим профилем, под управлением программы.
    Видео играет штатным плеером сайта (ничего не скачивается), а программа готовит перевод вперёд и управляет паузой/перемоткой."""
    def __init__(self, app):
        self.app = app
        self.proc = None
        self.port = 0
        self.pages = {}
        self.alive = False
        self.exe = None
        self.profile = None
        self.closed = set()
        self.last_rect = 0.0
        self.stop_evt = threading.Event()
        self._script = None

    def script(self):
        if self._script is None:
            self._script = browser_inject_script()
        return self._script

    def open(self, text, search=None):
        url = normalize_url(text, search or CFG.get("br_search", "google")) or CFG["br_home"]
        if self.alive:
            if CFG.get("br_mode") == "app" and self._page() is not None:
                self.go(url)
            else:                                       # новая вкладка в уже открытом браузере
                subprocess.Popen([self.exe, "--user-data-dir=" + self.profile, url])
            return
        exe = find_browser_exe(CFG.get("br_which", "auto"))
        if not exe:
            raise RuntimeError("не найден Google Chrome или Microsoft Edge (нужен один из них)")
        install_extension_files()
        self._script = None
        import socket
        sk = socket.socket()
        sk.bind(("127.0.0.1", 0))
        self.port = sk.getsockname()[1]
        sk.close()
        self.exe = exe
        self.profile = os.path.join(DATA, "browser-profile") if CFG.get("br_remember", True) else \
            os.path.join(tempfile.gettempdir(), "babelo-browser-%d" % os.getpid())
        try:
            prepare_browser_profile(self.profile)
        except Exception as e:
            log("профиль браузера: %s" % e)
        try:                                                       # окно ниже панели Babelo и по размеру экрана
            scale = max(1.0, self.app.root.winfo_fpixels("1i") / 96.0)
            sw, sh = self.app.root.winfo_screenwidth() / scale, self.app.root.winfo_screenheight() / scale
        except Exception:
            sw, sh = 1366, 768
        top = int(48 / scale) + 4 if CFG.get("br_bar", True) else 0
        geometry = ["--window-position=0,%d" % top, "--window-size=%d,%d" % (min(sw, 1700), max(500, sh - top - 50))]
        saved = (CFG.get("geom") or {}).get("browser")
        if saved and geom_valid(saved):                              # как было закрыто в прошлый раз
            geometry = ["--window-position=%d,%d" % (saved["x"] / scale, saved["y"] / scale),
                        "--window-size=%d,%d" % (saved["w"] / scale, saved["h"] / scale)]
            if saved.get("zoomed"):
                geometry.append("--start-maximized")
        args = [exe, "--user-data-dir=" + self.profile, "--remote-debugging-port=%d" % self.port, "--remote-allow-origins=*",
                "--autoplay-policy=no-user-gesture-required", "--no-first-run", "--no-default-browser-check",
                "--disable-background-mode", "--disable-session-crashed-bubble",
                "--disable-features=IsolateOrigins,site-per-process", "--disable-site-isolation-trials"]
        args += geometry
        args += ["--app=" + url] if CFG.get("br_mode") == "app" else [url]
        self.stop_evt.clear()
        self.pages = {}
        self.proc = subprocess.Popen(args)
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        import requests
        misses = 0
        while not self.stop_evt.is_set():
            try:
                for t in requests.get("http://127.0.0.1:%d/json" % self.port, timeout=2).json():
                    url = t.get("url", "")
                    if CFG.get("br_adblock", True) and t.get("type") == "page" and is_ad_url(url):
                        if t.get("id") not in self.closed:                              # всплывающее окно с рекламой
                            self.closed.add(t.get("id"))
                            try:
                                requests.get("http://127.0.0.1:%d/json/close/%s" % (self.port, t["id"]), timeout=2)
                                log("закрыто рекламное окно: %s" % url[:80])
                            except Exception:
                                pass
                        continue
                    if (t.get("type") == "page" and t.get("id") not in self.pages and t.get("webSocketDebuggerUrl")
                            and not url.startswith(("devtools://", "chrome-extension://", "edge://", "chrome://", "chrome-untrusted://", "about:"))):
                        c = PageConn(self, t)
                        self.pages[t["id"]] = c
                        c.start()
                self.alive = True
                misses = 0
            except Exception:
                misses += 1
                if misses >= 6 and (self.proc is None or self.proc.poll() is not None):
                    break
            if time.time() - self.last_rect > 2.0:
                self.remember_window()
            time.sleep(0.8)
        self.alive = False
        log("встроенный браузер закрыт")

    def _page(self):
        pages = [p for p in self.pages.values() if p.ws is not None]
        return pages[-1] if pages else None

    def active(self):
        """(страница, адрес, заголовок) видимой вкладки; если окон несколько — последней видимой."""
        found = []
        for p in list(self.pages.values()):
            if p.ws is None:
                continue
            r = p.call("Runtime.evaluate", {"expression": "JSON.stringify([document.visibilityState,location.href,document.title])",
                                            "returnByValue": True}, 1.5)
            try:
                vis, url, title = json.loads(r["result"]["value"])
            except Exception:
                continue
            found.append((vis == "visible", p, url, title))
        if not found:
            return None
        vis = [x for x in found if x[0]]
        _, p, url, title = (vis or found)[-1]
        return p, url, title

    def captured(self, vkey, lang=None):
        """Субтитры, которые плеер страницы загрузил для этого видео (из сети, с настоящими ключами YouTube)."""
        for p in list(self.pages.values()):
            c = getattr(p, "caps", None)
            if c and c["cues"] and (not vkey or c["vkey"] == vkey) and (not lang or c["lang"] == lang):
                return c
        return None

    def go(self, url):
        a = self.active()
        if a is None:
            raise RuntimeError("окно браузера ещё не готово, повторите через секунду")
        a[0].send("Page.navigate", {"url": url})

    def js(self, code):
        a = self.active()
        if a is not None:
            a[0].send("Runtime.evaluate", {"expression": code})

    navigate = go
    eval = js

    def new_tab(self, url):
        if CFG.get("br_mode") == "app":
            self.js("window.open(%s)" % json.dumps(url))
        elif self.exe:
            subprocess.Popen([self.exe, "--user-data-dir=" + self.profile, url])

    def remember_window(self):
        """Положение и размер окна браузера (измеряется средствами Windows) — чтобы в следующий раз оно открылось так же."""
        self.last_rect = time.time()
        try:
            if self.proc is None or self.proc.poll() is not None:
                return
            r = browser_window_rect(self.proc.pid)
            if r is None:
                return
            x, y, w, h, zoomed = r
            geom = CFG.setdefault("geom", {})
            g = dict(geom.get("browser") or {})
            g["zoomed"] = zoomed
            if not zoomed:
                g.update({"x": x, "y": y, "w": w, "h": h})
            if geom_valid(g):
                geom["browser"] = g
                save_settings()
        except Exception as e:
            log("окно браузера: %s" % e)

    def close(self):
        self.remember_window()
        self.stop_evt.set()
        self.alive = False
        try:
            if self.proc is not None and self.proc.poll() is None:
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], creationflags=0x08000000,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass

# ---------------------------------------------------------------- положение и размер окон запоминаются
def _vscreen():
    """Весь рабочий стол (все мониторы): левый верхний угол и размер."""
    try:
        u = ctypes.windll.user32
        return u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79)
    except Exception:
        return 0, 0, 1920, 1080

def geom_valid(g, vs=None):
    """Окно должно хотя бы частично попадать на экран (монитор могли отключить)."""
    try:
        vx, vy, vw, vh = vs or _vscreen()
        w, h, x, y = int(g["w"]), int(g["h"]), int(g["x"]), int(g["y"])
        return w >= 200 and h >= 100 and x + w > vx + 80 and x < vx + vw - 80 and vy - 20 <= y < vy + vh - 60
    except Exception:
        return False

def remember_geom(key, win):
    try:
        st = win.state()
        if st in ("withdrawn", "iconic"):
            return
        geom = CFG.setdefault("geom", {})
        old = dict(geom.get(key) or {})
        if st == "zoomed":                                           # развёрнутое окно: запоминаем флаг, обычные размеры оставляем
            old["zoomed"] = True
            if not geom_valid(old):
                return
            geom[key] = old
        else:
            m = re.match(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$", win.geometry())
            if not m:
                return
            g = {"w": int(m.group(1)), "h": int(m.group(2)), "x": int(m.group(3)), "y": int(m.group(4)), "zoomed": False}
            if not geom_valid(g):
                return
            geom[key] = g
        save_settings()
    except Exception as e:
        log("положение окна %s: %s" % (key, e))

def restore_geom(key, win, default=None):
    """Окно появляется там и такого размера, как было закрыто. True — восстановлено."""
    g = (CFG.get("geom") or {}).get(key)
    if g and geom_valid(g):
        win.geometry("%dx%d+%d+%d" % (g["w"], g["h"], g["x"], g["y"]))
        if g.get("zoomed"):
            win.after(60, lambda: win.state("zoomed"))
        return True
    if default:
        win.geometry(default)
    return False

def track_geom(key, win):
    """Запоминает положение окна через 0,8 с после того, как его перестали двигать или растягивать."""
    st = {"job": None}

    def on_cfg(e):
        if e.widget is not win:
            return
        if st["job"]:
            try:
                win.after_cancel(st["job"])
            except Exception:
                pass
        st["job"] = win.after(800, lambda: remember_geom(key, win))
    win.bind("<Configure>", on_cfg, add="+")

def browser_window_rect(pid):
    """(x, y, ширина, высота, развёрнуто) главного окна Chrome/Edge этого процесса — средствами Windows."""
    user32 = ctypes.windll.user32
    found = []
    Enum = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lparam):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            if buf.value.startswith("Chrome_WidgetWin"):
                r = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                found.append((r.left, r.top, r.right - r.left, r.bottom - r.top, bool(user32.IsZoomed(hwnd)), bool(user32.IsIconic(hwnd))))
        return True
    user32.EnumWindows(Enum(cb), 0)
    big = [f for f in found if f[2] > 300 and f[3] > 200 and not f[5]]
    return max(big, key=lambda f: f[2] * f[3])[:5] if big else None

# ---------------------------------------------------------------- F10 в обычном браузере: пауза, ссылка, перевод во встроенном окне
BROWSER_EXES = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "vivaldi.exe", "yandex.exe", "browser.exe"}

def foreground_external_browser(own_profile=None, own_pid=None):
    """Окно переднего плана — обычный браузер пользователя (не встроенный Babelo)? Возвращает имя процесса или None."""
    try:
        import psutil
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value or pid.value == os.getpid() or (own_pid and pid.value == own_pid):
            return None
        pr = psutil.Process(pid.value)
        name = pr.name().lower()
        if name not in BROWSER_EXES:
            return None
        try:
            cmd = " ".join(pr.cmdline()).lower()
        except Exception:
            cmd = ""
        if own_profile and own_profile.lower() in cmd:                    # это встроенный браузер Babelo
            return None
        return name
    except Exception as e:
        log("окно переднего плана: %s" % e)
        return None

def clip_get():
    import win32clipboard
    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            try:
                return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            except TypeError:
                return ""
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            time.sleep(0.05)
    return ""

def clip_set(text):
    import win32clipboard
    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
                return True
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            time.sleep(0.05)
    return False

def tap_key(vk, ctrl=False):
    u = ctypes.windll.user32
    if ctrl:
        u.keybd_event(0x11, 0, 0, 0)
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 2, 0)
    if ctrl:
        u.keybd_event(0x11, 0, 2, 0)

def copy_browser_url():
    """Ctrl+L, Ctrl+C в окне браузера: ссылка текущей страницы оказывается в буфере обмена (и остаётся там)."""
    marker = "babelo-wait-%d" % time.time_ns()
    clip_set(marker)
    time.sleep(0.3)                                                  # клавиша F10 уже отпущена
    tap_key(0x4C, ctrl=True)                                         # Ctrl+L — адресная строка
    time.sleep(0.25)
    tap_key(0x43, ctrl=True)                                         # Ctrl+C
    url = ""
    for _ in range(15):
        time.sleep(0.1)
        t = (clip_get() or "").strip()
        if t and t != marker:
            url = t
            break
    tap_key(0x1B)                                                    # Esc, Esc — закрыть адресную строку
    time.sleep(0.05)
    tap_key(0x1B)
    return url

def focus_window_of(pid):
    """Выводит окно процесса (встроенный браузер) на передний план — насколько позволяет Windows."""
    try:
        user32 = ctypes.windll.user32
        found = []
        Enum = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, lp):
            p = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, buf, 64)
                if buf.value.startswith("Chrome_WidgetWin"):
                    found.append(hwnd)
            return True
        user32.EnumWindows(Enum(cb), 0)
        if found:
            user32.keybd_event(0x12, 0, 0, 0)                            # Alt: обход запрета на смену окна
            user32.keybd_event(0x12, 0, 2, 0)
            user32.ShowWindow(found[0], 9)
            user32.SetForegroundWindow(found[0])
    except Exception as e:
        log("фокус окна: %s" % e)

def fmt_eta(sec):
    if sec < 45:
        return "меньше минуты"
    m = max(1, int(round(sec / 60.0)))
    return "около %d мин" % m

# ---------------------------------------------------------------- значок, автозапуск, ярлыки, трей
ICON_PNG_B64 = (
    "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"
    "fgOe5xGGCQh5lfAFmRZkWX6yaecNrBU0mgnSH+blr3gJtargqSPHXXm4WEBJReAH+EphrabTqTNz+lFKT32ByflH6R9uw9gm/EKN"
    "b9w/R1tbZxzG1TCEcamszIUvLSjrjhQlBZ6QeHnjKUuAGDZskqzOZvLGaybSlYvqxqcvLJ0X8ltPu8zgSjxwtQLI99sTPPbbv72h"
    "/yXv+cLPf+gXC1+7kMp2W4n2iqDbgKiTu/3Qrlu9STJI0nV3/zzBZwnSpEjtHoVOMVlKEqVkvYQszpC+YuN4lUN7R7nr9o3ce8cm"
    "btw3wq5RKKXTjPRFvOFFG5no84h7KSZ1SpfE7ooT41JNe8VSu92ESrWf173mHiplj4e/9xRJmlEICmitMcZcqZUJhdYa5SmEkHz9"
    "ge/y1FOnuPH6g0xODtHtpa5XYMXzrD8zFq0h1ZBm7uRMkoRuDw5ecyN33Hkd5y+eZ3Z2Homl11ml21qi01xAd+bZUmwRiB6rF05T"
    "PvNNis2vYNqzfOKR3bSjJK+Y5emxtuueYE3wrstoUQiUcEoghUBagUnAN4INWyWzZ4y4+bp99vFHzt29YI7/0/v/y2s63/nOd9Zq"
    "YlcpwH2fkA/9wCGT9r/wf7z9r/7i1uVKRZ+aN6q3KmnVIey4dC8O3Y1fc/drbn5N8DJLkCZBave9ThJ0mKJDjdaWaslj+2SZ264d"
    "5DUv3chbXjrJtVuKjJcjaC8yc+4kl08+zdnjT3DxzHM8+uAjfO5z3+TAvl1s3TpKo5k+P+9e6+hZMNqijWsdx3FGL9K88IW3cP11"
    "e3nyyDFm55YplYp5sC6wQqxXFY2xgKRcKnD69Fk+/4WvMTo+wQ037HXl4ERjEeupYaYtWhuMEQghkcpHegEWj4WFLjrxqUnLzNln"
    "WJg7R9RZJovakEV4wtBKDG3tkaoSy60C+ux5Hn6ywFdW70Tq3nqaLPKCmCSPAbgSVAos0joFUAKklShcVZMEKkVBbcCK+kWpt2/e"
    "Xvna945v+NZDf/tp7H1yzQuIq/N9a+ztB97zsUfe+Nvv0vefiJXt+TQWLWELJ/yeC/JcgJfl0XuKSFN0qrFx6rxBZkFJSiXBZL9g"
    "12TAgS1lDm0rsnNjwMiAT62sePKZWT769/eTRTFZ3KLXWSWNOyRpRBiFpGlCliaEYUSlWuVXfv5H+NF3vp4wTInjDCHl89rGxuZl"
    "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")

def icon_image(size=64):
    """Значок Babelo (картинка зашита в программу: трей, окно, ярлыки). Запасной вариант — нарисованный значок."""
    from PIL import Image
    try:
        import io, base64
        im = Image.open(io.BytesIO(base64.b64decode("".join(ICON_PNG_B64)))).convert("RGBA")
        return im.resize((size, size), Image.LANCZOS)
    except Exception as e:
        log("значок из картинки: %s" % e)
        return icon_image_drawn(size)

def icon_image_drawn(size=64):
    """Запасной значок: синий скруглённый квадрат с буквой B."""

    from PIL import Image, ImageDraw, ImageFont
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([S * 0.04, S * 0.04, S * 0.96, S * 0.96], radius=S * 0.22, fill=(28, 112, 240, 255))
    d.ellipse([S * 0.58, S * 0.10, S * 0.92, S * 0.44], fill=(255, 196, 40, 255))
    font = None
    for name in ("arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(name, int(S * 0.62))
            break
        except Exception:
            pass
    if font is None:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), "B", font=font)
    d.text(((S - (box[2] - box[0])) / 2 - box[0] - S * 0.04, (S - (box[3] - box[1])) / 2 - box[1] + S * 0.04), "B", font=font,
           fill=(255, 255, 255, 255))
    return im.resize((size, size), Image.LANCZOS)

def autostart_command():
    if getattr(sys, "frozen", False):
        return '"%s" --autostart' % sys.executable
    return '"%s" "%s" --autostart' % (sys.executable.replace("python.exe", "pythonw.exe"), os.path.abspath(__file__))

def set_autostart(on):
    """Запуск вместе с Windows (раздел «Автозагрузка» текущего пользователя, права администратора не нужны)."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "Babelo", 0, winreg.REG_SZ, autostart_command())
        else:
            try:
                winreg.DeleteValue(k, "Babelo")
            except FileNotFoundError:
                pass

def create_shortcuts():
    """Ярлыки Babelo: рабочий стол, меню «Пуск» и (если есть) папка «Быстрый запуск»."""
    if getattr(sys, "frozen", False):
        exe, wd = sys.executable, os.path.dirname(sys.executable)
    else:
        return False
    q = lambda x: x.replace("'", "''")
    ps = ("$sh = New-Object -ComObject WScript.Shell; $exe = '%s'; $wd = '%s'; "
          "$dirs = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\\Windows\\Start Menu\\Programs'), "
          "(Join-Path $env:APPDATA 'Microsoft\\Internet Explorer\\Quick Launch')); "
          "foreach ($d in $dirs) { if (Test-Path $d) { $l = $sh.CreateShortcut((Join-Path $d 'Babelo.lnk')); $l.TargetPath = $exe; "
          "$l.WorkingDirectory = $wd; $l.IconLocation = $exe + ',0'; $l.Description = 'Babelo'; $l.Save() } }" % (q(exe), q(wd)))
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], creationflags=0x08000000, timeout=40)
    return True

def start_tray(app):
    """Значок у часов (область уведомлений): левая кнопка — окно, правая — меню."""
    try:
        import pystray
        menu = pystray.Menu(
            pystray.MenuItem("Открыть Babelo", lambda: app.ui(app.show_main), default=True),
            pystray.MenuItem("Меню настроек (F10)", lambda: app.ui(app.menu.toggle)),
            pystray.MenuItem("Включить / выключить перевод", lambda: app.ui(app.toggle_translation)),
            pystray.MenuItem("Открыть встроенный браузер", lambda: app.ui(app.browser_open, "")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Запускать вместе с Windows", lambda: app.ui(app.toggle_autostart),
                             checked=lambda item: bool(CFG.get("autostart"))),
            pystray.MenuItem("Создать ярлыки (рабочий стол, «Пуск»)", lambda: app.ui(app.make_shortcuts)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Перезапустить программу", lambda: app.ui(app.restart_program)),
            pystray.MenuItem("Закрыть программу", lambda: app.ui(app.full_close)))
        icon = pystray.Icon("Babelo", icon_image(64), "Babelo — перевод видео и аудио", menu)
        icon.run_detached()
        return icon
    except Exception as e:
        log("значок в трее недоступен: %s" % e)
        return None

# ---------------------------------------------------------------- закладки и панель встроенного браузера
class Bookmarks:
    """Закладки встроенного браузера Babelo (файл bookmarks.json рядом с настройками)."""
    def __init__(self):
        self.path = os.path.join(DATA, "bookmarks.json")
        self.items = []
        try:
            with open(self.path, encoding="utf-8") as f:
                self.items = [x for x in json.load(f) if isinstance(x, dict) and x.get("url")]
        except Exception:
            pass

    def save(self):
        try:
            os.makedirs(DATA, exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.items, f, ensure_ascii=False, indent=1)
            os.replace(self.path + ".tmp", self.path)
        except Exception as e:
            log("закладки не сохранены: %s" % e)

    def has(self, url):
        return any(x["url"] == url for x in self.items)

    def toggle(self, url, title):
        if self.has(url):
            self.items = [x for x in self.items if x["url"] != url]
        else:
            self.items.append({"title": (title or url)[:80], "url": url})
        self.save()
        return self.has(url)

BOOKMARKS = Bookmarks()

class BrowserBar:
    """Панель Babelo над окном браузера: назад, вперёд, обновить, домой, адресная строка, закладки, новая вкладка."""
    def __init__(self, app):
        self.app = app
        self.win = None
        self.dismissed = False
        self.url = ""
        self.stop_evt = threading.Event()

    def show(self):
        if self.win is not None:
            if self.win.state() == "withdrawn" and not self.dismissed:
                self.win.deiconify()
            return
        root, br = self.app.root, self.app.browser
        w = tk.Toplevel(root)
        self.win = w
        w.title("Babelo — браузер")
        w.attributes("-topmost", True)
        restore_geom("bar", w, "%dx44+0+0" % min(1700, root.winfo_screenwidth()))
        track_geom("bar", w)
        f = ttk.Frame(w)
        f.pack(fill="both", expand=True, padx=6, pady=5)

        def btn(text, cmd, width=3):
            b = ttk.Button(f, text=text, width=width, command=cmd)
            b.pack(side="left", padx=1)
            return b
        guard = lambda fn: (lambda: self._safe(fn))
        btn("◀", guard(lambda: br.js("history.back()")))
        btn("▶", guard(lambda: br.js("history.forward()")))
        btn("⟳", guard(lambda: br.js("location.reload()")))
        btn("⌂", guard(lambda: br.go(normalize_url(CFG.get("br_home", "https://www.google.com")))))
        self.entry = ttk.Entry(f)
        self.entry.pack(side="left", fill="x", expand=True, padx=4)
        enable_clipboard(self.entry, root)
        go_addr = lambda: self._safe(lambda: br.go(normalize_url(self.entry.get(), CFG.get("br_search", "google"))))
        self.entry.bind("<Return>", lambda e: go_addr())
        btn("Enter ↵", go_addr, 8)                                   # кнопка справа от адресной строки
        self.star = btn("☆", self.toggle_star)
        menu = tk.Menu(w, tearoff=0, postcommand=lambda: self._fill_menu(menu))
        mb = ttk.Menubutton(f, text="Закладки ▾", menu=menu)
        mb.pack(side="left", padx=1)
        btn("＋", guard(lambda: br.new_tab(CFG.get("br_home", "https://www.google.com"))))
        w.protocol("WM_DELETE_WINDOW", self.dismiss)
        threading.Thread(target=self._poll, daemon=True).start()

    def _safe(self, fn):
        try:
            fn()
        except Exception as e:
            self.app.set_status("Браузер: %s" % e)

    def dismiss(self):
        self.dismissed = True
        if self.win is not None:
            self.win.withdraw()

    def hide(self):
        if self.win is not None:
            self.win.withdraw()

    def toggle_star(self):
        if self.url:
            BOOKMARKS.toggle(self.url, self.win.title().replace("Babelo — ", ""))
            self._mark()

    def _mark(self):
        try:
            self.star.config(text="★" if BOOKMARKS.has(self.url) else "☆")
        except Exception:
            pass

    def _fill_menu(self, menu):
        menu.delete(0, "end")
        here = self.url
        menu.add_command(label=("Убрать эту страницу из закладок" if BOOKMARKS.has(here) else "Добавить эту страницу в закладки"),
                         command=self.toggle_star)
        menu.add_separator()
        if not BOOKMARKS.items:
            menu.add_command(label="(закладок пока нет)", state="disabled")
        for it in list(BOOKMARKS.items)[:40]:
            menu.add_command(label=it["title"][:60], command=lambda u=it["url"]: self._safe(lambda: self.app.browser.go(u)))

    def update(self, url, title):
        self.url = url
        try:
            self.win.title("Babelo — %s" % (title or url)[:60])
            if self.win.focus_get() is not self.entry and self.entry.get() != url:
                self.entry.delete(0, "end")
                self.entry.insert(0, url)
            self._mark()
        except Exception:
            pass

    def _poll(self):
        while not self.stop_evt.is_set():
            time.sleep(0.8)
            try:
                if not self.app.browser.alive:
                    continue
                a = self.app.browser.active()
                if a is not None:
                    self.app.ui(self.update, a[1], a[2])
            except Exception as e:
                log("панель браузера: %s" % e)

# ---------------------------------------------------------------- программа
class App:
    def __init__(self):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        global APP_REF
        APP_REF = self
        self.autostart_launch = "--autostart" in sys.argv                    # запуск вместе с Windows: сразу в трей
        self.root = tk.Tk()
        for cls in ("TCombobox", "TSpinbox", "TScale", "Scale", "Spinbox"):   # колесо мыши при прокрутке меню меняло выпадающие списки
            try:
                self.root.unbind_class(cls, "<MouseWheel>")
            except Exception:
                pass
        self.root.title("Babelo for Windows — сборка %d" % APP_BUILD)
        if self.autostart_launch:
            self.root.withdraw()
        sh = self.root.winfo_screenheight()
        restore_geom("main", self.root, "780x%d" % min(980, sh - 90))        # там же и того же размера, как было закрыто
        track_geom("main", self.root)
        self.events = queue.Queue()
        self.engine = None
        self.last_f10 = 0.0
        self.release_job = None
        self.muter = Muter()
        self.muter.recover()
        self.master = MasterMute()
        self.master.recover()
        self.media = MediaCtl()
        self.subs = Subtitles(self.root)
        self.banner = Banner(self.root)
        self.menu = Menu(self)
        self.hk_tid = None
        self.filesess = None
        self.starting = False
        self.views = []
        self.voice_thread = None
        self.voice_cancel = threading.Event()
        self._switch_seen = None
        self._auto_key = None
        self._speed_win = None
        self._ext_busy = False
        self._ext_wait = None
        self._force_pin = None
        self._model_win = None
        self._model_hint = 0.0
        self.browser = BuiltinBrowser(self)
        try:
            st = ttk.Style(self.root)
            st.configure("D.TLabel", background=BG, foreground="white")
            st.configure("D.TFrame", background=BG)
            st.configure("D.TCheckbutton", background=BG, foreground="white")
        except Exception:
            pass
        try:
            install_extension_files()
        except Exception as e:
            log("расширение: %s" % e)
        self.server = LocalServer()
        self.server.start()
        self.hidden_note = False
        self.log_shown = 0
        self.dl_cancel = threading.Event()
        self.dl_thread = None
        self.pending_update = None
        self.refresh_controls = lambda: None
        self._build_main()
        self.refresh_models_state()
        self.root.after(1000, self._tick)
        self.root.after(4000, lambda: self.check_updates(True))      # тихая проверка обновлений при запуске
        self.root.after(9000, self._maybe_prompt_ext)
        self.root.after(1500, self._bridge_watch)
        self.bar = BrowserBar(self)
        self.root.after(700, self._bar_watch)
        try:                                                                  # значок окна и автозапуск
            import io, base64
            png = io.BytesIO()
            icon_image(64).save(png, "PNG")
            self.root.iconphoto(True, tk.PhotoImage(data=base64.b64encode(png.getvalue())))
        except Exception as e:
            log("значок окна: %s" % e)
        self.tray = start_tray(self)
        try:
            set_autostart(bool(CFG.get("autostart", True)))
        except Exception as e:
            log("автозапуск: %s" % e)
        if not CFG.get("shortcuts_done") and getattr(sys, "frozen", False):
            self.root.after(5000, self.make_shortcuts)
        if self.autostart_launch:
            self.hidden_note = True
        if CFG.get("br_adblock", True):
            threading.Thread(target=ADBLOCK.load, daemon=True).start()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_main)
        threading.Thread(target=self._hotkey, daemon=True).start()
        self.root.after(50, self._poll)

    # --- безопасный вызов из любых потоков
    def ui(self, fn, *args):
        self.events.put((fn,) + args)

    def _poll(self):
        try:
            while True:
                item = self.events.get_nowait()
                try:
                    item[0](*item[1:])
                except Exception:
                    log(traceback.format_exc())
        except queue.Empty:
            pass
        with _log_lock:
            new = LOG_TOTAL[0] - self.log_shown
            fresh = LOG_LINES[-new:] if new > 0 else []
            self.log_shown = LOG_TOTAL[0]
        if fresh:
            self.logbox.config(state="normal")
            for line in fresh:
                self.logbox.insert("end", line + "\n")
            self.logbox.see("end")
            self.logbox.config(state="disabled")
        self.root.after(50, self._poll)

    # --- F10
    def _hotkey(self):
        u = ctypes.windll.user32
        msg = wintypes.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)          # создаёт очередь сообщений потока
        self.hk_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        if not u.RegisterHotKey(None, 1, 0x4000, 0x79):          # MOD_NOREPEAT, VK_F10
            self.ui(self.set_status, "Клавиша F10 занята другой программой. Закройте её и запустите Babelo заново.")
            return
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:                             # WM_HOTKEY
                self.ui(self.on_f10 if msg.wParam == 1 else self.on_esc)
            elif msg.message == 0x8001:                           # включить Esc (пока идёт перевод)
                u.RegisterHotKey(None, 2, 0x4000, 0x1B)
            elif msg.message == 0x8002:                           # вернуть Esc другим программам
                u.UnregisterHotKey(None, 2)

    def esc_hotkey(self, on):
        if self.hk_tid:
            ctypes.windll.user32.PostThreadMessageW(self.hk_tid, 0x8001 if on else 0x8002, 0, 0)

    def on_esc(self):
        if self.engine is not None or self.filesess is not None:
            self.stop()

    def banner_idle(self):
        self.banner.status(None)                                  # подсказка остаётся, строка состояния очищается

    def on_f10(self):
        now = time.time()
        quick = now - self.last_f10 < 0.45
        self.last_f10 = now
        if quick:                                                 # двойное F10: полный перезапуск программы
            self.restart_program()
        elif foreground_external_browser(self.browser.profile, self.browser.proc.pid if self.browser.proc else None):
            threading.Thread(target=self.external_flow, daemon=True).start()          # F10 в обычном браузере: перевести это видео
        elif self.engine is None and self.filesess is None and not self.starting:
            self.start()
        else:
            self.menu.toggle()

    def pause_external(self):
        """Видео в обычном браузере на паузу: через расширение (точно) и через Windows (без расширения)."""
        for tid in BRIDGE.external_tabs():
            BRIDGE.send("pause", None, {"tab": tid})
        try:
            self.media.pause_system()
        except Exception as e:
            log("пауза: %s" % e)

    def external_flow(self):
        """1) пауза, 2) ссылка на видео, 3) открыть во встроенном окне и включить перевод в выбранном режиме."""
        if self._ext_busy:
            return
        self._ext_busy = True
        try:
            self.ui(self.set_status, "Беру видео из браузера: ставлю на паузу и копирую ссылку…")
            self.pause_external()
            url = ""
            for tid in BRIDGE.external_tabs():                          # расширение знает адрес страницы точно
                url = BRIDGE.tab_state(tid).get("url") or ""
                if url:
                    break
            if not url:
                url = copy_browser_url()
            self.pause_external()                                       # пауза должна удержаться
            if url and not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) and " " not in url and "." in url:
                url = "https://" + url
            if not re.match(r"^https?://", url or ""):
                self.ui(self.set_status, "Не удалось получить ссылку на видео. Откройте страницу с видео в браузере и нажмите F10 снова.")
                return
            self.ui(self.open_external_video, url)
        except Exception as e:
            log(traceback.format_exc())
            self.ui(self.set_status, "Перевод видео из браузера: %s" % e)
        finally:
            self._ext_busy = False

    def open_external_video(self, url):
        log("F10 в браузере: открываю во встроенном окне %s" % url)
        self.stop()                                                     # прежний перевод и прежнее видео — прекратить
        for tid in BRIDGE.builtin_tabs():
            BRIDGE.send("pause", None, {"tab": tid})
        self.set_status("Открываю видео во встроенном окне Babelo…")
        self._ext_wait = {"until": time.time() + 90, "key": video_key(url), "t0": time.time(),
                          "old": {t: BRIDGE.tab_state(t).get("vkey") for t in BRIDGE.builtin_tabs()}}
        try:
            if self.browser.alive and self.browser._page() is not None:
                self.browser.go(url)                                    # та же вкладка: старые видео не копятся
            else:
                self.browser.open(url)
            if self.browser.proc is not None:
                self.root.after(1500, lambda: focus_window_of(self.browser.proc.pid))
        except Exception as e:
            self._ext_wait = None
            self.set_status("Встроенный браузер: %s" % e)
            log(traceback.format_exc())

    def _ext_wait_tick(self):
        """Ждём, пока видео загрузится во встроенном окне, и сразу включаем перевод (видео на паузе)."""
        w = self._ext_wait
        if not w:
            return
        if time.time() > w["until"]:
            self._ext_wait = None
            self.set_status("Видео не загрузилось во встроенном окне. Нажмите F10 в браузере ещё раз.")
            return
        for tid in BRIDGE.builtin_tabs():
            vk = BRIDGE.tab_state(tid).get("vkey")
            if vk == w["key"] or (vk and vk != w["old"].get(tid) and time.time() - w["t0"] > 4):
                BRIDGE.send("pause", None, {"tab": tid})               # видео ждёт, пока подготовится перевод
                self._ext_wait = None
                self._force_pin = tid
                self.stop()
                self.start()                                            # в режиме, выбранном в меню
                return

    def remember_all_geometry(self):
        """Перед закрытием, перезапуском и обновлением: положение всех окон программы."""
        try:
            remember_geom("main", self.root)
            if self.filesess is not None and hasattr(self.filesess, "win"):
                remember_geom("player", self.filesess.win)
            if getattr(self, "bar", None) is not None and self.bar.win is not None:
                remember_geom("bar", self.bar.win)
            self.browser.remember_window()
        except Exception as e:
            log("положение окон: %s" % e)

    def show_speed_help(self, auto=False):
        """Окно «Не успевает озвучивать»: ускорить озвучку ползунком или приостанавливать видео."""
        if self._speed_win is not None:
            try:
                self._speed_win.lift()
                self._speed_win.focus_force()
                return
            except Exception:
                self._speed_win = None
        w = tk.Toplevel(self.root)
        self._speed_win = w
        w.title("Не успевает озвучивать")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        head = "Голос не успевает договаривать фразы." if auto else "Если голос не успевает договаривать фразы:"
        ttk.Label(w, text=head + "\nФразы не обрываются: следующая ждёт, пока предыдущая договорит. Чтобы не отставать, выберите:\n"
                          "•  ускорьте озвучку ползунком ниже, или\n•  поставьте галочку «Приостанавливать видео»: видео будет ждать голос.",
                  wraplength=440, justify="left").pack(padx=14, pady=(12, 4))
        add_slider(w, False, "Скорость озвучки, %", 60, 220, "speed")
        v1 = tk.BooleanVar(value=bool(CFG.get("pause_speech")))
        v2 = tk.BooleanVar(value=bool(CFG.get("speed_hint", True)))

        def apply():
            CFG["pause_speech"] = bool(v1.get())
            CFG["speed_hint"] = bool(v2.get())
            save_settings()
            self.sync_ui()

        def close():
            self._speed_win = None
            try:
                w.destroy()
            except Exception:
                pass
        ttk.Checkbutton(w, text="Приостанавливать видео, пока фраза не договорит", variable=v1, command=apply).pack(anchor="w", padx=14, pady=(8, 0))
        ttk.Checkbutton(w, text="Показывать это окно, когда голос не успевает", variable=v2, command=apply).pack(anchor="w", padx=14)
        ttk.Button(w, text="Готово", command=close).pack(pady=10)
        w.protocol("WM_DELETE_WINDOW", close)
        try:
            w.update_idletasks()
            w.geometry("+%d+%d" % (w.winfo_screenwidth() - w.winfo_width() - 40, w.winfo_screenheight() - w.winfo_height() - 100))
        except Exception:
            pass

    def show_model_help(self, auto=False):
        """Окно «Не успевает распознавать»: выбрать другую модель распознавания (само ничего не меняется)."""
        now = time.time()
        if auto and now - self._model_hint < 300:
            return
        self._model_hint = now
        if self._model_win is not None:
            try:
                self._model_win.lift()
                return
            except Exception:
                self._model_win = None
        w = tk.Toplevel(self.root)
        self._model_win = w
        w.title("Не успевает распознавать")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        ttk.Label(w, text=("Выбранная модель распознавания не успевает за речью.\n" if auto else "Если распознавание не успевает за речью:\n") +
                          "Перевод ничего не пропускает: видео ждёт, пока отрезок будет готов. Чтобы шло быстрее, выберите модель полегче\n"
                          "(tiny — самая быстрая, small — хороший баланс, medium и large-v3 точнее, но медленнее). Настройки сами не меняются.",
                  wraplength=460, justify="left").pack(padx=14, pady=(12, 6))
        hints = {"tiny": "tiny — самая быстрая, неточная", "base": "base — быстрая", "small": "small — хороший баланс",
                 "medium": "medium — точнее, медленнее", "large-v3": "large-v3 — самая точная, очень медленная на процессоре"}
        cb = ttk.Combobox(w, state="readonly", values=[hints[x] for x in WHISPER_SIZES], width=52)
        cb.set(hints.get(CFG["whisper"], CFG["whisper"]))
        cb.pack(padx=14, pady=4)

        def apply():
            size = WHISPER_SIZES[[hints[x] for x in WHISPER_SIZES].index(cb.get())]
            if size != CFG["whisper"]:
                CFG["whisper"] = size
                save_settings()
                for v in list(self.views):
                    try:
                        v.v_whisper.set(size)
                    except Exception:
                        pass
                self.refresh_models_state()
                if not HUB.whisper_ready(size):
                    self.download(whisper=True)
                self.set_status("Модель распознавания: %s. Перезапустите перевод (двойное F10 или Esc и F10)." % size)
            close()

        def close():
            self._model_win = None
            try:
                w.destroy()
            except Exception:
                pass
        row = ttk.Frame(w)
        row.pack(pady=10)
        ttk.Button(row, text="Выбрать эту модель", command=apply).pack(side="left", padx=4)
        ttk.Button(row, text="Оставить как есть", command=close).pack(side="left", padx=4)
        w.protocol("WM_DELETE_WINDOW", close)
        try:
            w.update_idletasks()
            w.geometry("+%d+%d" % (w.winfo_screenwidth() - w.winfo_width() - 40, w.winfo_screenheight() - w.winfo_height() - 100))
        except Exception:
            pass

    def toggle_translation(self):
        if self.engine is not None or self.filesess is not None or self.starting:
            self.stop()
        else:
            self.start()

    def toggle_autostart(self):
        CFG["autostart"] = not CFG.get("autostart", True)
        save_settings()
        try:
            set_autostart(bool(CFG["autostart"]))
            self.set_status("Автозапуск с Windows %s." % ("включён" if CFG["autostart"] else "выключен"))
        except Exception as e:
            self.set_status("Автозапуск: %s" % e)
        self.sync_ui()

    def make_shortcuts(self):
        def run():
            try:
                ok = create_shortcuts()
                CFG["shortcuts_done"] = True
                save_settings()
                self.ui(self.set_status, "Ярлыки Babelo созданы: рабочий стол и меню «Пуск». Чтобы закрепить на панели задач: "
                                         "правая кнопка на значке Babelo внизу экрана → «Закрепить на панели задач»." if ok else
                                         "Ярлыки создаются только в собранной программе (Babelo.exe).")
            except Exception as e:
                self.ui(self.set_status, "Ярлыки не созданы: %s" % e)
                log(traceback.format_exc())
        threading.Thread(target=run, daemon=True).start()

    def _bar_watch(self):
        try:
            want = bool(CFG.get("br_bar", True)) and self.browser.alive
            if want and not self.bar.dismissed:
                self.bar.show()
            elif not want:
                self.bar.hide()
                if not self.browser.alive:
                    self.bar.dismissed = False
        except Exception as e:
            log("панель браузера: %s" % e)
        self.root.after(700, self._bar_watch)

    def restart_program(self):
        """Принудительно закрывает программу целиком (перевод, голос, звук, фоновые процессы) и запускает её заново."""
        log("двойное F10: полный перезапуск программы")
        self.remember_all_geometry()
        save_settings()
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            self.stop()
            self.muter.restore()
            self.master.set(False)
            self.subs.hide()
            self.browser.close()
            NEURAL.close()
        except Exception as e:
            log("перезапуск: %s" % e)
        try:
            q = lambda x: x.replace("'", "''")
            if getattr(sys, "frozen", False):
                cmd = "Start-Process -FilePath '%s' -WorkingDirectory '%s'" % (q(sys.executable), q(os.path.dirname(sys.executable)))
            else:
                cmd = "Start-Process -FilePath '%s' -ArgumentList '\"%s\"'" % (q(sys.executable), q(os.path.abspath(__file__)))
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                              "Start-Sleep -Milliseconds 2500; " + cmd], creationflags=0x08000000, close_fds=True)
        except Exception as e:
            log("не удалось запустить заново: %s" % e)
        self.root.after(300, lambda: os._exit(0))

    def restart_session(self, why):
        """Открыто другое видео или другая вкладка: перевод полностью перезапускается для нового видео."""
        log("перезапуск перевода: %s" % why)
        self.stop()
        self.set_status("%s — перевод запускается заново…" % why)
        self.root.after(900, self.start)

    def _bridge_watch(self):
        try:
            self._ext_wait_tick()
            active = (self.engine is not None or isinstance(self.filesess, CaptionSession)) and not self.starting
            if (CFG.get("br_auto") and self.browser.alive and self.engine is None and self.filesess is None
                    and not self.starting):
                key = BRIDGE.playing_tab("bi-")                       # во встроенном браузере заиграло видео
                if key and key != self._auto_key:
                    self._auto_key = key
                    log("встроенный браузер: видео заиграло — включаю перевод")
                    self.start()
            cand = BRIDGE.switch_candidate() if active else None
            now = time.time()
            if cand is None:
                self._switch_seen = None
            elif self._switch_seen is None or self._switch_seen[0] != cand:
                self._switch_seen = (cand, now)
            elif now - self._switch_seen[1] >= 1.2:               # устойчиво, не мигание
                self._switch_seen = None
                self.restart_session("Открыто другое видео" if cand[0] == "tab" else "Переключено видео в этой вкладке")
        except Exception as e:
            log("наблюдение за вкладками: %s" % e)
        self.root.after(500, self._bridge_watch)

    def on_mode_changed(self):
        if CFG["mode"] != "live" and not self.media.available():
            self.subs.flash("Для этого режима нужен плеер Windows с управлением (YouTube в Chrome или Edge). "
                            "Сейчас такой плеер не найден — включите видео.", 6000)

    def sync_ui(self):
        for v in list(self.views):
            try:
                v.refresh_controls()
            except Exception:
                pass

    def start(self):
        if self.engine is not None or self.filesess is not None:
            return
        if CFG.get("mode_fallback_from"):                         # прошлый раз режим временно откатился — пробуем выбранный снова
            CFG["mode"] = CFG.pop("mode_fallback_from")
            self.sync_ui()
        self.ensure_voice_async()
        BRIDGE.pin_best(self._force_pin)                          # переводим то видео, которое играет сейчас
        self._force_pin = None
        if not self.models_ok(CFG.get("text_src", "auto") != "sound" and BRIDGE.fresh()):
            return
        if self.release_job:
            self.root.after_cancel(self.release_job)
            self.release_job = None
        if self.starting:
            return
        want = CFG.get("text_src", "auto")
        if want != "sound" and BRIDGE.fresh():                    # браузер подключён: сначала ищем субтитры видео
            self.starting = True
            self.banner.on(HINT)
            self.banner.status("Ищу субтитры видео…")
            if CFG.get("esc_stops"):
                self.esc_hotkey(True)
            self.set_status("Ищу субтитры видео в браузере…")
            threading.Thread(target=self._find_captions, args=(want,), daemon=True).start()
            return
        if want == "captions":
            self.set_status("Для перевода по субтитрам нужно расширение Babelo в браузере (кнопка «Установить расширение»).")
            return
        self.start_engine()

    def _find_captions(self, want):
        lang = None if CFG["source"] == "auto" else CFG["source"]
        vkey = BRIDGE.pinned_vkey
        got = self.browser.captured(vkey, lang) if self.browser.alive else None
        res = None
        if got is None:
            res = BRIDGE.request("captions", {"lang": lang}, 15.0)
            if not (isinstance(res, dict) and res.get("cues")) and self.browser.alive:
                for _ in range(20):                                # плеер сам загрузил субтитры — берём их из сети
                    got = self.browser.captured(vkey, lang)
                    if got:
                        break
                    time.sleep(0.25)
        if got is not None and not (isinstance(res, dict) and res.get("cues")):
            res = {"ok": True, "lang": got["lang"], "cues": got["cues"], "kind": got["kind"]}
        self.ui(self._captions_ready, want, res)

    def _captions_ready(self, want, res):
        self.starting = False
        if self.engine is not None or self.filesess is not None:
            return
        cues = res.get("cues") if isinstance(res, dict) else None
        why = (res.get("error") if isinstance(res, dict) else None) or "расширение не ответило"
        if cues:
            try:
                self.filesess = CaptionSession(self, cues, res.get("lang") or "en")
                eta = self.filesess.eta_text(None)
                self.set_status("Идёт перевод — это займёт %s. Готовность в процентах — вверху экрана." % eta)
                self.subs.flash("Идёт перевод. Это займёт %s. Видео начнётся, когда будет готов первый отрезок." % eta, 9000)
                return
            except Exception as e:
                why = str(e)
                log(traceback.format_exc())
        if want == "captions":
            self.banner.hide()
            self.esc_hotkey(False)
            self.set_status("Субтитры не найдены: %s" % why)
            return
        self.set_status("Субтитров нет (%s) — перевожу по звуку." % why)
        if not self.models_ok(False):                                # для звука нужна модель распознавания
            return
        self.start_engine()

    def models_ok(self, captions_only):
        """Нужные модели на месте? Если нет — скачиваем ВЫБРАННЫЕ (настройки не меняем) и включаем перевод после загрузки.
        Для перевода по субтитрам модель распознавания не нужна."""
        need_w = not captions_only and not HUB.whisper_ready(CFG["whisper"])
        need_t = not HUB.translator_ready()
        if not (need_w or need_t):
            return True
        if self.dl_thread is not None and self.dl_thread.is_alive():
            self.set_status("Модели ещё загружаются — перевод включится сам.")
            return False
        what = " и ".join(x for x in (("модель распознавания «%s»" % CFG["whisper"]) if need_w else "",
                                      "модель перевода" if need_t else "") if x)
        self.set_status("Нужно скачать: %s. Скачиваю сама, потом перевод включится." % what)
        self.subs.flash("Скачиваю: %s. Прогресс — в окне Babelo (F10)" % what, 8000)
        self.download(whisper=need_w, then_start=True)
        return False

    def start_engine(self):
        self.engine = Engine(self)
        self.engine.start()
        self.set_status("Перевод включён. F10 — меню, Esc — выключить, F10 два раза подряд — перезапуск программы.")
        self.banner.on(HINT)                                      # видна всё время, пока идёт перевод
        if CFG.get("esc_stops"):
            self.esc_hotkey(True)
        self.on_mode_changed()

    def install_extension(self):
        """Расширение нельзя поставить в Chrome/Edge без участия пользователя: готовим папку и ведём по шагам."""
        install_extension_files()
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(EXT_DIR)
            self.root.update()
        except Exception:
            pass
        chrome = messagebox.askyesno("Расширение для браузера",
                                     "Папка расширения скопирована в буфер обмена:\n%s\n\nОткрыть страницу расширений в Google Chrome?\n"
                                     "(Нет — открыть в Microsoft Edge)" % EXT_DIR)
        url, exe = ("chrome://extensions", "chrome") if chrome else ("edge://extensions", "msedge")
        try:
            subprocess.Popen(["cmd", "/c", "start", "", exe, url], creationflags=0x08000000)
        except Exception as e:
            self.set_status("Не удалось открыть браузер: %s. Откройте %s вручную." % (e, url))
        messagebox.showinfo("Установка расширения (один раз)",
                            "1. Включите «Режим разработчика» (Chrome: справа вверху, Edge: слева внизу).\n"
                            "2. Нажмите «Загрузить распакованное расширение».\n"
                            "3. В окне выбора папки нажмите Ctrl+V (путь уже в буфере обмена), потом Enter и «Выбор папки».\n"
                            "4. Обновите вкладку с видео (F5).\n\n"
                            "Дальше расширение обновляется само вместе с программой.")

    def _maybe_prompt_ext(self):
        if self.autostart_launch or BRIDGE.fresh() or CFG.get("ext_prompted") or self.root.state() == "withdrawn":
            return
        CFG["ext_prompted"] = True
        save_settings()
        if messagebox.askyesno("Babelo", "Установить расширение для браузера?\nОно нужно, чтобы переводить видео онлайн по субтитрам "
                                         "(без повторов) и перематывать его. Сделать это сейчас?"):
            self.install_extension()

    def stop(self):
        self.starting = False
        self._auto_key = BRIDGE.playing_tab("bi-") or self._auto_key      # видео играет дальше — само не включать
        BRIDGE.unpin()
        had_engine = self.engine is not None
        if self.engine is not None:
            self.engine.stop()
            self.engine = None
        fs, self.filesess = self.filesess, None
        if fs is not None:
            fs.close()
        self.muter.restore()
        self.master.set(False)
        self.esc_hotkey(False)
        self.menu.hide()
        self.subs.hide()
        self.banner.hide()
        try:
            if had_engine:
                self.media.play()                                 # не оставляем видео на паузе
        except Exception:
            pass
        self.set_status("Перевод выключен. F10 — включить.")
        self.release_job = self.root.after(180000, HUB.release)    # освободить память через 3 минуты

    def fail(self, where, exc):
        log("ОШИБКА (%s): %s" % (where, exc))
        log(traceback.format_exc())
        self.ui(self._fail_ui, where, exc)

    def _fail_ui(self, where, exc):
        self.stop()
        self.set_status("Остановлено: %s — %s" % (where, exc))
        self.subs.flash("Babelo остановлен: %s" % str(exc)[:90], 6000)

    def full_close(self):
        try:
            self.stop()
            self.muter.restore()
            self.master.set(False)
            self.subs.hide()
            self.remember_all_geometry()
            self.browser.close()
            NEURAL.close()
            save_settings()
            try:
                self.tray.stop()
            except Exception:
                pass
            self.root.destroy()
        finally:
            os._exit(0)

    # --- главное окно
    def hide_main(self):
        remember_geom("main", self.root)
        self.root.withdraw()
        if not self.hidden_note:
            self.hidden_note = True
            messagebox.showinfo("Babelo", "Babelo продолжает работать в фоне: значок возле часов (если не виден — стрелка ^ рядом с часами).\n"
                                          "Левая кнопка по значку — открыть окно, правая — меню. F10 — включить перевод.\n"
                                          "Полностью закрыть: кнопка «Полное закрытие программы» (в окне или в меню).")

    def show_main(self):
        self.sync_ui()
        self.root.deiconify()
        self.root.lift()

    def set_status(self, text):
        self.status.config(text=text)
        log(text)

    def _build_main(self):
        r = self.root
        top = tk.Frame(r)
        top.pack(side="top", fill="x", padx=10, pady=6)
        self.status = tk.Label(top, text="Нажмите F10, когда модели скачаны.", anchor="w", justify="left",
                               wraplength=520, font=("Segoe UI", 10, "bold"))
        self.status.pack(side="left", fill="x", expand=True)
        ttk.Button(top, text="Полное закрытие программы", command=self.full_close).pack(side="right", padx=4)
        ttk.Label(r, text="F10: включить · ещё раз: меню · Esc: выключить · два раза подряд: перезапуск программы").pack(side="bottom", pady=3)
        self.logbox = tk.Text(r, height=7, state="disabled", bg="#111", fg="#ddd", font=("Consolas", 9))
        self.logbox.pack(side="bottom", fill="x", padx=10, pady=4)
        outer, inner, canvas = make_scroll(r)
        outer.pack(side="top", fill="both", expand=True)
        self.main_view = self.build_settings(inner, False)

    def build_settings(self, parent, dark=False):
        """ВСЕ настройки программы. Одно и то же строится в главном окне и в меню по F10 — меню единое."""
        V = SettingsView()
        fb = ttk.Frame(parent)
        fb.pack(fill="x", padx=10, pady=(8, 2))
        ttk.Button(fb, text="Открыть видео/аудио файл (проигрыватель с непрерывным переводом)", command=self.pick_file).pack(side="left", padx=2)
        ttk.Button(fb, text="Открыть ссылку…", command=self.pick_url).pack(side="left", padx=2)
        ttk.Button(fb, text="Установить расширение для браузера", command=self.install_extension).pack(side="left", padx=2)
        fb2 = ttk.Frame(parent)
        fb2.pack(fill="x", padx=10, pady=(2, 2))
        ttk.Button(fb2, text="Выключить перевод (Esc)", command=self.stop).pack(side="left", padx=2)
        ttk.Button(fb2, text="Перезапустить программу (двойное F10)", command=self.restart_program).pack(side="left", padx=2)

        ttk.Label(parent, text="F10 в обычном браузере (Chrome, Edge…): видео встаёт на паузу, ссылка копируется и открывается во встроенном окне Babelo, "
                               "перевод включается в выбранном режиме. F10 в окне Babelo — меню.", wraplength=480, justify="left").pack(anchor="w", padx=12, pady=(8, 0))

        # --- запуск и ярлыки
        ttk.Label(parent, text="Запуск и значок", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        V.v_autostart = tk.BooleanVar(value=bool(CFG.get("autostart", True)))
        V.v_bar = tk.BooleanVar(value=bool(CFG.get("br_bar", True)))

        def os_opts():
            if bool(V.v_autostart.get()) != bool(CFG.get("autostart", True)):
                self.toggle_autostart()
            CFG["br_bar"] = bool(V.v_bar.get())
            save_settings()
        ttk.Checkbutton(parent, text="Запускать вместе с Windows (сразу в значок возле часов)", variable=V.v_autostart,
                        command=os_opts).pack(anchor="w", padx=12)
        ttk.Button(parent, text="Создать ярлыки (рабочий стол, меню «Пуск»)", command=self.make_shortcuts).pack(anchor="w", padx=12, pady=2)

        # --- встроенный браузер: окно Chrome/Edge со своим профилем Babelo, под управлением программы
        ttk.Label(parent, text="Встроенный браузер Babelo", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        ttk.Label(parent, text="Адрес сайта, ссылка на видео или слова для поиска в Google:",
                  wraplength=480, justify="left").pack(anchor="w", padx=12)
        rowe = ttk.Frame(parent)
        rowe.pack(fill="x", padx=12, pady=2)
        V.br_entry = ttk.Entry(rowe)
        V.br_entry.pack(side="left", fill="x", expand=True)
        V.br_entry.bind("<Return>", lambda e: self.browser_open(V.br_entry.get()))
        ttk.Button(rowe, text="Enter ↵", width=8, command=lambda: self.browser_open(V.br_entry.get())).pack(side="left", padx=(4, 0))
        fb3 = ttk.Frame(parent)
        fb3.pack(fill="x", padx=10, pady=2)
        def br_paste():
            try:
                text = " ".join(self.root.clipboard_get().split())
            except Exception:
                text = ""
            V.br_entry.delete(0, "end")
            V.br_entry.insert(0, text)
        ttk.Button(fb3, text="Вставить", command=br_paste).pack(side="left", padx=2)
        ttk.Button(fb3, text="Открыть / Найти в Google", command=lambda: self.browser_open(V.br_entry.get())).pack(side="left", padx=2)
        ttk.Button(fb3, text="Найти на YouTube", command=lambda: self.browser_open(V.br_entry.get(), "youtube")).pack(side="left", padx=2)
        ttk.Button(fb3, text="Закрыть браузер", command=self.browser.close).pack(side="left", padx=2)

        def br_combo(title, pairs, key):
            ttk.Label(parent, text=title).pack(anchor="w", padx=12)
            cb = ttk.Combobox(parent, state="readonly", values=[t for _, t in pairs])
            cb.set(label_of(pairs, CFG.get(key)))
            cb.pack(fill="x", padx=12, pady=(0, 3))

            def pick(_=None):
                CFG[key] = key_of(pairs, cb.get())
                save_settings()
            cb.bind("<<ComboboxSelected>>", pick)
        br_combo("Окно браузера (применяется при следующем открытии):", BR_MODES, "br_mode")
        br_combo("Какой браузер использовать:", BR_WHICH, "br_which")
        V.v_br_auto = tk.BooleanVar(value=bool(CFG.get("br_auto", True)))
        V.v_br_rem = tk.BooleanVar(value=bool(CFG.get("br_remember", True)))
        V.v_br_ask = tk.BooleanVar(value=bool(CFG.get("br_ask_dir", True)))
        V.v_br_ads = tk.BooleanVar(value=bool(CFG.get("br_adblock", True)))
        V.v_br_adv = tk.BooleanVar(value=bool(CFG.get("br_adv", True)))

        def br_opts():
            CFG["br_auto"] = bool(V.v_br_auto.get())
            CFG["br_remember"] = bool(V.v_br_rem.get())
            CFG["br_ask_dir"] = bool(V.v_br_ask.get())
            CFG["br_adblock"] = bool(V.v_br_ads.get())
            CFG["br_adv"] = bool(V.v_br_adv.get())
            save_settings()
        ttk.Checkbutton(parent, text="Включать перевод видео сам, когда в браузере заиграло видео", variable=V.v_br_auto,
                        command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Панель Babelo над браузером: ◀ ▶ ⟳ адресная строка, ★ закладки, новая вкладка", variable=V.v_bar,
                        command=os_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Запоминать входы в аккаунты, закладки и историю (свой профиль)", variable=V.v_br_rem,
                        command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="При скачивании спрашивать, куда сохранить файл", variable=V.v_br_ask,
                        command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Блокировать рекламу и всплывающие окна (списки фильтров как у AdBlock; реклама в видео не переводится)",
                        variable=V.v_br_ads, command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Расширенные правила uBlock: скриптлеты, фильтры по тексту, заглушки вместо рекламных скриптов "
                                     "(отключите, если какой-то сайт работает неправильно)",
                        variable=V.v_br_adv, command=br_opts).pack(anchor="w", padx=12)
        rowa = ttk.Frame(parent)
        rowa.pack(fill="x", padx=12, pady=(0, 3))
        V.ad_info = ttk.Label(rowa, text=ADBLOCK.info, wraplength=330, justify="left")
        V.ad_info.pack(side="left", fill="x", expand=True)
        ttk.Button(rowa, text="Обновить фильтры", command=lambda: threading.Thread(target=lambda: ADBLOCK.load(True),
                                                                                    daemon=True).start()).pack(side="left", padx=(4, 0))
        ttk.Label(parent, text="Папка для скачанных файлов по умолчанию (пусто — «Загрузки»):").pack(anchor="w", padx=12)
        rowd = ttk.Frame(parent)
        rowd.pack(fill="x", padx=12, pady=(0, 3))
        V.br_dir = ttk.Entry(rowd)
        V.br_dir.insert(0, CFG.get("br_dl_dir", ""))
        V.br_dir.pack(side="left", fill="x", expand=True)

        def br_dir_save(_e=None):
            CFG["br_dl_dir"] = V.br_dir.get().strip()
            save_settings()

        def br_dir_pick():
            d = filedialog.askdirectory(parent=self.root, title="Папка для скачанных файлов")
            if d:
                V.br_dir.delete(0, "end")
                V.br_dir.insert(0, d)
                br_dir_save()
        V.br_dir.bind("<FocusOut>", br_dir_save)
        V.br_dir.bind("<Return>", br_dir_save)
        ttk.Button(rowd, text="Выбрать…", command=br_dir_pick).pack(side="left", padx=(4, 0))
        ttk.Label(parent, text="Стартовая страница браузера:").pack(anchor="w", padx=12)
        V.br_home = ttk.Entry(parent)
        V.br_home.insert(0, CFG.get("br_home", "https://www.google.com"))
        V.br_home.pack(fill="x", padx=12, pady=(0, 4))

        def br_home_save(_e=None):
            CFG["br_home"] = V.br_home.get().strip() or "https://www.google.com"
            save_settings()
        V.br_home.bind("<FocusOut>", br_home_save)
        V.br_home.bind("<Return>", br_home_save)
        ttk.Label(parent, text="Перевод страницы — как в Chrome: значок перевода в адресной строке или правая кнопка → «Перевести». "
                               "Любой язык выбирается в панели перевода (меню ⋮). Закладки: звёздочка в адресной строке или Ctrl+D. "
                               "Свои правила — файл %LOCALAPPDATA%\\Babelo\\adblock-user.txt (синтаксис AdBlock, например ||site.com^), "
                               "сайты без блокировки — adblock-allow.txt, свои домены — adblock-extra.txt. "
                               "Подгрузка видео вперёд — ползунок «Непрерывный: длина отрезка подгрузки» ниже.",
                  wraplength=480, justify="left").pack(anchor="w", padx=12, pady=(0, 6))
        f = ttk.Frame(parent)
        f.pack(fill="x", padx=10, pady=4)
        names = [LANGS[c][0] for c in LANGS]
        codes = list(LANGS)
        V.v_src = tk.StringVar(value="Авто" if CFG["source"] == "auto" else LANGS.get(CFG["source"], ("Авто",))[0])
        V.v_dst = tk.StringVar(value=LANGS[CFG["target"]][0])
        V.v_whisper = tk.StringVar(value=CFG["whisper"])
        V.v_engine = tk.StringVar(value=label_of(ENGINES, CFG["engine"]))
        V.v_voice = tk.StringVar(value=CFG.get("voice", ""))

        def row(i, text, widget):
            ttk.Label(f, text=text).grid(row=i, column=0, sticky="w", pady=3)
            widget.grid(row=i, column=1, sticky="ew", padx=8, pady=3)
        f.columnconfigure(1, weight=1)
        cs = ttk.Combobox(f, textvariable=V.v_src, values=["Авто"] + names, state="readonly")
        cd = ttk.Combobox(f, textvariable=V.v_dst, values=names, state="readonly")
        cw = ttk.Combobox(f, textvariable=V.v_whisper, values=WHISPER_SIZES, state="readonly")
        ce = ttk.Combobox(f, textvariable=V.v_engine, state="readonly", values=[t for _, t in ENGINES])
        V.cv = ttk.Combobox(f, textvariable=V.v_voice, state="readonly")
        row(0, "Язык оригинала", cs)
        row(1, "Перевод на", cd)
        row(2, "Распознавание (tiny быстро … large-v3 точно)", cw)
        row(3, "Озвучка", ce)
        row(4, "Голос", V.cv)

        def pick_src(_=None):
            n = V.v_src.get()
            CFG["source"] = "auto" if n == "Авто" else codes[names.index(n)]
            save_settings()

        def fill_voices(_=None, reset=False):
            lang = CFG["target"]
            if CFG["engine"] == "edge":
                vals = LANGS[lang][3]
            elif CFG["engine"] == "neural":
                vals = [lab for lab, _ in neural_list(lang)]
                if not vals:
                    self.set_status("Для этого языка нет нейросетевого голоса — будет говорить голос Windows.")
            else:
                vals = list_sapi_voices(lang)
            V.cv.config(values=vals)
            key = "%s:%s" % (CFG["engine"], lang)
            if reset and vals and CFG.get("voice") not in vals:         # язык или тип озвучки сменил пользователь
                remembered = (CFG.get("voice_by") or {}).get(key)
                CFG["voice"] = remembered if remembered in vals else vals[0]
            V.v_voice.set(CFG.get("voice", ""))                         # при запуске сохранённый голос не трогаем

        def pick_dst(_=None):
            CFG["target"] = codes[names.index(V.v_dst.get())]
            fill_voices(reset=True)
            save_settings()
            self.ensure_voice_async()

        def pick_whisper(_=None):
            CFG["whisper"] = V.v_whisper.get()
            save_settings()
            self.refresh_models_state()
            if not HUB.ready(CFG["whisper"]):
                self.set_status("Для модели %s нужна загрузка — нажмите «Скачать модели»." % CFG["whisper"])

        def pick_engine(_=None):
            CFG["engine"] = key_of(ENGINES, V.v_engine.get())
            fill_voices(reset=True)
            save_settings()
            self.ensure_voice_async()

        def pick_voice(_=None):
            CFG["voice"] = V.v_voice.get()
            CFG.setdefault("voice_by", {})["%s:%s" % (CFG["engine"], CFG["target"])] = CFG["voice"]
            save_settings()
            self.ensure_voice_async()
        cs.bind("<<ComboboxSelected>>", pick_src)
        cd.bind("<<ComboboxSelected>>", pick_dst)
        cw.bind("<<ComboboxSelected>>", pick_whisper)
        ce.bind("<<ComboboxSelected>>", pick_engine)
        V.cv.bind("<<ComboboxSelected>>", pick_voice)
        fill_voices()

        # те же настройки, что в коротком меню: режимы, субтитры, паузы, повторы, громкость
        V.refresh_controls = add_controls(parent, False, self)
        V.v_pause_speech = tk.BooleanVar(value=bool(CFG.get("pause_speech", False)))
        base_refresh = V.refresh_controls

        def ps_opt():
            CFG["pause_speech"] = bool(V.v_pause_speech.get())
            save_settings()
        ttk.Checkbutton(parent, text="Приостанавливать видео, пока фраза не договорит (голос не перебивается)",
                        variable=V.v_pause_speech, command=ps_opt).pack(anchor="w", padx=12)
        ttk.Button(parent, text="Не успевает озвучивать", command=self.show_speed_help).pack(anchor="w", padx=12, pady=2)
        ttk.Button(parent, text="Не успевает распознавать", command=self.show_model_help).pack(anchor="w", padx=12, pady=2)
        V.refresh_controls = lambda: (base_refresh(), V.v_pause_speech.set(bool(CFG.get("pause_speech", False))))
        V.v_esc = tk.BooleanVar(value=bool(CFG.get("esc_stops", True)))

        def chg2():
            CFG["esc_stops"] = bool(V.v_esc.get())
            save_settings()
        ttk.Checkbutton(parent, text="Esc выключает перевод (пока перевод включён, Esc не работает в других программах)",
                        variable=V.v_esc, command=chg2).pack(anchor="w", padx=12, pady=(8, 0))

        # потоки распознавания — только здесь
        lab = ttk.Label(parent, text="")
        lab.pack(anchor="w", padx=12, pady=(8, 0))

        def upd(v):
            CFG["threads"] = int(float(v))
            lab.config(text="Потоки распознавания (больше — быстрее, но тяжелее): %d" % CFG["threads"])
        sc = ttk.Scale(parent, from_=2, to=12, orient="horizontal", command=upd)
        sc.set(int(CFG["threads"]))
        sc.bind("<ButtonRelease-1>", lambda e: save_settings())
        sc.pack(fill="x", padx=12)
        upd(CFG["threads"])

        V.models_lbl = ttk.Label(parent, text="", font=("Segoe UI", 9, "bold"))
        V.models_lbl.pack(anchor="w", padx=12, pady=(10, 0))
        V.dl_label = ttk.Label(parent, text="Загрузка не идёт.", wraplength=640)
        V.dl_label.pack(anchor="w", padx=12)
        V.dl_bar = ttk.Progressbar(parent, maximum=100)
        V.dl_bar.pack(fill="x", padx=12, pady=2)
        V.stats_lbl = ttk.Label(parent, text="Перевод выключен.", wraplength=640)
        V.stats_lbl.pack(anchor="w", padx=12, pady=2)
        tkf = ttk.Frame(parent)
        tkf.pack(fill="x", padx=12, pady=2)
        ttk.Label(tkf, text="Токен GitHub (нужен только для закрытого репозитория):").pack(side="left")
        V.v_token = tk.StringVar(value=str(CFG.get("github_token", "")))
        te = ttk.Entry(tkf, textvariable=V.v_token, show="•", width=22)
        te.pack(side="left", padx=6)

        def save_token(_=None):
            CFG["github_token"] = V.v_token.get().strip()
            save_settings()
        te.bind("<FocusOut>", save_token)
        bar = ttk.Frame(parent)
        bar.pack(fill="x", padx=8, pady=8)
        ttk.Button(bar, text="Скачать модели", command=self.download).pack(side="left", padx=4)
        ttk.Button(bar, text="Отмена загрузки", command=lambda: self.dl_cancel.set()).pack(side="left", padx=4)
        V.btn_update = ttk.Button(bar, text="Проверить обновления", command=self.on_update_btn)
        V.btn_update.pack(side="left", padx=4)
        ttk.Button(bar, text="Проверить голос", command=self.test_voice).pack(side="left", padx=4)
        if dark:
            restyle(parent)
        enable_clipboard_all(parent, self.root)
        self.views.append(V)
        return V

    def ensure_voice_async(self):
        """Выбран нейроголос, а файлов нет: скачиваем его в фоне (прогресс на полосе загрузки)."""
        if CFG["engine"] != "neural":
            return
        mid = neural_id(CFG["target"])
        if not mid or neural_ready(mid):
            return
        if self.voice_thread is not None and self.voice_thread.is_alive():
            return
        self.voice_cancel.clear()

        def run():
            try:
                download_neural(mid, lambda t, f: self.ui(self._on_progress, t, f), self.voice_cancel)
                self.ui(self.set_status, "Голос скачан ✓ Нажмите «Проверить голос».")
            except Cancelled:
                self.ui(self.set_status, "Загрузка голоса отменена.")
            except Exception as e:
                self.ui(self.set_status, "Не удалось скачать голос: %s. Пока говорит голос Windows; повторите выбор голоса." % e)
                log(traceback.format_exc())
        self.voice_thread = threading.Thread(target=run, daemon=True)
        self.voice_thread.start()
        self.set_status("Скачиваю нейроголос (~60 МБ) — прогресс на полосе загрузки.")

    def browser_open(self, text, search=None):
        try:
            self.browser.open(text, search)
            self.set_status("Встроенный браузер открыт. Включите видео — перевод начнётся сам (или нажмите F10).")
        except Exception as e:
            self.set_status("Встроенный браузер: %s" % e)
            log(traceback.format_exc())

    def vset(self, name, **kw):
        for v in list(self.views):
            try:
                getattr(v, name).config(**kw)
            except Exception:
                pass

    def vbar(self, value):
        for v in list(self.views):
            try:
                v.dl_bar["value"] = value
            except Exception:
                pass

    def pick_file(self):
        p = filedialog.askopenfilename(title="Видео или аудио", filetypes=[
            ("Видео и аудио", "*.mp4 *.mkv *.avi *.mov *.webm *.m4v *.ts *.mp3 *.m4a *.wav *.flac *.ogg"), ("Все файлы", "*.*")])
        if p:
            self.open_file(p)

    def pick_url(self):
        u = simpledialog.askstring("Ссылка", "Прямая ссылка на видео или аудио (mp4, m3u8, mp3…):", parent=self.root)
        if u:
            self.open_file(u.strip())

    def open_file(self, path):
        if not HUB.ready(CFG["whisper"]):
            self.set_status("Сначала скачайте модели (кнопка «Скачать модели»).")
            return
        if self.engine is not None or self.filesess is not None:
            self.stop()
        try:
            self.filesess = FileSession(self, path)
        except Exception as e:
            self.filesess = None
            self.set_status("Не удалось открыть проигрыватель: %s" % e)
            log(traceback.format_exc())
            return
        self.banner.on(HINT)
        if CFG.get("esc_stops"):
            self.esc_hotkey(True)
        self.set_status("Файл открыт: перевод готовится вперёд, потом видео пойдёт с переводом. F10 — меню.")

    def refresh_models_state(self):
        w = os.path.exists(os.path.join(HUB.whisper_dir(CFG["whisper"]), "model.bin"))
        n = os.path.exists(os.path.join(NLLB_DIR, "model.bin"))
        self.vset("models_lbl", text="Модели:  распознавание (%s) — %s     перевод (NLLB) — %s" % (
            CFG["whisper"], "✓ скачано" if w else "✗ нет", "✓ скачано" if n else "✗ нет"))

    def _on_progress(self, text, frac):
        self.vset("dl_label", text=text)
        if frac is not None:
            self.vbar(frac * 100)

    def download(self, whisper=True, then_start=False):
        if self.dl_thread is not None and self.dl_thread.is_alive():
            self.set_status("Загрузка уже идёт — следите за полосой ниже.")
            return
        self.dl_cancel.clear()
        self.vbar(0)

        def run():
            try:
                HUB.download(CFG["whisper"], lambda t, f: self.ui(self._on_progress, t, f), self.dl_cancel, whisper)
                mid = neural_id(CFG["target"]) if CFG["engine"] == "neural" else None
                if mid:
                    download_neural(mid, lambda t, f: self.ui(self._on_progress, t, f), self.dl_cancel)
                self.ui(self.set_status, "Модели готовы ✓ Включите видео и нажмите F10." if not then_start
                        else "Модели скачаны ✓ Включаю перевод…")
                if then_start:
                    self.ui(self.start)
            except Cancelled:
                self.ui(self.set_status, "Загрузка отменена. «Скачать модели» продолжит с того же места.")
            except Exception as e:
                self.ui(self.set_status, "Ошибка загрузки: %s. Проверьте интернет и нажмите «Скачать модели» — загрузка продолжится." % e)
                log(traceback.format_exc())
            finally:
                self.ui(self.refresh_models_state)
        self.dl_thread = threading.Thread(target=run, daemon=True)
        self.dl_thread.start()
        self.set_status("Загрузка моделей началась — прогресс на полосе ниже.")

    # --- обновления: новая версия ставится ПОВЕРХ старой, модели и настройки остаются
    def on_update_btn(self):
        if self.pending_update:
            self.install_update()
        else:
            self.check_updates(False)

    def check_updates(self, silent=False):
        def run():
            try:
                build, asset = check_update()
                if build > APP_BUILD and asset:
                    self.ui(self.offer_update, build, asset, silent)
                elif not silent:
                    self.ui(self.set_status, "У вас последняя версия (сборка %d)." % APP_BUILD)
            except Exception as e:
                log("проверка обновлений: %s" % e)
                if not silent:
                    self.ui(self.set_status, "Не удалось проверить обновления: %s" % e)
        threading.Thread(target=run, daemon=True).start()

    def offer_update(self, build, asset, silent):
        self.pending_update = (build, asset)
        self.vset("btn_update", text="Установить обновление (сборка %d)" % build)
        self.set_status("Вышла новая версия (сборка %d, у вас %d). Нажмите «Установить обновление»." % (build, APP_BUILD))
        if silent and self.root.state() != "withdrawn" and self.engine is None:
            if messagebox.askyesno("Babelo", "Вышла новая версия (сборка %d). Установить сейчас?\n"
                                              "Модели и настройки сохранятся, удалять ничего не нужно." % build):
                self.install_update()

    def install_update(self):
        if not getattr(sys, "frozen", False):
            self.set_status("Обновление работает только в собранной программе Babelo.exe.")
            return
        if self.engine is not None:
            self.set_status("Сначала выключите перевод (Esc или кнопка «Выключить перевод»), потом обновляйте.")
            return
        if not self.pending_update:
            self.check_updates(False)
            return
        if self.dl_thread is not None and self.dl_thread.is_alive():
            self.set_status("Загрузка уже идёт — следите за полосой ниже.")
            return
        build, asset = self.pending_update
        zip_path = os.path.join(tempfile.gettempdir(), "Babelo-update-%d.zip" % build)
        self.dl_cancel.clear()
        self.vbar(0)

        def run():
            try:
                download_asset(asset, zip_path, lambda t, f: self.ui(self._on_progress, t, f), self.dl_cancel)
                self.ui(self._finish_update, zip_path)
            except Cancelled:
                self.ui(self.set_status, "Загрузка обновления отменена.")
            except Exception as e:
                self.ui(self.set_status, "Не удалось скачать обновление: %s" % e)
                log(traceback.format_exc())
        self.dl_thread = threading.Thread(target=run, daemon=True)
        self.dl_thread.start()
        self.set_status("Скачиваю обновление — прогресс на полосе ниже.")

    def _finish_update(self, zip_path):
        try:
            launch_updater(zip_path)
        except Exception as e:
            self.set_status("Не удалось запустить установку обновления: %s" % e)
            return
        self.set_status("Устанавливаю обновление… Babelo закроется, откроется чёрное окно установки (не закрывайте его) — потом программа запустится сама.")
        self.muter.restore()
        self.master.set(False)
        self.remember_all_geometry()
        save_settings()
        try:
            NEURAL.close()
        except Exception:
            pass
        self.root.after(1200, lambda: os._exit(0))

    def _tick(self):
        e = self.engine
        if self.filesess is not None:
            fs = self.filesess
            txt = "Проигрыватель: %s · фраз переведено: %d · язык файла: %s" % (fs.status, len(fs.items), fs.src_lang)
        elif e is None:
            txt = "Перевод выключен. F10 — включить. Расширение браузера: %s." % ("подключено" if BRIDGE.fresh() else "не подключено")
        else:
            if not e.listening:
                sound = "подключаюсь к звуку компьютера…"
            else:
                sound = "звук идёт" if time.time() - e.last_loud < 2 else "тихо (включите видео или музыку)"
            s = e.stats
            if self.media.available():
                player = "плеер: %s%s" % ("расширение браузера" if self.media.src == "ext" else "Windows",
                                          "" if self.media.can_seek() else ", без перемотки")
            else:
                player = "плеер не найден"
            txt = "Перевод включён · слышу: %s · %s · фраз услышано %d, распознано %d, переведено %d, озвучено %d, ошибок %d" % (
                sound, player, s["heard"], s["recognised"], s["translated"], s["spoken"], s["errors"])
        self.vset("stats_lbl", text=txt)
        self.vset("ad_info", text="%s · заблокировано запросов: %d" % (ADBLOCK.info, ADBLOCK.blocked))
        self.root.after(1000, self._tick)

    def test_voice(self):
        def run():
            com_init()
            try:
                Tts().speak(TEST_PHRASE.get(CFG["target"], TEST_PHRASE["en"]), CFG["target"], threading.Event())
                self.ui(self.set_status, "Проверка голоса выполнена. Вы слышали голос?")
            except Exception as e:
                self.ui(self.set_status, "Ошибка озвучки: %s" % e)
                log(traceback.format_exc())
        threading.Thread(target=run, daemon=True).start()

    def run(self):
        self.root.mainloop()

def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--neural-worker":      # отдельный процесс озвучки нейроголосом
        try:
            lf = open(neural_worker_log_path(), "a", buffering=1)
            os.dup2(lf.fileno(), 1)
            os.dup2(lf.fileno(), 2)
        except Exception:
            pass
        neural_worker_main(int(sys.argv[2]))
        return
    k32 = ctypes.windll.kernel32
    mutex = k32.CreateMutexW(None, False, "Babelo_single_instance")
    if k32.GetLastError() == 183:
        try:                                                       # окно уже работающей программы — на передний план
            import requests
            requests.post("http://127.0.0.1:%d/app/show" % LocalServer.PORT, json={}, timeout=3).raise_for_status()
            return
        except Exception:
            pass
        r = tk.Tk(); r.withdraw()
        messagebox.showinfo("Babelo", "Babelo уже запущен. Значок — возле часов, F10 — включить перевод.")
        return
    try:
        App().run()
    except Exception:
        log(traceback.format_exc())
        raise

if __name__ == "__main__":
    main()

