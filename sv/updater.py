"""Обновления программы: с GitHub (последний релиз) или из zip-файла."""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from sv.config import VERSION, log

APP_DIR = Path(__file__).resolve().parent
HEADERS = {"User-Agent": "SubtitleVoice-updater", "Accept": "application/vnd.github+json"}
ALLOWED_EXT = {".py", ".txt", ".bat", ".md", ".iss", ".png", ".ico"}
FROZEN = bool(getattr(sys, "frozen", False))
DEFAULT_REPO = "panaceaun-cmd/babelo-windows"


def _iso_to_ts(s):
    from datetime import datetime
    try:
        return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=__import__("datetime").timezone.utc).timestamp()
    except Exception:
        return 0.0


def installed_stamp():
    """Время сборки установленной копии (файл программы)."""
    try:
        return Path(sys.executable if FROZEN else APP_DIR / "app.py").stat().st_mtime
    except Exception:
        return 0.0


def parse_version(s):
    nums = re.findall(r"\d+", s or "")
    return tuple(int(n) for n in nums[:4]) or (0,)


def normalize_repo(text):
    """Принимает 'владелец/репозиторий' или ссылку на GitHub. Возвращает 'владелец/репозиторий' или ''."""
    t = (text or "").strip()
    t = re.sub(r"^https?://(www\.)?github\.com/", "", t)
    t = re.sub(r"\.git$", "", t).strip("/")
    t = "/".join(t.split("/")[:2])
    return t if re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", t) else ""


def check_latest(repo):
    """Спрашивает GitHub о последнем релизе. Возвращает словарь или бросает RuntimeError."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=20) as r:
            data = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            raise RuntimeError("Репозиторий или релиз не найден. Репозиторий должен быть публичным и иметь хотя бы один релиз.")
        raise RuntimeError(f"GitHub ответил ошибкой {e.code}.")
    except Exception as e:
        raise RuntimeError(f"Нет связи с GitHub: {e}")

    tag = data.get("tag_name") or ""
    assets = data.get("assets") or []
    kind, link, stamp, size = "zip", None, 0.0, 0
    if FROZEN:
        for a in assets:
            n = (a.get("name") or "").lower()
            if n.endswith(".exe") and "setup" in n:
                kind, link = "installer", a.get("browser_download_url")
                size = int(a.get("size") or 0)
                stamp = _iso_to_ts(a.get("updated_at") or "")
                break
    else:
        for a in assets:
            if (a.get("name") or "").lower().endswith(".zip"):
                link = a.get("browser_download_url")
                break
        if not link:
            link = data.get("zipball_url")
    if re.search(r"\d", tag):
        newer = parse_version(tag) > parse_version(VERSION)
    else:  # тег вида "latest": сравниваем время сборки
        newer = bool(stamp) and stamp > installed_stamp() + 1800
    if tag.lower() == "latest":
        tag = "последняя сборка"
    return {
        "tag": tag,
        "newer": newer,
        "url": link,
        "kind": kind,
        "size": size,
        "notes": (data.get("body") or "").strip(),
        "page": data.get("html_url") or "",
    }


def download(url, dest, progress=None, expected=0):
    req = urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"]})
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
                progress(int(done * 100 / total))
    got = os.path.getsize(dest)
    need = expected or total
    if need and got != need:
        raise RuntimeError(f"Файл скачался не полностью ({got} из {need} байт). Проверьте интернет и повторите.")
    if str(dest).lower().endswith(".exe"):
        with open(dest, "rb") as f:
            if f.read(2) != b"MZ":
                raise RuntimeError("Скачанный файл не является установщиком.")


def apply_zip(zip_path):
    """Заменяет файлы программы файлами из архива. Возвращает список обновлённых файлов."""
    if FROZEN:
        raise RuntimeError("Версия .exe обновляется установщиком, а не архивом.")
    with zipfile.ZipFile(zip_path) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        roots = [n[: -len("app.py")] for n in names if n.rsplit("/", 1)[-1] == "app.py" and n.count("/") <= 2]
        if not roots:
            raise RuntimeError("В архиве нет файла app.py: это не архив программы.")
        root = min(roots, key=len)
        old_req = (APP_DIR / "requirements.txt").read_text(encoding="utf-8") if (APP_DIR / "requirements.txt").exists() else ""

        backup = APP_DIR / "_backup"
        shutil.rmtree(backup, ignore_errors=True)
        backup.mkdir(exist_ok=True)

        updated = []
        for n in names:
            if not n.startswith(root):
                continue
            rel = n[len(root):]
            # только файлы верхнего уровня с разрешёнными расширениями (защита от записи вне папки)
            if not rel or "/" in rel or "\\" in rel or rel.startswith(".") or Path(rel).suffix.lower() not in ALLOWED_EXT:
                continue
            target = APP_DIR / rel
            if target.exists():
                shutil.copy2(target, backup / rel)
            tmp = APP_DIR / (rel + ".new")
            tmp.write_bytes(z.read(n))
            os.replace(tmp, target)
            updated.append(rel)
    if "app.py" not in updated:
        raise RuntimeError("Не удалось обновить app.py.")

    new_req = (APP_DIR / "requirements.txt").read_text(encoding="utf-8") if (APP_DIR / "requirements.txt").exists() else ""
    if new_req != old_req:
        log("Список библиотек изменился, обновляю…")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        p = subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(APP_DIR / "requirements.txt")],
                           capture_output=True, text=True, creationflags=flags, timeout=1800)
        if p.returncode != 0:
            tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-5:])
            raise RuntimeError("Файлы обновлены, но библиотеки не поставились:\n" + tail)
    return updated


def restart_script(extra_args=()):
    """Текст bat-файла перезапуска: ждёт, пока старая копия полностью выйдет, затем запускает новую."""
    args = " ".join((["--subtitle"] if FROZEN else []) + list(extra_args))      # в Super Translation модуль запускается ключом --subtitle
    if FROZEN:
        exe = Path(sys.executable)
        start = f'start "" "{exe}" {args}'
        wait = f"""set N=0
:wait
tasklist /FI "IMAGENAME eq {exe.name}" 2>nul | find /I "{exe.name}" >nul
if errorlevel 1 goto go
set /a N+=1
if %N% GEQ 20 goto go
ping -n 2 127.0.0.1 >nul
goto wait
:go
ping -n 2 127.0.0.1 >nul
"""
    else:
        exe = Path(sys.executable)
        py = exe.with_name("pythonw.exe")
        py = py if py.exists() else exe
        start = f'start "" "{py}" "{APP_DIR / "app.py"}" {args}'
        wait = "ping -n 7 127.0.0.1 >nul\n"
    return f"""@echo off
set LOG=%TEMP%\\subvoice_restart.log
echo restart %date% %time% > "%LOG%"
{wait}echo starting >> "%LOG%"
{start}
"""


def restart_app(extra_args=()):
    """Запускает новую копию программы после выхода текущей (пока она держит блокировку одного экземпляра)."""
    bat = temp_file(".bat")
    Path(bat).write_text(restart_script(extra_args), encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_installer(path, silent=False):
    """silent=True: тихая установка. Отдельный скрипт ждёт выхода программы, ставит новую версию и сам её запускает."""
    if not silent:
        os.startfile(str(path))
        return
    cur = str(Path(sys.executable)) if FROZEN else ""
    marker = os.path.join(os.environ.get("APPDATA", tempfile.gettempdir()), "SubtitleVoice", "update_failed.txt")
    script = f"""@echo off
chcp 65001 >nul
set LOG=%TEMP%\\subvoice_update.log
echo update started %date% %time% > "%LOG%"
ping -n 3 127.0.0.1 >nul
"{path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS /LOG="%TEMP%\\subvoice_setup.log"
set RC=%errorlevel%
echo setup exit code %RC% >> "%LOG%"
if not "%RC%"=="0" (
  echo %RC%> "{marker}"
  if exist "{cur}" start "" "{cur}"
  exit /b 1
)
set "EXE=%LOCALAPPDATA%\\Programs\\SubtitleVoice\\SubtitleVoice.exe"
if not exist "%EXE%" set "EXE={cur}"
echo starting %EXE% >> "%LOG%"
start "" "%EXE%"
"""
    bat = temp_file(".bat")
    Path(bat).write_text(script, encoding="utf-8")
    # CREATE_NO_WINDOW (без DETACHED_PROCESS): иначе каждая внутренняя команда открывает своё чёрное окно
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["cmd", "/c", bat], creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def temp_file(suffix):
    fd, p = tempfile.mkstemp(prefix="subvoice_upd_", suffix=suffix)
    os.close(fd)
    return p
