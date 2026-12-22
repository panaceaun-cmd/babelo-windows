"""Встроенное распознавание текста Tesseract: работает офлайн для языков, которых нет в распознавании Windows
(например, испанский). Папка tesseract (tesseract.exe + tessdata) кладётся в программу при сборке."""
import csv
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TESS = {"en": "eng", "es": "spa", "ru": "rus", "uk": "ukr", "de": "deu", "fr": "fra", "it": "ita", "pt": "por",
        "pl": "pol", "nl": "nld", "tr": "tur", "cs": "ces", "ca": "cat", "ro": "ron", "sv": "swe", "fi": "fin",
        "hu": "hun", "bg": "bul", "el": "ell", "hr": "hrv"}
LAST = {"rc": None, "err": "", "out": ""}
MIN_CONF = 35          # слова с меньшей уверенностью считаем мусором


def _dir():
    for base in (Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "_MEIPASS", None) else None,
                 Path(sys.executable).parent, Path(__file__).resolve().parent):
        if base is None:
            continue
        for sub in (base / "tesseract", base / "_internal" / "tesseract"):
            if (sub / "tesseract.exe").exists():
                return sub
    return None


def user_data_dir():
    from sv.config import DATA_DIR
    return Path(DATA_DIR) / "tessdata"


def tessdata_for(code):
    """Папка, где лежит языковой файл (встроенный или докачанный пользователем), или None."""
    d = _dir()
    lang = TESS.get(code)
    if not (d and lang):
        return None
    for folder in (d / "tessdata", user_data_dir()):
        if (folder / f"{lang}.traineddata").exists():
            return folder
    return None


def available(code):
    return tessdata_for(code) is not None


def download(code, progress=None):
    """Докачивает языковой файл Tesseract (около 1-5 МБ) в папку программы. Возвращает (ok, сообщение)."""
    import urllib.request
    lang = TESS.get(code)
    if not lang:
        return False, "Для этого языка встроенного распознавания нет."
    dest = user_data_dir()
    dest.mkdir(parents=True, exist_ok=True)
    url = f"https://github.com/tesseract-ocr/tessdata_fast/raw/main/{lang}.traineddata"
    try:                                       # сначала собственная копия, потом оригинал
        from sv import mirror
        url = mirror.pick([mirror.asset_url("tesseract-ocr/tessdata_fast", f"{lang}.traineddata"), url])
    except Exception:
        pass
    tmp = dest / f"{lang}.traineddata.part"
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "SubtitleVoice"}), timeout=30) as r:
            total = int(r.headers.get("Content-Length") or 0)
            done = 0
            with open(tmp, "wb") as f:
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    f.write(chunk)
                    done += len(chunk)
                    if progress and total:
                        progress(min(99, done * 100 // total))
        if tmp.stat().st_size < 100000:
            raise RuntimeError("файл слишком маленький")
        tmp.replace(dest / f"{lang}.traineddata")
        return True, f"Распознавание «{lang}» скачано."
    except Exception as e:
        try:
            tmp.unlink()
        except OSError:
            pass
        return False, f"Не удалось скачать распознавание «{lang}»: {e}"


class TessEngine:
    def __init__(self, code):
        self.code = code
        self.dir = _dir()
        self.lang = TESS[code]
        self.data = tessdata_for(code) or (self.dir / "tessdata")

    def recognize(self, img):
        """img: PIL-картинка (после подготовки). Возвращает (текст, рамка (x, y, w, h) или None)."""
        fd, path = tempfile.mkstemp(prefix="subvoice_ocr_", suffix=".png")
        os.close(fd)
        try:
            img.convert("L").save(path)
            psm = "3" if img.height > 900 else "6"
            cmd = [str(self.dir / "tesseract.exe"), path, "stdout", "-l", self.lang, "--tessdata-dir",
                   str(self.data), "--psm", psm, "-c", "tessedit_create_tsv=1"]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            r = subprocess.run(cmd, capture_output=True, creationflags=flags, timeout=25)
            out = r.stdout.decode("utf-8", errors="replace")
            LAST.update(rc=r.returncode, err=r.stderr.decode("utf-8", errors="replace")[:300], out=out[:300])
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        lines, order = {}, []
        x0 = y0 = 10 ** 9
        x1 = y1 = -1
        for row in csv.reader(io.StringIO(out), delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(row) < 12 or row[0] == "level" or row[0] != "5":
                continue
            try:
                conf = float(row[10])
                x, y, w, h = (int(row[i]) for i in (6, 7, 8, 9))
            except ValueError:
                continue
            word = row[11].strip()
            if not word or conf < MIN_CONF:
                continue
            key = (row[2], row[3], row[4])
            if key not in lines:
                lines[key] = []
                order.append(key)
            lines[key].append(word)
            x0, y0, x1, y1 = min(x0, x), min(y0, y), max(x1, x + w), max(y1, y + h)
        text = "\n".join(" ".join(lines[k]) for k in order)
        return text, ((x0, y0, x1 - x0, y1 - y0) if x1 >= 0 else None)
