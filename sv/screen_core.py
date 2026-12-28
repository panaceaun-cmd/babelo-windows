#!/usr/bin/env python3
"""
ScreenTranslator inside Super Translation Panacea (the 4th direction).
This is the Screen Translate program embedded into the common base: it runs as a separate
process of the same .exe (`--screen`), so its hotkeys, DPI mode and overlay windows never
disturb the other directions. F10 (menu key of the main program) returns to the 4-program menu.

Original description (Russian):
Переводчик экрана (Panacea Universal).

F9 — перевести весь экран (все мониторы) один раз: снимок, на котором оригинальный текст
стёрт и на его месте написан перевод. Закрыть: Esc, щелчок мышью или снова F9.
Пробел — показать оригинал / перевод.

F8 — живой перевод: программа постоянно читает экран и прямо поверх видео, игры или
любой программы закрывает надписи их переводом. Мышь и клавиатура при этом работают как
обычно — слой с переводом пропускает щелчки насквозь. F8 ещё раз — выключить.

Текст распознаётся встроенным в Windows распознаванием (Windows.Media.Ocr),
переводится через Google Translate.

Запуск:  python screen_translate.py
"""
import argparse
import asyncio
import concurrent.futures
import contextlib
import ctypes
import faulthandler
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

if sys.platform == "win32":
    import ctypes.wintypes


def set_dpi_aware():
    """Physical pixels everywhere: screenshot, OCR and overlay must agree. Called by main() only,
    so that importing this module (tests) never changes the DPI mode of the host program."""
    if sys.platform == "win32":
        with contextlib.suppress(Exception):
            ctypes.windll.shcore.SetProcessDpiAwareness(2)

APP_DIR = Path.home() / ".screentranslate"
CONFIG_PATH = APP_DIR / "config.json"

VK_SNAPSHOT, SNAPSHOT_KEY = 0x78, "F9"   # Windows virtual-key codes
VK_LIVE, LIVE_KEY = 0x77, "F8"
GOOGLE_CODES = {"he": "iw"}     # interface code -> Google Translate code, where they differ
GOOGLE_URL = "https://translate.googleapis.com/translate_a/single"
GOOGLE_CHUNK_CHARS = 1500   # max source characters per request (keeps the URL short)
MIN_FONT = 9                # never draw translated text smaller than this (px)
SUPPRESS_HOTKEYS = True     # stop F8/F9 from also reaching the active window
LIVE_INTERVAL = 0.6         # seconds between two live cycles when changes cannot be watched cheaply
LIVE_WATCH = 0.12           # how often the screen is checked for changes in live mode
LIVE_REFRESH = 5.0          # translate again at least this often even if nothing seems to change
KEY_COLOR = (1, 2, 3)       # fully transparent colour of the live overlay
KEY_HEX = "#010203"


def resource_path(name):
    """File next to the program, also when packed by PyInstaller (sys._MEIPASS)."""
    base = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent / "assets")
    return base / name


LOGO_PNG = resource_path("st_logo.png")
APP_NAME = "ScreenTranslator"      # the program's name, the same in every language


def load_config():
    try:
        return json.loads(CONFIG_PATH.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    with contextlib.suppress(OSError):
        APP_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False), "utf-8")


# ---------------------------------------------------------------- data model
@dataclass
class Line:
    """One recognized line (or a piece of a line split at a wide gap), in image pixels."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    words: list = field(default_factory=list)   # [(word, x0, y0, x1, y1)] for selecting with the mouse
    icon_left: float = None                      # an icon was glued to the first word: where it began

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def h(self):
        return max(1.0, self.y1 - self.y0)


@dataclass
class Block:
    """A paragraph: neighbouring lines that are translated together and redrawn together."""
    lines: list = field(default_factory=list)

    @property
    def x0(self):
        return min(l.x0 for l in self.lines)

    @property
    def y0(self):
        return min(l.y0 for l in self.lines)

    @property
    def x1(self):
        return max(l.x1 for l in self.lines)

    @property
    def y1(self):
        return max(l.y1 for l in self.lines)

    @property
    def line_h(self):
        return sum(l.h for l in self.lines) / len(self.lines)

    @property
    def text(self):
        return join_words(l.text for l in self.lines)


CJK_RE = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def join_words(parts):
    """Join text pieces with spaces, except between CJK characters (they use no spaces)."""
    out = ""
    for part in parts:
        part = part.strip()
        if not part:
            continue
        if out and not (CJK_RE.match(out[-1]) and CJK_RE.match(part[0])):
            out += " "
        out += part
    return out


# ---------------------------------------------------------------- OCR (Windows built-in)
_ocr_pool = concurrent.futures.ThreadPoolExecutor(max_workers=1)  # winrt objects stay on one thread


def _winrt_modules():
    import winrt.windows.globalization as glob
    import winrt.windows.graphics.imaging as imaging
    import winrt.windows.media.ocr as ocr
    import winrt.windows.storage.streams as streams
    return ocr, glob, imaging, streams


def ocr_available_languages():
    """[(tag, display name)] of OCR languages installed in Windows. Raises if OCR is unavailable."""
    def work():
        ocr, *_ = _winrt_modules()
        return [(lang.language_tag, lang.display_name) for lang in ocr.OcrEngine.available_recognizer_languages]
    return _ocr_pool.submit(work).result()


# ---- which recognizers to run: one per alphabet, so several languages are read at once
def script_of_tag(tag):
    """Alphabet of a Windows OCR language tag."""
    t = (tag or "").lower()
    base = t.split("-")[0]
    if base in ("ru", "uk", "be", "bg", "kk", "mk") or t.startswith("sr-cyrl"):
        return "cyrillic"
    if base == "el":
        return "greek"
    if base in ("ar", "fa", "ur"):
        return "arabic"
    if base == "he":
        return "hebrew"
    if base == "ko":
        return "hangul"
    if base == "ja":
        return "kana"
    if base == "zh":
        return "han-hant" if ("hant" in t or t.endswith(("-tw", "-hk", "-mo"))) else "han"
    return "latin"


SCRIPT_ORDER = ("latin", "cyrillic", "greek", "arabic", "hebrew", "hangul", "han", "han-hant", "kana")
TAG_PREFERENCE = ("en", "ru", "es", "de", "fr", "pt", "it", "pl", "uk")


def choose_ocr_languages(tags):
    """From the installed recognizers picks one per alphabet (Latin first, English preferred),
    so mixed screens — Latin, Cyrillic, Chinese… — are all read."""
    chosen = {}
    def rank(tag):
        base = tag.lower().split("-")[0]
        return TAG_PREFERENCE.index(base) if base in TAG_PREFERENCE else len(TAG_PREFERENCE)
    for tag in sorted(tags, key=rank):
        chosen.setdefault(script_of_tag(tag), tag)
    return [chosen[s] for s in SCRIPT_ORDER if s in chosen]


def char_script(ch):
    o = ord(ch)
    if not ch.isalpha():
        return None
    if o < 0x250 or 0x1E00 <= o < 0x1F00:
        return "latin"
    if 0x370 <= o < 0x400 or 0x1F00 <= o < 0x2000:
        return "greek"
    if 0x400 <= o < 0x530:
        return "cyrillic"
    if 0x590 <= o < 0x600:
        return "hebrew"
    if 0x600 <= o < 0x780 or 0xFB50 <= o < 0xFE00 or 0xFE70 <= o < 0xFF00:
        return "arabic"
    if 0x3040 <= o < 0x3100 or 0x31F0 <= o < 0x3200 or 0xFF66 <= o < 0xFFA0:
        return "kana"
    if 0x3400 <= o < 0xA000 or 0xF900 <= o < 0xFB00:
        return "han"
    if 0xAC00 <= o < 0xD7B0 or 0x1100 <= o < 0x1200 or 0x3130 <= o < 0x3190:
        return "hangul"
    return "other"


ENGINE_SCRIPTS = {"latin": {"latin"}, "cyrillic": {"cyrillic"}, "greek": {"greek"}, "arabic": {"arabic"},
                  "hebrew": {"hebrew"}, "hangul": {"hangul"}, "han": {"han"}, "han-hant": {"han"},
                  "kana": {"kana", "han"}}


def own_script_share(text, engine_script):
    letters = [c for c in text if c.isalpha()]
    if not letters:
        return 0.0
    own = ENGINE_SCRIPTS.get(engine_script, {engine_script})
    return sum(1 for c in letters if char_script(c) in own) / len(letters)


def _overlap(a, b):
    w = min(a.x1, b.x1) - max(a.x0, b.x0)
    h = min(a.y1, b.y1) - max(a.y0, b.y0)
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / max(1.0, min(a.w * a.h, b.w * b.h))


def merge_ocr(results):
    """results: [(engine alphabet, [Line])] in SCRIPT_ORDER. A recognizer for another alphabet
    replaces what the earlier ones read in the same place only if it really saw its own letters
    there (a Cyrillic recognizer returning Cyrillic means the text is Cyrillic; on Latin text it
    returns Latin and the Latin result stays)."""
    merged = []                                     # [(engine alphabet, Line)]
    for script, lines in results:
        for line in lines:
            if not line.text.strip():
                continue
            hits = [i for i, (_, old) in enumerate(merged) if _overlap(line, old) > 0.4]
            if not hits:
                merged.append((script, line))
                continue
            share = own_script_share(line.text, script)
            replace = script != "latin" and share >= 0.6
            if replace and script == "kana":        # Japanese recognizer: only if it found kana
                replace = any(char_script(c) == "kana" for c in line.text)
            if replace:
                for i in sorted(hits, reverse=True):
                    merged.pop(i)
                merged.append((script, line))
    return [line for _, line in merged]


_engines = {}


def ocr_image(img, lang_tags):
    """Recognize text on a PIL image with every recognizer in lang_tags (or the user's
    profile languages if empty). Returns a list of Line (split at wide gaps)."""
    if isinstance(lang_tags, str):
        lang_tags = [lang_tags]

    def work():
        ocr, glob, imaging, streams = _winrt_modules()
        engines = []
        for tag in lang_tags or ():
            if tag not in _engines:
                _engines[tag] = ocr.OcrEngine.try_create_from_language(glob.Language(tag))
            if _engines[tag] is not None:
                engines.append((script_of_tag(tag), _engines[tag]))
        if not engines:
            if "" not in _engines:
                _engines[""] = ocr.OcrEngine.try_create_from_user_profile_languages()
            if _engines[""] is not None:
                engines.append(("latin", _engines[""]))
        if not engines:
            raise RuntimeError("Windows has no text recognition languages installed")

        limit = int(ocr.OcrEngine.max_image_dimension) or 10000

        def recognize(pic, zoom):
            """One pass over the picture (zoom = how many times it was enlarged); all languages at once."""
            src = pic.convert("RGB")
            scale = zoom
            if max(src.size) > limit:
                scale = zoom * limit / max(src.size)
                src = src.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))), Image.Resampling.LANCZOS)
            r, g, b = src.split()
            bgra = Image.merge("RGBA", (b, g, r, Image.new("L", src.size, 255))).tobytes()
            writer = streams.DataWriter()
            writer.write_bytes(bgra)
            bitmap = imaging.SoftwareBitmap.create_copy_from_buffer(
                writer.detach_buffer(), imaging.BitmapPixelFormat.BGRA8, src.width, src.height)

            async def run_all():
                return await asyncio.gather(*(engine.recognize_async(bitmap) for _s, engine in engines))

            out = []
            for (script, _e), result in zip(engines, asyncio.run(run_all())):
                lines = []
                for ocr_line in result.lines:
                    words = []
                    for word in ocr_line.words:
                        rc = word.bounding_rect
                        words.append((word.text, rc.x / scale, rc.y / scale,
                                      (rc.x + rc.width) / scale, (rc.y + rc.height) / scale))
                    lines.extend(split_line(words))
                out.append((script, lines))
            return out

        results = recognize(img, 1.0)
        base_lines = [ln for _s, lns in results for ln in lns]
        zoom = small_text_zoom(base_lines)
        if zoom > 1.0:        # small print: the recognizer reads it far better when the picture is enlarged
            def extra_pass(zm, contrast):
                big = img.convert("RGB").resize((int(img.width * zm), int(img.height * zm)), Image.Resampling.LANCZOS)
                if contrast:
                    from PIL import ImageOps
                    big = ImageOps.autocontrast(big, cutoff=1)
                return recognize(enhance_for_ocr(big), zm)
            passes = [(zoom, False)]
            tiny = small_text_zoom(base_lines, strict=True)
            if tiny > zoom:                       # very small text: one more pass with a larger zoom and contrast
                passes.append((tiny, True))
            for zm, contrast in passes:
                try:
                    results = union_ocr(results, extra_pass(zm, contrast))
                except Exception:  # noqa: BLE001
                    pass
        return merge_ocr(results)

    with contextlib.suppress(Exception):
        import winrt  # one-time COM apartment init; harmless if the runtime already did it
        winrt.init_apartment(winrt.MTA)
    return _ocr_pool.submit(work).result()


SMALL_TEXT_PX = 20        # lines lower than this are read again from an enlarged picture


def small_text_zoom(lines, strict=False):
    """How much to enlarge the picture so the SMALL lines become about 24 px high (1.0 — leave as is).
    Looks at the smaller quarter of lines, not at the median: tiny captions next to big headings are enlarged too."""
    heights = sorted(ln.h for ln in lines if ln.text.strip())
    if len(heights) < 3:
        return 1.0
    low = heights[max(0, len(heights) // 4)]
    if low >= SMALL_TEXT_PX:
        return 1.0
    zoom = 24.0 / max(4.0, low)
    if strict:
        return max(1.5, min(4.0, round(zoom * 1.4 * 2) / 2))
    return max(1.5, min(4.0, round(zoom * 2) / 2))


def union_ocr(first, second):
    """Combines two reading passes (per recognizer): keeps everything the first pass read and adds
    lines the second pass found in places where the first found nothing; where both read the same
    place, the fuller text wins."""
    out = []
    for (script, old), (_s2, new) in zip(first, second):
        merged = list(old)
        for ln in new:
            if not ln.text.strip():
                continue
            hits = [i for i, o in enumerate(merged) if _overlap(ln, o) > 0.4]
            if not hits:
                merged.append(ln)
                continue
            old_len = sum(len(merged[i].text) for i in hits)
            if len(ln.text) > 1.12 * old_len and sum(ch.isalpha() for ch in ln.text) >= 0.6 * len(ln.text):
                for i in sorted(hits, reverse=True):
                    merged.pop(i)
                merged.append(ln)
        out.append((script, merged))
    return out


def enhance_for_ocr(pic):
    """Slight sharpening after enlarging: thin strokes of small letters stay separate."""
    from PIL import ImageFilter
    return pic.filter(ImageFilter.UnsharpMask(radius=1.2, percent=70, threshold=2))


ICON_CHARS = "=≡☰|•·›»>*"


def split_line(words):
    """words: [(text, x0, y0, x1, y1)] of one OCR line. Splits it where the horizontal gap
    is much wider than a space (table columns, menu items) so each piece is redrawn in place."""
    pieces, current = [], []
    for word in sorted(words, key=lambda w: w[1]):
        if current:
            prev = current[-1]
            height = max(1.0, max(w[4] for w in current) - min(w[2] for w in current))
            if word[1] - prev[3] > 1.0 * height:
                pieces.append(current)
                current = []
        current.append(word)
    if current:
        pieces.append(current)
    # icons read as text — ≡ menu, | separators, • bullets, › arrows — are not words: they stay
    # untouched on the screen (a lone symbol inside a phrase, like "&", is kept)
    def is_symbol(w):
        return not any(ch.isalnum() for ch in w[0])
    trimmed, glued = [], []
    for p in pieces:
        while p and is_symbol(p[0]):
            p = p[1:]
        icon_start = None
        if p and p[0][0][:1] in ICON_CHARS and len(p[0][0]) > 1 and p[0][0][1:2].isalnum():
            text, x0, y0, x1, y1 = p[0]          # "=all", "≡All": the icon glued to the word
            cut = len(text) - len(text.lstrip(ICON_CHARS))
            icon_start = x0                      # the exact edge is found later on the picture
            p = [(text[cut:], x0 + (x1 - x0) * cut / len(text), y0, x1, y1)] + list(p[1:])
        while p and is_symbol(p[-1]):
            p = p[:-1]
        if p:
            trimmed.append(p)
            glued.append(icon_start)
    icon_starts = {id(p): starts for p, starts in zip(trimmed, glued)}
    out = []
    for p in trimmed:
        start = icon_starts.get(id(p))
        p = [(fix_ocr_text(w[0]),) + tuple(w[1:]) for w in p]
        out.append(Line(join_words(w[0] for w in p), min(w[1] for w in p), min(w[2] for w in p),
                        max(w[3] for w in p), max(w[4] for w in p), [tuple(w) for w in p], start))
    return out


# ---------------------------------------------------------------- grouping lines into paragraphs
def dominant_script(text):
    counts = {}
    for ch in text:
        sc = char_script(ch)
        if sc:
            counts[sc] = counts.get(sc, 0) + 1
    if not counts:
        return None
    if "kana" in counts:                 # Japanese mixes kana and kanji
        return "kana"
    return max(counts, key=counts.get)


def continues(block, line):
    """Is `line` the next line of the same sentence/paragraph, not a separate item
    (a list entry, a menu item, a line in another language)?"""
    prev = block.lines[-1]
    sp, sn = dominant_script(prev.text), dominant_script(line.text)
    if sp and sn and sp != sn and not ({sp, sn} <= {"han", "kana"}):
        return False                     # another alphabet — another language
    first = next((ch for ch in line.text if ch.isalnum()), "")
    if first and first.islower():
        return True                      # a sentence goes on
    words = prev.text.split()
    last = words[-1] if words else ""
    if last.endswith("-") or (prev.h >= 24 and last.isalpha() and last.islower() and len(last) <= 3):
        return True                      # a heading "Deals on / Amazon Devices" cannot end with "on"
    if prev.text.rstrip().endswith((".", "!", "?", ":", "。", "！", "？", "：")):
        return False                     # the previous sentence has ended
    widest = max(max(l.w for l in block.lines), line.w)
    return prev.w >= 0.75 * widest       # the previous line was wrapped at the edge


def line_font_size(line):
    """Font size of an OCR line estimated from how tall its letters are."""
    if getattr(line, "_size", None) is None:
        line._size = original_font_size(Block([line]), find_font_path())
    return line._size


def group_blocks(lines):
    """Lines that sit one under another, with similar height and alignment, become one
    paragraph — so a sentence broken across lines is translated as a whole."""
    blocks = []
    for line in sorted(lines, key=lambda l: (round(l.y0), l.x0)):
        best, best_gap = None, None
        for block in blocks:
            last = block.lines[-1]
            if not 0.7 <= line.h / last.h <= 1.45:
                continue
            # the same font size (a box height alone is misleading: "Shop" has a tail, "Devices" not)
            if not 0.8 <= line_font_size(line) / line_font_size(last) <= 1.25:
                continue
            gap = line.y0 - last.y1
            if gap < -0.35 * last.h or gap > 1.35 * min(line.h, last.h):   # web pages use wide line spacing
                continue
            left_aligned = abs(line.x0 - last.x0) <= 1.2 * last.h
            overlap = min(line.x1, block.x1) - max(line.x0, block.x0)
            if not left_aligned and overlap < 0.6 * min(line.w, block.x1 - block.x0):
                continue
            if not continues(block, line):
                continue
            if best is None or gap < best_gap:
                best, best_gap = block, gap
        if best is None:
            blocks.append(Block([line]))
        else:
            best.lines.append(line)
    return blocks


def needs_translation(text):
    t = text.strip()
    if EMAIL_RE.fullmatch(t) or URL_RE.fullmatch(t):
        return False                       # an address or a logo like "amazon.es" stays as it is
    return any(ch.isalpha() for ch in text)


def fix_ocr_text(word):
    """Common recognition mistakes that spoil translation: "AII" (capital i) for "All",
    "WiII" for "Will", "600/0" for "60%"."""
    if (len(word) >= 3 and word[0].isupper() and word[0] != "I" and "I" in word[1:]
            and word[1:].replace("I", "").islower() | (word[1:].replace("I", "") == "")
            and all(c == "I" or not c.isupper() for c in word[1:])):
        word = word[0] + word[1:].replace("I", "l")
    return re.sub(r"(?<=\d)0/0(?!\d)", "%", word)


# ---------------------------------------------------------------- Google Translate
def _google_request(text, target, opener=None):
    params = urllib.parse.urlencode({"client": "gtx", "sl": "auto", "tl": GOOGLE_CODES.get(target, target),
                                     "dt": "t", "q": text})
    req = urllib.request.Request(f"{GOOGLE_URL}?{params}", headers={"User-Agent": "Mozilla/5.0"})
    with (opener or urllib.request.urlopen)(req, timeout=15) as resp:
        return parse_google_response(resp.read().decode("utf-8"))


def parse_google_response(body):
    """Google's answer is [[["перевод","original",...], ...], null, "en", ...]."""
    data = json.loads(body)
    segments = data[0] or []
    return "".join(seg[0] for seg in segments if seg and isinstance(seg[0], str))


def same_text(a, b):
    """True if two strings differ only in case, spaces and punctuation."""
    norm = lambda t: "".join(ch for ch in (t or "").casefold() if ch.isalnum())  # noqa: E731
    return norm(a) == norm(b)


RECHECK_LIMIT = 40   # max single-paragraph requests per call (the rest is checked on the next call)


def translate_texts(texts, target, request=_google_request, recheck_limit=RECHECK_LIMIT):
    """Translates a list of paragraphs into `target`. Returns a list of the same length:
    a translation, the original text (already in the target language — leave it as is),
    or None (not checked yet; asked again next time).

    Paragraphs go in batches separated by newlines. Google detects ONE source language per
    request, so in a mixed batch (say Polish + Ukrainian, or mostly your own language with a few
    foreign lines) some paragraphs come back unchanged. Those are re-sent one by one: then each
    gets its own language detection, and what is really in the target language stays as is."""
    results = [None] * len(texts)
    batches, current, size = [], [], 0
    for i, text in enumerate(texts):
        if current and size + len(text) > GOOGLE_CHUNK_CHARS:
            batches.append(current)
            current, size = [], 0
        current.append(i)
        size += len(text) + 1
    if current:
        batches.append(current)

    alone = set()      # paragraphs that already had a request of their own

    def do_batch(idx):
        if len(idx) == 1:
            alone.add(idx[0])
            return [(idx[0], request(texts[idx[0]], target))]
        joined = "\n".join(texts[i] for i in idx)
        out = request(joined, target).strip("\n").split("\n")
        if len(out) == len(idx):
            return list(zip(idx, out))
        alone.update(idx)
        return [(i, request(texts[i], target).replace("\n", " ")) for i in idx]

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for pairs in pool.map(do_batch, batches):
            for i, out in pairs:
                results[i] = out.strip()

    suspects = [i for i, t in enumerate(texts)
                if i not in alone and results[i] is not None and same_text(results[i], t)
                and sum(ch.isalpha() for ch in t) >= 2]
    for i in suspects[recheck_limit:]:
        results[i] = None                       # undecided: will be asked again next time
    recheck = suspects[:recheck_limit]
    if recheck:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            for i, out in zip(recheck, pool.map(lambda k: request(texts[k], target), recheck)):
                results[i] = out.strip().replace("\n", " ")
    return results


# ---------------------------------------------------------------- built-in translator: no internet, no limits
# M2M-100 418M (Facebook AI, MIT licence), converted for CTranslate2 with 8-bit weights. One model
# translates directly between 100 languages on the processor, as often as wanted. It and the
# libraries it needs are downloaded once — by the installer, or later from the program — into
# %LOCALAPPDATA%\ScreenTranslate\offline, so the installer itself stays small.
OFFLINE_DIR = (Path(os.environ["LOCALAPPDATA"]) / "ScreenTranslate" if os.environ.get("LOCALAPPDATA")
               else APP_DIR) / "offline"
MODEL_DIR = OFFLINE_DIR / "m2m100_418M"
MODEL_URL = "https://huggingface.co/jncraton/m2m100_418M-ct2-int8/resolve/7c1b2620a4e58dacecbd8bf89cfd6da7eb9eb7b0/"
MODEL_FILES = (  # (name, size in bytes, sha256 or None)
    ("model.bin", 490667713, "d6703dd9f920ff896e45c3d97b490761bed5944937b90bbe6a7245f5652542d4"),
    ("sentencepiece.bpe.model", 2423393, "d8f7c76ed2a5e0822be39f0a4f95a55eb19c78f4593ce609e2edbc2aea4d380a"),
    ("shared_vocabulary.json", 2796509, None),
    ("config.json", 189, None),
)
LIB_DIR = OFFLINE_DIR / f"lib-py{sys.version_info.major}{sys.version_info.minor}"
LIBS_MANIFEST = resource_path("offline_libs.json")   # made by build.ps1: the wheels for this Python
M2M_LANGS = set(
    "af am ar ast az ba be bg bn br bs ca ceb cs cy da de el en es et fa ff fi fr fy ga gd gl gu ha he "
    "hi hr ht hu hy id ig ilo is it ja jv ka kk km kn ko lb lg ln lo lt lv mg mk ml mn mr ms my ne nl no "
    "ns oc or pa pl ps pt ro ru sd si sk sl so sq sr ss su sv sw ta th tl tn tr uk ur uz vi wo xh yi yo "
    "zh zu".split())
LANGID_ALIASES = {"nb": "no", "nn": "no", "yue": "zh", "wuu": "zh", "uzs": "uz", "nso": "ns"}
LANG_SCRIPTS = {  # languages not written in Latin letters; all others count as Latin
    **dict.fromkeys("ru uk be bg sr mk kk mn ba ky tg tt".split(), "cyrillic"),
    "el": "greek", "he": "hebrew", "yi": "hebrew", "ja": "kana", "zh": "han", "ko": "hangul",
    **dict.fromkeys("ar fa ur ps sd ug".split(), "arabic"),
    **dict.fromkeys("th hy ka hi bn mr ne gu pa ta te kn ml si km lo my am or as".split(), "other"),
}
SHORT_BONUS, LONG_BONUS = 10.0, 5.0     # how much the language of the rest of the screen is preferred
OFFLINE_SENTENCE_RE = re.compile(r"(?<=[.!?。！？])\s+(?=\S)")


class OfflineUnavailable(RuntimeError):
    """The built-in translator is not downloaded (or could not be loaded)."""


def m2m_code(lang):
    """Program language code -> M2M-100 code."""
    code = lang.split("-")[0].lower()
    return code if code in M2M_LANGS else "en"


def offline_wheels():
    """[{"name", "file", "url", "sha256", "size"}] of the libraries for this Python, or []."""
    with contextlib.suppress(OSError, ValueError):
        data = json.loads(Path(LIBS_MANIFEST).read_text("utf-8"))
        if data.get("python") == f"{sys.version_info.major}.{sys.version_info.minor}":
            return data.get("wheels", [])
    return []


def offline_libs_needed():
    """The libraries come from the download only in the installed program; when run as a
    script, they are the ones installed with pip."""
    return False      # in Super Translation Panacea ctranslate2 / sentencepiece / py3langid are bundled


def own_offline_installed():
    try:
        for name, size, _ in MODEL_FILES:
            if (MODEL_DIR / name).stat().st_size != size:
                return False
    except OSError:
        return False
    if offline_libs_needed():
        wheels = offline_wheels()
        try:
            done = json.loads((LIB_DIR / "installed.json").read_text("utf-8"))
        except (OSError, ValueError):
            return False
        return bool(wheels) and sorted(done) == sorted(w["file"] for w in wheels)
    return True


def offline_download_size():
    return sum(size for _, size, _ in MODEL_FILES) + sum(w.get("size") or 0 for w in offline_wheels())


class DownloadCancelled(Exception):
    pass


def file_sha256(path):
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def download_file(url, dest, size=None, sha256=None, progress=None, stop=None, opener=None, attempts=4):
    """Downloads `url` into `dest`; a broken download continues where it stopped. Checks the size
    and the checksum. progress(n): n more bytes are done."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (size is None or dest.stat().st_size == size) and (not sha256 or file_sha256(dest) == sha256):
        if progress:
            progress(dest.stat().st_size)                # already downloaded earlier
        return dest
    part = dest.with_name(dest.name + ".part")
    for attempt in range(attempts):
        have = part.stat().st_size if part.exists() else 0
        if size is not None and have > size:
            part.unlink()
            have = 0
        reported = 0
        try:
            if size is None or have < size:
                headers = {"User-Agent": "ScreenTranslate"}
                if have:
                    headers["Range"] = f"bytes={have}-"
                req = urllib.request.Request(url, headers=headers)
                with (opener or urllib.request.urlopen)(req, timeout=60) as resp:
                    if have and getattr(resp, "status", 200) != 206:
                        have = 0                         # the server sends the whole file again
                    if progress and have:
                        progress(have)
                        reported = have
                    with open(part, "ab" if have else "wb") as f:
                        while True:
                            if stop and stop():
                                raise DownloadCancelled()
                            chunk = resp.read(1 << 20)
                            if not chunk:
                                break
                            f.write(chunk)
                            reported += len(chunk)
                            if progress:
                                progress(len(chunk))
            elif progress:
                progress(have)
                reported = have
            got = part.stat().st_size
            if size is not None and got < size:
                raise OSError(f"connection broken: {dest.name}")     # continue from here next time
            if (size is not None and got != size) or (sha256 and file_sha256(part) != sha256):
                part.unlink()
                raise OSError(f"damaged download: {dest.name}")
            os.replace(part, dest)
            return dest
        except DownloadCancelled:
            raise
        except Exception:  # noqa: BLE001 — try again, continuing the part already downloaded
            if progress and reported:
                progress(-reported)
            if attempt == attempts - 1:
                raise
            time.sleep(2 + 3 * attempt)
    return dest


def install_offline(progress=None, stop=None, opener=None):
    """Downloads the model and (for the installed program) the libraries. progress(done, total)
    in bytes. Safe to run again: what is already there is kept."""
    wheels = offline_wheels() if offline_libs_needed() else []
    if offline_libs_needed() and not wheels:
        raise OfflineUnavailable("offline_libs.json is missing for this Python version")
    total = offline_download_size() or 1
    state = {"done": 0}

    def step(n):
        state["done"] += n
        if progress:
            progress(max(0, state["done"]), total)

    for name, size, sha in MODEL_FILES:
        url = MODEL_URL + name
        with contextlib.suppress(Exception):          # own copy first, original second
            from sv import mirror
            url = mirror.pick([mirror.asset_url("jncraton/m2m100_418M-ct2-int8", name), url])
        download_file(url, MODEL_DIR / name, size, sha, step, stop, opener)
    if wheels:
        import shutil
        import zipfile
        tmp = OFFLINE_DIR / "wheels"
        new_lib = LIB_DIR.with_name(LIB_DIR.name + ".new")
        shutil.rmtree(new_lib, ignore_errors=True)
        for w in wheels:
            path = download_file(w["url"], tmp / w["file"], w.get("size"), w.get("sha256"), step, stop, opener)
            with zipfile.ZipFile(path) as z:
                z.extractall(new_lib)
        (new_lib / "installed.json").write_text(json.dumps([w["file"] for w in wheels]), "utf-8")
        shutil.rmtree(LIB_DIR, ignore_errors=True)
        os.replace(new_lib, LIB_DIR)
        shutil.rmtree(tmp, ignore_errors=True)
    if progress:
        progress(total, total)


class OfflineTranslator:
    """The built-in translator. Loaded on first use (a few seconds, ~0.6 GB of memory)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.translator = self.sp = self.langid = None

    def available(self):
        return self.translator is not None or own_offline_installed()

    def _load(self):
        if self.translator is not None:
            return
        if not own_offline_installed():
            raise OfflineUnavailable("not downloaded")
        if offline_libs_needed() and str(LIB_DIR) not in sys.path:
            sys.path.insert(0, str(LIB_DIR))
            # Windows loads the DLLs of a .pyd only from the folders it is told about: every folder
            # under the libraries that holds a DLL (ctranslate2, sentencepiece, numpy.libs ...).
            if hasattr(os, "add_dll_directory"):
                folders = [LIB_DIR, *(p for p in LIB_DIR.rglob("*") if p.is_dir())]
                for folder in folders:
                    if any(folder.glob("*.dll")):
                        with contextlib.suppress(OSError):
                            os.add_dll_directory(str(folder))
        try:
            import ctranslate2
            import py3langid
            import sentencepiece
        except Exception as exc:  # noqa: BLE001
            raise OfflineUnavailable(f"{type(exc).__name__}: {exc}") from exc
        sp = sentencepiece.SentencePieceProcessor()
        sp.Load(str(MODEL_DIR / "sentencepiece.bpe.model"))
        threads = max(1, min(8, (os.cpu_count() or 2) // 2))
        self.translator = ctranslate2.Translator(str(MODEL_DIR), device="cpu", compute_type="int8",
                                                 intra_threads=threads)
        self.sp = sp
        self.langid = py3langid if hasattr(py3langid, "rank") else __import__("py3langid.langid").langid

    # -- which language is a text in
    def _scores(self, text):
        """{M2M code: log-probability} for one text."""
        out = {}
        for lang, score in self.langid.rank(text):
            lang = LANGID_ALIASES.get(lang, lang)
            if lang in M2M_LANGS and lang not in out:
                out[lang] = float(score)
        return out

    def detect_many(self, texts):
        """M2M language code for every text. Short labels ("Basket", "Konto") are too short to be
        sure of, so the language of the longer texts on the same screen is preferred for them."""
        info = []
        for t in texts:
            script = dominant_script(t)
            if script == "kana":
                info.append((t, script, {"ja": 0.0}))
            elif script == "hangul":
                info.append((t, script, {"ko": 0.0}))
            elif script == "han":
                info.append((t, script, {"zh": 0.0}))
            else:
                scores = self._scores(t)
                fitting = {k: v for k, v in scores.items()
                           if script in (None, "other") or LANG_SCRIPTS.get(k, "latin") == script}
                info.append((t, script, fitting or scores))
        weight = {}
        for t, script, scores in info:                    # what the longer texts are written in
            letters = sum(ch.isalpha() for ch in t)
            if scores and (len(t.split()) >= 3 or letters >= 15):
                top = max(scores, key=scores.get)
                weight.setdefault(script, {})
                weight[script][top] = weight[script].get(top, 0) + letters
        out = []
        for t, script, scores in info:
            if not scores:
                out.append(None)
                continue
            prefer = weight.get(script)
            main = max(prefer, key=prefer.get) if prefer else ("en" if script == "latin" else None)
            bonus = SHORT_BONUS if len(t.split()) <= 3 else LONG_BONUS
            best = max(scores, key=lambda k: scores[k] + (bonus if k == main else 0))
            out.append(best)
        return out

    # -- translation
    def translate(self, texts, target):
        """Like translate_texts: a translation, or the text itself when it is already in `target`."""
        with self.lock:
            self._load()
            tgt = m2m_code(target)
            results = [None] * len(texts)
            pieces = []                                     # (text index, sentence, source language)
            for i, (t, src) in enumerate(zip(texts, self.detect_many(texts))):
                if src is None or src == tgt or not any(ch.isalpha() for ch in t):
                    results[i] = t                          # already in the wanted language (or no words)
                    continue
                for s in OFFLINE_SENTENCE_RE.split(t.strip()) or [t]:
                    pieces.append((i, s, src))
            done = self._translate_pieces(pieces, tgt)
            joiner = "" if tgt in ("zh", "ja", "th") else " "
            parts = {}
            for (i, _, _), text in zip(pieces, done):
                parts.setdefault(i, []).append(text.strip())
            for i, items in parts.items():
                results[i] = joiner.join(x for x in items if x) or texts[i]
            return results

    def _translate_pieces(self, pieces, tgt):
        tokens = [[f"__{src}__"] + self.sp.EncodeAsPieces(s)[:400] + ["</s>"] for _, s, src in pieces]
        order = sorted(range(len(tokens)), key=lambda k: len(tokens[k]))   # similar lengths together
        out = [""] * len(tokens)
        for start in range(0, len(order), 16):
            chunk = order[start:start + 16]
            longest = max(len(tokens[k]) for k in chunk)
            results = self.translator.translate_batch(
                [tokens[k] for k in chunk], target_prefix=[[f"__{tgt}__"]] * len(chunk),
                beam_size=2, max_batch_size=16, max_decoding_length=min(512, 2 * longest + 10),
                repetition_penalty=1.1)
            for k, r in zip(chunk, results):
                hyp = r.hypotheses[0]
                out[k] = self.sp.DecodePieces(hyp[1:] if hyp and hyp[0] == f"__{tgt}__" else hyp)
        return out


class OfflineProcess:
    """The built-in translator, run in a helper process. The translation library is native code:
    if it crashes, only the helper ends and the program keeps working — the next request starts
    the helper again, and the reason goes to the log."""

    def __init__(self):
        self.lock = threading.Lock()
        self.proc = None

    def available(self):
        return own_offline_installed()

    def _start(self):
        if getattr(sys, "frozen", False):
            cmd = [sys.executable, "--screen-offline-worker"]
        else:
            cmd = [sys.executable, os.path.abspath(__file__), "--offline-worker"]
        flags = 0x08000000 if sys.platform == "win32" else 0     # CREATE_NO_WINDOW: no console flash
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="ascii",
            stderr=_log_file or subprocess.DEVNULL, bufsize=1, creationflags=flags)

    def _stop(self):
        if self.proc is not None:
            with contextlib.suppress(Exception):
                self.proc.kill()
            self.proc = None

    def close(self):
        with self.lock:
            self._stop()

    def translate(self, texts, target):
        """Same contract as OfflineTranslator.translate."""
        with self.lock:
            if not own_offline_installed():
                raise OfflineUnavailable("not downloaded")
            line = ""
            try:
                if self.proc is None or self.proc.poll() is not None:
                    self._start()
                # ASCII-only JSON (ensure_ascii): the pipes do not depend on the Windows code page
                self.proc.stdin.write(json.dumps({"texts": texts, "target": target}) + "\n")
                self.proc.stdin.flush()
                line = self.proc.stdout.readline()
            except OSError:
                line = ""
            if not line:
                code = self.proc.poll() if self.proc is not None else None
                shown = f"0x{code & 0xFFFFFFFF:08X}" if isinstance(code, int) else str(code)
                log_error(f"built-in translator stopped unexpectedly (exit code {shown})")
                self._stop()
                raise OfflineUnavailable(f"the built-in translator stopped (code {shown}), see the log")
            reply = json.loads(line)
            if not reply.get("ok"):
                raise RuntimeError(reply.get("error", "unknown error"))
            return reply["result"]


def offline_worker_main():
    """The helper process (`--offline-worker`): reads requests from stdin, answers on stdout.
    Its stderr goes to the log, so a crash leaves its trace there."""
    real_out = sys.stdout
    sys.stdout = sys.stderr                      # stray prints must not break the protocol
    with contextlib.suppress(Exception):
        faulthandler.enable(file=sys.stderr, all_threads=True)
    engine = OfflineTranslator()
    for raw in sys.stdin.buffer:
        try:
            req = json.loads(raw.decode("ascii"))
            reply = {"ok": True, "result": engine.translate(req["texts"], req["target"])}
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc()
            reply = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
        real_out.write(json.dumps(reply) + "\n")
        real_out.flush()


# ---------------------------------------------------------------- built-in translator shared with the main program
HOST_URL = "http://127.0.0.1:47831"
HOST_LANGS = set("ar az bg ca cs da de el en es et fa fi fr ga he hi hr hu id it ja ko lt lv ms nb nl pl pt ro ru sk sl sq sr sv th tl tr uk ur vi zh".split())
HOST_ALIASES = {"zh-cn": "zh", "zh-tw": "zh", "zh-CN": "zh", "zh-TW": "zh", "no": "nb", "nn": "nb", "fil": "tl", "iw": "he"}


def host_post(path, body=None, timeout=3.0):
    """JSON request to the main program's local server; None when it is not running."""
    try:
        req = urllib.request.Request(HOST_URL + path, data=json.dumps(body or {}).encode("utf-8"),
                                     headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None


_host_ready_cache = [0.0, False]


def host_ready():
    """The shared NLLB translator of Super Translation Panacea is downloaded and the program answers."""
    now = time.monotonic()
    if now - _host_ready_cache[0] > 5:
        r = host_post("/translate/status", timeout=0.5)
        _host_ready_cache[:] = [now, bool(r and r.get("ready"))]
    return _host_ready_cache[1]


def offline_installed():
    """The built-in translator is usable: the shared one of the main program, or the own m2m100 copy."""
    return host_ready() or own_offline_installed()


def detect_lang(text):
    """Language code known to the shared translator, or None. Scripts first, then langdetect."""
    script = dominant_script(text)
    if script == "kana":
        return "ja"
    if script == "hangul":
        return "ko"
    if script == "han":
        return "zh"
    with contextlib.suppress(Exception):
        import langdetect
        langdetect.DetectorFactory.seed = 0
        code = langdetect.detect(text)
        code = HOST_ALIASES.get(code, code)
        if code in HOST_LANGS:
            return code
    return None


class HybridOffline:
    """Built-in translator: the model of the main program (NLLB, one download for all directions);
    when the main program is not running — the own m2m100 copy, if it was downloaded."""

    def __init__(self):
        self.own = OfflineProcess()

    def available(self):
        return host_ready() or own_offline_installed()

    def close(self):
        self.own.close()

    def translate(self, texts, target):
        if not host_ready():
            return self.own.translate(texts, target)
        tgt = HOST_ALIASES.get(target, target)
        if tgt not in HOST_LANGS:
            raise OfflineUnavailable("target language %s is not supported by the built-in translator" % target)
        srcs = [detect_lang(t) if any(ch.isalpha() for ch in t) else None for t in texts]
        main = {}
        for t, s_ in zip(texts, srcs):                 # short labels take the language of the longer texts around
            if s_ and len(t.split()) >= 3:
                main[s_] = main.get(s_, 0) + len(t)
        main = max(main, key=main.get) if main else None
        out = []
        for t, s_ in zip(texts, srcs):
            s_ = s_ if (s_ and (len(t.split()) >= 3 or not main)) else (main or s_)
            if not s_ or s_ == tgt:
                out.append(t)
                continue
            r = host_post("/translate/plain", {"text": t, "src": s_, "tgt": tgt, "local": True}, timeout=90)
            if r is None or "text" not in r:
                raise OfflineUnavailable("the built-in translator did not answer")
            out.append(r["text"] or t)
        return out


OFFLINE = HybridOffline()


def offline_selftest():
    if host_ready():
        return None
    """Translates a known sentence right after the download. Returns None when it works, or the
    reason why not, so a broken install is reported at once instead of on the first screen."""
    try:
        out = OFFLINE.translate(["Good morning, how are you?"], "ru")[0]
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"
    if not out or out.strip().casefold() == "good morning, how are you?":
        return "the translation came back unchanged"
    return None


ENGINES = ("auto", "offline", "online")
GOOGLE_PAUSE_LIMIT = 600     # Google said "too many requests": the built-in translator for 10 minutes
GOOGLE_PAUSE_NET = 60        # no internet: try Google again after a minute


def google_unreachable(exc):
    return isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError, OSError))


class SmartTranslator:
    """Google while it answers; the built-in translator when Google limits the number of
    translations, when there is no internet, or when the user chose it. Callable like
    translate_texts(texts, target)."""

    def __init__(self, engine=lambda: "auto", google=translate_texts, offline=OFFLINE, on_switch=None):
        self.engine, self.google, self.offline, self.on_switch = engine, google, offline, on_switch
        self.google_paused_until = 0.0

    def __call__(self, texts, target):
        engine = self.engine()
        if engine == "offline":
            return self.offline.translate(texts, target)
        if engine == "auto" and time.monotonic() < self.google_paused_until and self.offline.available():
            return self.offline.translate(texts, target)
        try:
            return self.google(texts, target)
        except Exception as exc:  # noqa: BLE001
            if engine != "auto" or not google_unreachable(exc) or not self.offline.available():
                raise
            limited = isinstance(exc, urllib.error.HTTPError) and exc.code in (429, 403)
            self.google_paused_until = time.monotonic() + (GOOGLE_PAUSE_LIMIT if limited else GOOGLE_PAUSE_NET)
            if self.on_switch:
                self.on_switch(exc)
            return self.offline.translate(texts, target)


# ---------------------------------------------------------------- erasing and drawing
FONT_CANDIDATES = (  # (regular, bold)
    (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
    (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    (r"C:\Windows\Fonts\tahoma.ttf", r"C:\Windows\Fonts\tahomabd.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
)


def find_font_path(bold=False):
    for regular, bold_path in FONT_CANDIDATES:
        if Path(regular).exists():
            return bold_path if bold and Path(bold_path).exists() else regular
    return None


WIN_FONTS = Path(r"C:\Windows\Fonts")
LINUX_CJK = ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
             "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc")
SCRIPT_FONTS = {  # target language -> [(regular, bold)] of Windows fonts that have its letters
    "ja": [("YuGothM.ttc", "YuGothB.ttc"), ("meiryo.ttc", "meiryob.ttc"), ("msgothic.ttc", None), LINUX_CJK],
    "zh-CN": [("msyh.ttc", "msyhbd.ttc"), ("simsun.ttc", None), LINUX_CJK],
    "zh-TW": [("msjh.ttc", "msjhbd.ttc"), ("mingliu.ttc", None), LINUX_CJK],
    "ko": [("malgun.ttf", "malgunbd.ttf"), ("gulim.ttc", None), LINUX_CJK],
    "th": [("LeelawUI.ttf", "LeelaUIb.ttf"), ("leelawad.ttf", "leelawdb.ttf"), ("tahoma.ttf", "tahomabd.ttf")],
    "hi": [("Nirmala.ttf", "NirmalaB.ttf"), ("Nirmala.ttc", None), ("mangal.ttf", "mangalb.ttf")],
    "bn": [("Nirmala.ttf", "NirmalaB.ttf"), ("Nirmala.ttc", None), ("vrinda.ttf", "vrindab.ttf")],
    "hy": [("segoeui.ttf", "segoeuib.ttf"), ("sylfaen.ttf", None)],
    "ka": [("segoeui.ttf", "segoeuib.ttf"), ("sylfaen.ttf", None)],
}
RTL_TARGETS = {"ar", "he", "fa", "ur"}
NO_SPACE_TARGETS = {"ja", "zh-CN", "zh-TW"}      # lines may break between any two characters
NO_LINE_START = set("、。，．・：；？！ー）」』】〕〉》”’ゃゅょっぁぃぅぇぉャュョッァィゥェォ,.!?:;)]}%")

try:
    from PIL import features as _features
    HAS_RAQM = bool(_features.check_feature("raqm"))   # full text shaping (needs fribidi on Windows)
except Exception:  # noqa: BLE001
    HAS_RAQM = False


def _font_file(name):
    if name is None:
        return None
    path = Path(name) if Path(name).is_absolute() or name.startswith("/") else WIN_FONTS / name
    return str(path) if path.exists() else None


class Writer:
    """How to set text in the target language: font files, joining of Arabic letters,
    right-to-left order and where lines may break."""

    def __init__(self, lang=None):
        self.lang = lang
        self.rtl = lang in RTL_TARGETS
        self.by_char = lang in NO_SPACE_TARGETS
        self.regular, self.bold = find_font_path(), find_font_path(bold=True)
        for regular, bold in SCRIPT_FONTS.get(lang, ()):
            reg = _font_file(regular)
            if reg:
                self.regular, self.bold = reg, _font_file(bold) or reg
                break

    def shape(self, text):
        """Text as it must be handed to the drawing code. With full shaping (raqm) Pillow does it
        itself; otherwise Arabic letters are joined and right-to-left text is put in visual order."""
        if not self.rtl or HAS_RAQM:
            return text
        with contextlib.suppress(Exception):
            import arabic_reshaper
            text = arabic_reshaper.reshape(text)
        try:
            from bidi.algorithm import get_display
        except Exception:  # noqa: BLE001
            try:
                from bidi import get_display
            except Exception:  # noqa: BLE001
                return text
        return get_display(text)

    def width(self, font, text):
        return font.getlength(self.shape(text))

    def ink(self, font, text, stroke=0):
        """(left, right) of the drawn letters relative to the pen position."""
        shaped = self.shape(text)
        if not shaped:
            return 0, 0
        l, _, r, _ = font.getbbox(shaped, anchor="ls", stroke_width=stroke)
        return l, r


DEFAULT_WRITER = Writer()
_font_cache = {}


def get_font(path, size):
    key = (path, size)
    if key not in _font_cache:
        try:
            _font_cache[key] = ImageFont.truetype(path, size) if path else ImageFont.load_default(size)
        except Exception:  # noqa: BLE001 — very old Pillow without sized default font
            _font_cache[key] = ImageFont.load_default()
    return _font_cache[key]


def _bucket(px):
    return px[0] // 12, px[1] // 12, px[2] // 12


def _mean(pixels):
    n = len(pixels)
    return tuple(sum(p[i] for p in pixels) // n for i in range(3))


def _lum(c):
    return 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2]


def is_uneven(img, box, bg, fg=None):
    """True if the background around the text is not one flat colour (a gradient). Pixels that
    look like the letters themselves (closer to the text colour) do not count."""
    x0, y0, x1, y1 = box
    W, H = img.size
    ring = [img.getpixel((min(W - 1, max(0, x)), min(H - 1, max(0, y))))
            for x in range(x0 - 2, x1 + 3, max(1, (x1 - x0) // 40)) for y in (y0 - 2, y1 + 2)]
    def d(p, c):
        return sum(abs(p[i] - c[i]) for i in range(3))
    off = sum(1 for p in ring if d(p, bg) > 18 and (fg is None or d(p, bg) < d(p, fg)))
    return off > 0.3 * len(ring)          # a few pixels of a nearby icon do not make a gradient


def text_outline(img, box, fg, bg):
    """Outlined text (subtitles, game captions): a rim darker (or lighter) than both the letters
    and the background. Returns the rim colour, or None."""
    x0, y0, x1, y1 = box
    W, H = img.size
    crop = img.crop((max(0, x0 - 2), max(0, y0 - 2), min(W, x1 + 2), min(H, y1 + 2)))
    if crop.width < 3 or crop.height < 3:
        return None
    crop.thumbnail((240, 60))
    px = list(crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata())
    lf, lb = _lum(fg), _lum(bg)
    if lf >= lb:
        rim = [p for p in px if _lum(p) < min(lf, lb) - 45]
    else:
        rim = [p for p in px if _lum(p) > max(lf, lb) + 45]
    return _mean(rim) if len(rim) >= 0.04 * len(px) else None


def estimate_colors(img, box):
    """Background = most common colour on a thin frame around the box; text = the colours
    inside the box that differ from the background the most. busy=True when the frame is
    not one colour (video, photo, game scene) — then the text gets an outline to stay readable."""
    x0, y0, x1, y1 = box
    W, H = img.size
    pad = 2
    frame = []
    fx0, fy0, fx1, fy1 = max(0, x0 - pad), max(0, y0 - pad), min(W, x1 + pad), min(H, y1 + pad)
    for x in range(fx0, fx1, max(1, (fx1 - fx0) // 60)):
        for y in (fy0, fy1 - 1):
            frame.append(img.getpixel((x, y)))
    for y in range(fy0, fy1, max(1, (fy1 - fy0) // 20)):
        for x in (fx0, fx1 - 1):
            frame.append(img.getpixel((x, y)))
    groups = {}
    for px in frame:
        groups.setdefault(_bucket(px), []).append(px)
    main = max(groups.values(), key=len)
    bg = _mean(main)
    # busy = a picture (photo, video, game): the colour jumps from pixel to pixel. A smooth
    # gradient (a card that gets slightly lighter) changes colour too, but only gradually.
    jumps = [sum(abs(a[i] - b[i]) for i in range(3)) for a, b in zip(frame, frame[1:])]
    textured = bool(jumps) and sorted(jumps)[int(len(jumps) * 0.75)] > 24
    busy = len(main) < 0.8 * len(frame) and textured

    def dist(p):
        return abs(p[0] - bg[0]) + abs(p[1] - bg[1]) + abs(p[2] - bg[2])

    # sample real pixels (no resizing: resizing blurs thin glyphs into grey)
    sx, sy = max(1, (x1 - x0) // 240), max(1, (y1 - y0) // 60)
    far = [p for p in (img.getpixel((x, y)) for y in range(y0, y1, sy) for x in range(x0, x1, sx))
           if dist(p) > 90]
    if len(far) >= 3:
        dmax = max(dist(p) for p in far)
        fg = _mean([p for p in far if dist(p) >= 0.75 * dmax])
    else:
        fg = (0, 0, 0) if _lum(bg) > 140 else (255, 255, 255)
    return bg, fg, busy


INK_RATIO = 0.8   # typical height of an OCR word box relative to the font size


def wrap_text(text, font, width, writer=None):
    """Greedy word wrap; a word is broken by characters only if it alone is wider than the box.
    For Chinese and Japanese (no spaces) a line may break after any character."""
    writer = writer or DEFAULT_WRITER
    measure = lambda s: writer.width(font, s)  # noqa: E731
    if writer.by_char:
        lines, current = [], ""
        for ch in text.strip():
            if current and measure(current + ch) > width and ch not in NO_LINE_START:
                lines.append(current.rstrip())
                current = ch.lstrip()
            else:
                current += ch
        if current.strip():
            lines.append(current.rstrip())
        return lines
    lines, current = [], ""
    for word in text.split():
        trial = word if not current else current + " " + word
        if measure(trial) <= width:
            current = trial
            continue
        if current:
            lines.append(current)
            current = ""
        while measure(word) > width and len(word) > 1:
            cut = len(word) - 1
            while cut > 1 and measure(word[:cut]) > width:
                cut -= 1
            lines.append(word[:cut])
            word = word[cut:]
        current = word
    if current:
        lines.append(current)
    return lines


def original_font_size(block, font_path):
    """Estimates the font size of the original text: OCR boxes hug the ink, and ink height
    depends on the letters ("use" is lower than "Day"), so measure the same text in our font."""
    ref = get_font(font_path, 100)
    sizes = []
    for ln in block.lines:
        l, t, r, b = ref.getbbox(ln.text)
        ink = (b - t) / 100
        if ink > 0.2:
            sizes.append(ln.h / ink)
    if not sizes:
        return max(MIN_FONT, int(round(block.line_h / INK_RATIO)))
    sizes.sort()
    return max(MIN_FONT, int(round(sizes[len(sizes) // 2])))


def looks_bold(src, block, fg, bg, size, font_path):
    """Compares how much ink the original line has with the same text set in the regular font."""
    ln = max(block.lines, key=lambda l: l.w)
    box = (int(ln.x0), int(ln.y0), int(ln.x1 + 0.999), int(ln.y1 + 0.999))
    if box[2] - box[0] < 4 or box[3] - box[1] < 4:
        return False
    crop = src.crop(box)
    step = max(1, (crop.width * crop.height) // 40000)
    pixels = crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata()

    def closer_to_fg(p):
        return sum(abs(p[i] - fg[i]) for i in range(3)) < sum(abs(p[i] - bg[i]) for i in range(3))

    orig_ink = sum(1 for i, p in enumerate(pixels) if i % step == 0 and closer_to_fg(p)) * step
    font = get_font(font_path, size)
    l, t, r, b = font.getbbox(ln.text)
    mask = Image.new("L", (max(1, r - l), max(1, b - t)), 0)
    ImageDraw.Draw(mask).text((-l, -t), ln.text, font=font, fill=255)
    ref_ink = sum(mask.histogram()[128:]) or 1
    # scale for a different line width (OCR box vs our rendering)
    ref_ink *= (box[2] - box[0]) / max(1, r - l)
    letters = sum(ch.isalpha() for ch in ln.text)
    return orig_ink > (1.37 if letters >= 6 else 1.5) * ref_ink   # short words are measured less reliably


def clean_background(src, box, line_h=None):
    """Picture under a piece of text on a busy background (video, game, photo): rebuilt from
    the pixels around the rectangle — blended from the rows above to the rows below and from
    the column on the left to the one on the right — so it joins its surroundings smoothly."""
    from PIL import ImageFilter
    W, H = src.size
    x0, y0, x1, y1 = [int(v) for v in box]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    w, h = max(1, x1 - x0), max(1, y1 - y0)
    band = 3
    top = src.crop((x0, max(0, y0 - band), x1, max(1, y0))).resize((w, 1), Image.Resampling.BOX)
    bottom = src.crop((x0, min(H - 1, y1), x1, min(H, y1 + band))).resize((w, 1), Image.Resampling.BOX)
    left = src.crop((max(0, x0 - band), y0, max(1, x0), y1)).resize((1, h), Image.Resampling.BOX)
    right = src.crop((min(W - 1, x1), y0, min(W, x1 + band), y1)).resize((1, h), Image.Resampling.BOX)
    down = Image.linear_gradient("L").resize((w, h), Image.Resampling.BILINEAR)
    across = Image.linear_gradient("L").rotate(90, expand=True).transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    across = across.resize((w, h), Image.Resampling.BILINEAR)
    vertical = Image.composite(bottom.resize((w, h), Image.Resampling.NEAREST),
                               top.resize((w, h), Image.Resampling.NEAREST), down)
    horizontal = Image.composite(right.resize((w, h), Image.Resampling.NEAREST),
                                 left.resize((w, h), Image.Resampling.NEAREST), across)
    # the nearer pair of edges is the better guess: wide lines follow above/below
    filled = Image.blend(vertical, horizontal, h / (w + h))
    return filled.filter(ImageFilter.BoxBlur(max(1, h // 8)))


def is_centered(block):
    """Several lines whose middles line up but left edges do not — e.g. subtitles."""
    if len(block.lines) < 2:
        return False
    mids = [(l.x0 + l.x1) / 2 for l in block.lines]
    lefts = [l.x0 for l in block.lines]
    tol = block.line_h
    return max(mids) - min(mids) < 0.6 * tol and max(lefts) - min(lefts) > tol


DESCENDERS = set("gjpqyçşţęąųµ,;ДдруфцщЦЩ")


def baseline_of(line, size):
    """Where the letters of an OCR line stand: the bottom of the box, raised by the descender
    depth if the line has letters that hang below (g, p, y…)."""
    if any(ch in DESCENDERS for ch in line.text):
        return line.y1 - 0.21 * size
    return line.y1


# ---- the frame a translation may use
from PIL import ImageChops  # noqa: E402


def _diff_map(img, box, color):
    """Grey image: for each pixel the largest channel difference from `color`."""
    crop = img.crop(box)
    r, g, b = ImageChops.difference(crop, Image.new("RGB", crop.size, color)).split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def _column_profile(img, box, color, threshold):
    """For each column of box: True if every pixel there is the background colour."""
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return []
    mask = _diff_map(img, box, color).point(lambda v: 255 if v > threshold else 0)
    prof = mask.resize((x1 - x0, 1), Image.Resampling.BOX)
    data = prof.get_flattened_data() if hasattr(prof, "get_flattened_data") else prof.getdata()
    return [v == 0 for v in data]


def _row_profile(img, box, color, threshold):
    x0, y0, x1, y1 = box
    if x1 <= x0 or y1 <= y0:
        return []
    mask = _diff_map(img, box, color).point(lambda v: 255 if v > threshold else 0)
    prof = mask.resize((1, y1 - y0), Image.Resampling.BOX)
    data = prof.get_flattened_data() if hasattr(prof, "get_flattened_data") else prof.getdata()
    return [v == 0 for v in data]


def find_frame(src, block, blocks, bg, busy):
    """Rectangle (x0, y0, x1, y1) the translation may occupy, and its alignment
    ("left", "center", "right"). On a plain background the text box is widened into the
    same-coloured space around it, up to the nearest other thing — a button edge, an icon,
    a line or other text; on a picture (video, game) only a little. The translation never
    leaves this rectangle."""
    W, H = src.size
    x0, y0 = int(block.x0), int(block.y0)
    x1, y1 = int(block.x1 + 0.999), int(block.y1 + 0.999)
    lh = block.line_h
    margin = max(2, int(0.35 * lh))
    # other text on the same rows limits the frame in any case
    left_wall, right_wall = 0, W
    for other in blocks:          # neighbours keep at least half of the original gap
        if other is block or min(other.y1, y1) - max(other.y0, y0) <= 0:
            continue
        if other.x0 >= x1 - 1:
            right_wall = min(right_wall, int(other.x0 - max(margin, 0.5 * (other.x0 - x1))))
        elif other.x1 <= x0 + 1:
            left_wall = max(left_wall, int(other.x1 + max(margin, 0.5 * (x0 - other.x1)) + 0.999))
    mid = (block.x0 + block.x1) / 2
    if busy:
        # on a picture the edges of a box or card cannot be told from the picture itself, so the
        # translation keeps to the original text; only subtitles in the middle may spread sideways
        if abs(mid - W / 2) < 0.08 * W:
            reach = int(min(0.5 * (x1 - x0), 0.2 * W))
            left, right = max(left_wall, x0 - reach), min(right_wall, x1 + reach)
        else:
            left, right = x0, x1
        bottom = y1
    else:
        band = (0, y0, W, y1)
        clean = _column_profile(src, band, bg, 40)
        edge = max(2, int(0.25 * lh))          # the word's own letters may stick out of its box a bit
        r = x1
        while r < min(W, right_wall, x1 + edge) and not clean[r]:
            r += 1
        while r < min(W, right_wall) and clean[r]:
            r += 1
        l = x0 - 1
        while l >= max(0, left_wall, x0 - edge) and not clean[l]:
            l -= 1
        while l >= max(0, left_wall) and clean[l]:
            l -= 1
        # stop before the nearest other thing (an icon, a button edge, a line), keeping some of
        # the original distance to it; other text is kept further away by the walls above
        keep = max(2, int(0.15 * lh))
        right = int(r - max(keep, 0.3 * (r - x1))) if r < min(W, right_wall) else min(W, right_wall)
        left = int(l + 1 + max(keep, 0.3 * (x0 - l - 1))) if l >= max(0, left_wall) else max(0, left_wall)
        bottom = y1
        if len(block.lines) > 1:                     # paragraphs may take one more line below
            pitch = (block.y1 - block.y0) / len(block.lines)
            rows = _row_profile(src, (x0, y1, min(W, max(x1, right)), min(H, y1 + int(2 * pitch))), bg, 40)
            free = 0
            while free < len(rows) and rows[free]:
                free += 1
            bottom = y1 + max(0, min(int(pitch), free - int(0.6 * lh)))
    left, right = min(left, x0), max(right, x1)

    gap_l, gap_r = x0 - left, right - x1
    if is_centered(block) or (busy and abs(mid - W / 2) < 0.08 * W):
        align = "center"
    elif (not busy and len(block.lines) == 1 and gap_l > 0.5 * lh and gap_r > 0.5 * lh
          and abs(gap_l - gap_r) <= max(3, 0.2 * (gap_l + gap_r))):
        align = "center"                              # a label centred in a button / box
    else:
        align = "left"
    if align == "center":                             # keep it centred: use the same room on both sides
        half = min(mid - left, right - mid)
        left, right = int(mid - half), int(mid + half + 0.999)
    else:                                             # left-aligned text starts exactly where it did
        left = x0
    return (left, y0, right, bottom), align


# ---- fitting the translation into the frame
CONDENSE_STEPS = (1.0, 0.93, 0.86, 0.79, 0.72, 0.66)   # letters may get up to a third narrower before the font shrinks


def fits_at(text, block, frame, face, s0, size, c, writer, stroke_for=lambda size: 0, extra_line=True,
            widths=("box", "frame")):
    """Does the translation fit the frame with this font size and narrowing of the letters?
    extra_line=False: only within the height the original text had. Returns (font, lines, pitch) or None."""
    fx0, fy0, fx1, fy1 = frame
    if not extra_line:
        fy1 = min(fy1, int(block.y1 + 0.999))
    frame_w = max(4, fx1 - fx0)
    box_w = max(4, int(block.x1 - block.x0 + 0.999))
    font = get_font(face, size)

    def ink_w(line):
        l, r = writer.ink(font, line, stroke_for(size))
        return r - l

    n = len(block.lines)
    if n == 1:
        return (font, [text], 0) if ink_w(text) * c <= frame_w else None
    tops = sorted(l.y0 for l in block.lines)
    orig_pitch = (tops[-1] - tops[0]) / (n - 1)
    pitch = max(orig_pitch * size / s0, size * 1.08)
    # first the original width (keeps the original line breaks), then the whole frame
    for width in dict.fromkeys({"box": min(frame_w, box_w), "frame": frame_w}[w] for w in widths):
        if not writer.by_char and any(writer.width(font, w) * c > width for w in text.split()):
            continue                     # a word longer than the line would have to be cut
        lines = wrap_text(text, font, width / c, writer)
        height = (len(lines) - 1) * pitch + size * INK_RATIO
        if height <= (fy1 - fy0) + 1 and all(ink_w(ln) * c <= width for ln in lines):
            return font, lines, pitch
    return None


# paragraphs: keep the original width and number of lines if possible; then one more line;
# then use the free space beside the text
ATTEMPTS = ((("box",), False), (("box",), True), (("box", "frame"), False), (("box", "frame"), True))


def fit_translation(text, block, frame, face, s0, writer, stroke_for=lambda size: 0):
    """Largest font size (starting with the original one) and the least narrowing of the
    letters with which the translation fits the frame. Returns (font, lines, pitch, condense)."""
    for widths, extra in ATTEMPTS:              # the original look first, then more freedom
        for size, c in natural_order(s0):
            if size < 0.8 * s0 or c < 0.79:      # strong narrowing only as the very last resort
                continue
            hit = fits_at(text, block, frame, face, s0, size, c, writer, stroke_for, extra, widths)
            if hit:
                return hit[0], hit[1], hit[2], c
    for size, c in natural_order(s0):
        hit = fits_at(text, block, frame, face, s0, size, c, writer, stroke_for)
        if hit:
            return hit[0], hit[1], hit[2], c
    # still too long even with the smallest font: squeeze the letters as much as needed
    fx0, fy0, fx1, fy1 = frame
    frame_w = max(4, fx1 - fx0)
    font = get_font(face, MIN_FONT)
    if len(block.lines) == 1:
        l, r = writer.ink(font, text, stroke_for(MIN_FONT))
        return font, [text], 0, min(1.0, frame_w / max(1.0, r - l))
    tops = sorted(l.y0 for l in block.lines)
    pitch = max((tops[-1] - tops[0]) / (len(tops) - 1) * MIN_FONT / s0, MIN_FONT * 1.08)
    max_lines = max(1, int(((fy1 - fy0) - MIN_FONT * INK_RATIO) / pitch) + 1)
    c = CONDENSE_STEPS[-1]
    while c > 0.3:
        lines = wrap_text(text, font, frame_w / c, writer)
        if len(lines) <= max_lines:
            break
        c -= 0.05
    return font, lines[:max_lines], pitch, c


# ---- one look for text that looked the same: menu bars, tab rows, lists, card headings
def style_groups(infos):
    """Joins labels that had the same style on the screen — the same height, colour and weight,
    standing in one row (a menu bar) or one column (a list) — so their translations get the same
    font size and the same narrowing too. infos: dicts with block, s0, fg, bold."""
    parent = list(range(len(infos)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(infos):
        for j in range(i + 1, len(infos)):
            b = infos[j]
            if a["bold"] != b["bold"] or abs(a["s0"] - b["s0"]) > 0.15 * max(a["s0"], b["s0"]):
                continue
            same_colour = sum(abs(a["fg"][k] - b["fg"][k]) for k in range(3)) <= 90
            ba, bb = a["block"], b["block"]
            lh = max(ba.line_h, bb.line_h)
            same_row = min(ba.y1, bb.y1) - max(ba.y0, bb.y0) > 0.5 * min(ba.line_h, bb.line_h)
            same_col = (same_colour and abs(ba.x0 - bb.x0) <= 0.6 * lh and
                        max(ba.y0, bb.y0) - min(ba.y1, bb.y1) <= 3 * lh)
            # the same kind of text in neighbouring cards, set a little higher or lower
            same_band = (abs(a["s0"] - b["s0"]) <= 0.1 * max(a["s0"], b["s0"]) and
                         max(ba.y0, bb.y0) - min(ba.y1, bb.y1) <= 5 * lh)
            if same_row or same_col or same_band:
                parent[find(i)] = find(j)
    groups = {}
    for i in range(len(infos)):
        groups.setdefault(find(i), []).append(infos[i])
    return list(groups.values())


def fit_group(members, writer):
    """Common font size and narrowing for a group: the largest size and the mildest narrowing with
    which EVERY member fits its own frame. Sets font/lines/pitch/condense on each member.
    Returns False if there is no common size (then members are fitted one by one)."""
    s0 = sorted(m["s0"] for m in members)[len(members) // 2]          # one size for one look
    cap = min([m.get("max_size", s0) for m in members] + [s0])
    for widths, extra in ATTEMPTS:              # the original look first, then more freedom
        for size, c in natural_order(cap):
            if size < 0.8 * s0 or c < 0.79:      # strong narrowing only as the very last resort
                continue
            hits = [fits_at(m["text"], m["block"], m["frame"], m["face"], s0, size, c, writer,
                            m["stroke_for"], extra, widths) for m in members]
            if all(hits):
                for m, (font, lines, pitch) in zip(members, hits):
                    m.update(font=font, lines=lines, pitch=pitch, condense=c, s0=s0)
                return True
    for size, c in natural_order(cap):
        hits = [fits_at(m["text"], m["block"], m["frame"], m["face"], s0, size, c, writer, m["stroke_for"])
                for m in members]
        if all(hits):
            for m, (font, lines, pitch) in zip(members, hits):
                m.update(font=font, lines=lines, pitch=pitch, condense=c, s0=s0)
            return True
    return False


def natural_order(s0):
    """(size, narrowing) pairs from the most to the least natural looking: slightly narrower
    letters are less noticeable than a smaller font, but a much narrower font looks wrong."""
    pairs = [(size, c) for size in range(s0, MIN_FONT - 1, -1) for c in CONDENSE_STEPS]
    # the widest text that fits (of equally wide ones, the larger font) — but letters narrowed
    # by more than a fifth look squeezed, so that is tried only when the font would otherwise
    # have to become much smaller than the original
    mild = [sc for sc in pairs if sc[1] >= 0.79 or sc[0] < 0.75 * s0]
    hard = [sc for sc in pairs if sc not in mild]
    key = lambda sc: (-sc[0] * sc[1], -sc[0])  # noqa: E731
    return sorted(mild, key=key) + sorted(hard, key=key)


# ---- menu bars and tab rows: laid out again, one size for all, as a translated program would
def menu_bars(infos, blocks):
    """Menu bars, tab rows, toolbars: one-line labels side by side on one flat background,
    close to each other, with no other text between them. Each bar gets one look, whatever
    size or weight was measured for every label alone (that measuring is never exact)."""
    singles = sorted([m for m in infos if len(m["block"].lines) == 1 and not m["uneven"]],
                     key=lambda m: m["block"].x0)
    bars, used = [], set()
    for m in singles:
        if id(m) in used:
            continue
        bar = [m]
        used.add(id(m))
        for n in singles:
            if id(n) in used:
                continue
            prev, b = bar[-1]["block"], n["block"]
            if b.x0 < prev.x1 - 1:
                continue
            same_row = min(prev.y1, b.y1) - max(prev.y0, b.y0) > 0.5 * min(prev.line_h, b.line_h)
            similar = max(prev.line_h, b.line_h) <= 1.45 * min(prev.line_h, b.line_h)
            close = b.x0 - prev.x1 <= 6 * max(prev.line_h, b.line_h)   # gaps hold arrows of drop-down menus
            same_bg = sum(abs(bar[-1]["bg"][k] - n["bg"][k]) for k in range(3)) <= 45
            between = any(o is not prev and o is not b and o.x0 >= prev.x1 - 1 and o.x1 <= b.x0 + 1
                          and min(o.y1, b.y1) - max(o.y0, b.y0) > 0 for o in blocks)
            if same_row and similar and close and same_bg and not between:
                bar.append(n)
                used.add(id(n))
        if len(bar) >= 3:
            bars.append(bar)
    return bars


def label_runs(group, blocks):
    """Rows of one-line labels of one style standing close together on a plain background
    (a menu bar, tabs, a toolbar), with no other text between them."""
    singles = sorted([m for m in group if len(m["block"].lines) == 1 and not m["busy"]],
                     key=lambda m: m["block"].x0)
    runs, current = [], []
    for m in singles:
        if current:
            prev = current[-1]["block"]
            b = m["block"]
            same_row = min(prev.y1, b.y1) - max(prev.y0, b.y0) > 0.5 * min(prev.line_h, b.line_h)
            close = b.x0 - prev.x1 <= 4 * max(prev.line_h, b.line_h)
            between = any(o is not prev and o is not b and o.x0 >= prev.x1 - 1 and o.x1 <= b.x0 + 1
                          and min(o.y1, b.y1) - max(o.y0, b.y0) > 0 for o in blocks)
            if not (same_row and close and not between):
                if len(current) > 1:
                    runs.append(current)
                current = []
        current.append(m)
    if len(current) > 1:
        runs.append(current)
    return runs


def layout_run(run, src, writer):
    """Lays a row of labels out again: each translation in turn, followed by whatever stood
    between the old labels (the gap and any icon, like the arrow of a drop-down menu), all with
    one common font size and narrowing, inside the space the row had. Returns the strips to
    move (picture pieces between labels) and sets font/lines/x/condense on each member."""
    W, H = src.size
    s0 = sorted(m["s0"] for m in run)[len(run) // 2]
    face = run[0]["face"]
    lh = max(m["block"].line_h for m in run)
    top = int(min(m["block"].y0 for m in run) - 0.45 * lh)
    bottom = int(max(m["block"].y1 for m in run) + 0.45 * lh + 0.999)
    top, bottom = max(0, top), min(H, bottom)
    start = int(run[0]["block"].x0)
    end = run[-1]["frame"][2]                                 # the row may not go past this
    # the pieces between labels (spaces, icons) move with them; a small margin keeps the
    # anti-aliased edges of the old letters out of these pieces
    margin = max(2, int(0.15 * lh))
    gaps = []
    for a, b in zip(run, run[1:]):
        g0, g1 = int(a["block"].x1 + 0.999) + margin, int(b["block"].x0) - margin
        gaps.append(src.crop((g0, top, g0 + 1, bottom)) if g1 <= g0 else src.crop((g0, top, g1, bottom)))
    gap_total = sum(g.width + 2 * margin for g in gaps)

    def widths(size, c):
        font = get_font(face, size)
        out = []
        for m in run:
            l, r = writer.ink(font, m["text"])
            out.append((font, l * c, r * c))
        return out

    choice = None
    for size, c in natural_order(s0):
        ws = widths(size, c)
        if sum(r - l for _, l, r in ws) + gap_total <= end - start:
            choice = (size, c, ws)
            break
    if choice is None:                                         # does not fit even small: squeeze
        size = MIN_FONT
        ws = widths(size, 1.0)
        c = max(0.3, (end - start - gap_total) / max(1.0, sum(r - l for _, l, r in ws)))
        choice = (size, c, widths(size, c))
    size, c, ws = choice
    bases = sorted(baseline_of(m["block"].lines[0], s0) for m in run)
    base = bases[len(bases) // 2]                             # one baseline for the whole row
    x = start
    strips = []
    for i, (m, (font, l, r)) in enumerate(zip(run, ws)):
        m.update(font=font, lines=[m["text"]], pitch=0, condense=c, s0=s0, row_x=x - l, base=base)
        x += r - l
        if i < len(gaps):
            x += margin
            strips.append((gaps[i], (int(round(x)), top)))
            x += gaps[i].width + margin
    band = (max(0, start - 2), top, min(W, max(end, int(x)) + 1), bottom)
    return strips, band





def draw_line(target, x, base_y, text, font, fill, condense=1.0, stroke=0, stroke_fill=None):
    """Draws one line with its baseline at base_y, narrowed horizontally by `condense`.
    Returns the box it covers."""
    l, t, r, b = font.getbbox(text, anchor="ls", stroke_width=stroke)
    w, h = max(1, int(r - l) + 2), max(1, int(b - t) + 2)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(layer).text((1 - l, 1 - t), text, font=font, fill=tuple(fill) + (255,), anchor="ls",
                               stroke_width=stroke, stroke_fill=stroke_fill)
    if condense < 0.999:
        layer = layer.resize((max(1, round(w * condense)), h), Image.Resampling.LANCZOS)
    px, py = round(x + (l - 1) * condense), round(base_y + t - 1)
    target.paste(layer, (px, py), layer)
    return px, py, px + layer.width, py + layer.height


def word_boxes(text, x, base_y, font, condense, writer):
    """[(word, x0, y0, x1, y1)] of a drawn line. Chinese/Japanese: every character is a unit;
    right-to-left lines: the whole line is one unit (its letters are drawn in visual order)."""
    asc, desc = font.getmetrics()
    y0, y1 = base_y - asc, base_y + desc
    if writer.rtl:
        return [(text, x, y0, x + font.getlength(text) * condense, y1)]
    units = []
    if writer.by_char:
        pos = [(m.start(), m.group()) for m in re.finditer(r"\S", text)]
    else:
        pos = [(m.start(), m.group()) for m in re.finditer(r"\S+", text)]
    for start, word in pos:
        wx0 = x + font.getlength(text[:start]) * condense
        units.append((word, wx0, y0, wx0 + font.getlength(word) * condense, y1))
    return units


def line_box(x, base_y, text, font, condense=1.0, stroke=0):
    l, t, r, b = font.getbbox(text, anchor="ls", stroke_width=stroke)
    return (int(x + l * condense) - 1, int(base_y + t) - 1,
            int(x + r * condense + 0.999) + 1, int(base_y + b + 0.999) + 1)


def grow_over_ink(src, rect, ink, bg, busy, max_grow):
    """Widens an erase rectangle while the strip just outside it still holds bits of the old
    letters (accents above, tails below, anti-aliased edges), so none of them peeks out."""
    W, H = src.size
    x0, y0, x1, y1 = [int(v) for v in rect]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)

    def has_ink(box):
        bx0, by0, bx1, by1 = box
        if bx1 <= bx0 or by1 <= by0:
            return False
        if busy:   # on a picture: pixels close to the text colour
            return _diff_map(src, box, ink).getextrema()[0] < 60
        return _diff_map(src, box, bg).getextrema()[1] > 60

    for side in ("top", "bottom", "left", "right"):
        for _ in range(max_grow):
            if side == "top" and y0 > 0 and has_ink((x0, y0 - 1, x1, y0)):
                y0 -= 1
            elif side == "bottom" and y1 < H and has_ink((x0, y1, x1, y1 + 1)):
                y1 += 1
            elif side == "left" and x0 > 0 and has_ink((x0 - 1, y0, x0, y1)):
                x0 -= 1
            elif side == "right" and x1 < W and has_ink((x1, y0, x1 + 1, y1)):
                x1 += 1
            else:
                break
    return x0, y0, x1, y1


def smooth_fill(src, rect, bg):
    """Plain or gradient background under a piece of text: every column is filled with a smooth
    blend from the background just above the text to the background just below it, so a card that
    gets slightly lighter stays slightly lighter. A sample that is clearly something else (a line,
    a letter of a neighbouring line) is replaced by the background colour."""
    W, H = src.size
    x0, y0, x1, y1 = [int(v) for v in rect]
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(H, y1)
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return None
    band = 2

    def edge_row(ya, yb):
        if yb <= ya:
            return [bg] * w
        row = src.crop((x0, ya, x1, yb)).resize((w, 1), Image.Resampling.BOX)
        px = row.get_flattened_data() if hasattr(row, "get_flattened_data") else row.getdata()
        return [p if sum(abs(p[i] - bg[i]) for i in range(3)) <= 45 else None for p in px]

    top = edge_row(max(0, y0 - band), y0)
    bottom = edge_row(y1, min(H, y1 + band))
    top = [t if t is not None else (b if b is not None else bg) for t, b in zip(top, bottom)]
    bottom = [b if b is not None else t for t, b in zip(top, bottom)]
    t_img, b_img = Image.new("RGB", (w, 1)), Image.new("RGB", (w, 1))
    t_img.putdata(top)
    b_img.putdata(bottom)
    down = Image.linear_gradient("L").resize((w, h), Image.Resampling.BILINEAR)
    return Image.composite(b_img.resize((w, h), Image.Resampling.NEAREST),
                           t_img.resize((w, h), Image.Resampling.NEAREST), down)


def merge_rects(rects):
    """Joins overlapping rectangles, so each area is rebuilt once from its real surroundings."""
    rects = [list(r) for r in rects]
    changed = True
    while changed:
        changed = False
        for i in range(len(rects)):
            for j in range(i + 1, len(rects)):
                a, b = rects[i], rects[j]
                if a[0] <= b[2] and b[0] <= a[2] and a[1] <= b[3] and b[1] <= a[3]:
                    rects[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    rects.pop(j)
                    changed = True
                    break
            if changed:
                break
    return [tuple(r) for r in rects]


def separate_icon(src, line):
    """"≡All" read as one word: the letters start after the first empty column that follows
    the icon. Moves the line's (and its first word's) left edge there; the icon stays untouched."""
    x0, y0, x1, y1 = int(line.icon_left), int(line.y0), int(line.x1 + 0.999), int(line.y1 + 0.999)
    if x1 - x0 < 4:
        return
    bg = src.getpixel((max(0, x0 - 2), max(0, y0 - 2)))
    clean = _column_profile(src, (x0, y0, x1, y1), bg, 40)
    k = 0
    while k < len(clean) and not clean[k]:      # the icon
        k += 1
    while k < len(clean) and clean[k]:          # the gap after it
        k += 1
    if 0 < k < len(clean):
        new_x0 = x0 + k
        line.x0 = new_x0
        if line.words:
            w = line.words[0]
            line.words[0] = (w[0], new_x0) + tuple(w[2:])
    line.icon_left = None


def draw_translations(target, src, blocks, translations, font_path=None, writer=None, show_text=True,
                      layout=None):
    """Paints over each block's original text on `target` (background colour taken from `src`)
    and writes the translation on the same spot: same baseline, the original font size whenever
    possible, never outside the frame of the original text. Returns the number of blocks drawn."""
    font_path = font_path if font_path is not None else find_font_path()   # font of the original
    writer = writer or DEFAULT_WRITER
    draw = ImageDraw.Draw(target)
    W, H = src.size
    jobs, infos = [], []
    for block in blocks:                       # an icon glued to the first word: find where letters begin
        for ln in block.lines:
            if ln.icon_left is not None:
                separate_icon(src, ln)
    # 1) look at every piece of text: colours, size, weight, frame
    for block, translated in zip(blocks, translations):
        if not translated or same_text(translated, block.text):
            continue                                   # already in the target language: leave it
        bx0, by0 = int(block.x0), int(block.y0)
        bx1, by1 = int(block.x1 + 0.999), int(block.y1 + 0.999)
        bg, fg, busy = estimate_colors(src, (max(0, bx0 - 1), max(0, by0 - 1), min(W, bx1 + 1), min(H, by1 + 1)))
        if bg == KEY_COLOR:     # that exact colour means "transparent" on the live overlay
            bg = (1, 2, 4)
        if fg == KEY_COLOR:
            fg = (1, 2, 4)
        s0 = original_font_size(block, font_path)
        frame, align = find_frame(src, block, blocks, bg, busy)
        uneven = busy or is_uneven(src, (bx0, by0, bx1, by1), bg, fg)
        outline = text_outline(src, (bx0, by0, bx1, by1), fg, bg)
        infos.append(dict(block=block, text=translated, bg=bg, fg=fg, busy=busy, s0=s0, frame=frame, align=align,
                          uneven=uneven,
                          bold=looks_bold(src, block, fg, bg, s0, font_path),
                          outline=outline,
                          stroke_for=(lambda size: max(1, size // 14)) if (busy or outline) else (lambda size: 0)))
    # 2) text that looked the same gets the same size, weight and narrowing
    strips, bands = [], []
    bars = menu_bars(infos, blocks)                   # menu bars first: one look per bar
    in_bar = {id(m) for bar in bars for m in bar}
    for bar in bars:
        bold = sum(m["bold"] for m in bar) * 2 > len(bar)
        s0 = sorted(m["s0"] for m in bar)[len(bar) // 2]
        for m in bar:
            m["bold"], m["s0"] = bold, s0
            m["face"] = writer.bold if bold else writer.regular
        moved, band = layout_run(bar, src, writer)
        strips += moved
        bands.append((band, bar[0]["bg"]))
    for group in style_groups([m for m in infos if id(m) not in in_bar]):
        bold = sum(m["bold"] for m in group) * 2 > len(group)
        for m in group:
            m["bold"] = bold
            m["face"] = writer.bold if bold else writer.regular
        in_rows = set()
        row_size = None
        for run in label_runs(group, blocks):          # menu bars: laid out again as a whole
            moved, band = layout_run(run, src, writer)
            strips += moved
            bands.append((band, run[0]["bg"]))
            in_rows.update(id(m) for m in run)
            row_size = min(row_size or 999, run[0]["font"].size)
        rest = [m for m in group if id(m) not in in_rows]
        for m in rest:
            if row_size:
                m["max_size"] = row_size                 # the same size as the menu bar
        if not rest:
            continue
        if len(rest) == 1 or not fit_group(rest, writer):
            for m in rest:
                cap = min(m["s0"], m.get("max_size", m["s0"]))
                m["font"], m["lines"], m["pitch"], m["condense"] = fit_translation(
                    m["text"], m["block"], m["frame"], m["face"], cap, writer, m["stroke_for"])
    # 3) place the lines
    for m in infos:
        block, fg, bg, busy, s0 = m["block"], m["fg"], m["bg"], m["busy"], m["s0"]
        frame, align, font, pitch, condense = m["frame"], m["align"], m["font"], m["pitch"], m["condense"]
        bx0 = int(block.x0)
        lines = [writer.shape(text) for text in m["lines"]]   # what is actually drawn
        stroke = m["stroke_for"](font.size)
        stroke_fill = m["outline"] or ((0, 0, 0) if _lum(fg) > 128 else (255, 255, 255))

        first = min(block.lines, key=lambda l: l.y0)
        if m.get("base") is not None:
            base = m["base"]                              # common baseline of a menu bar
        elif len(block.lines) == 1:
            base = baseline_of(first, s0)                 # stand on the old baseline
        else:
            base = first.y0 - font.getbbox("H", anchor="ls")[1]   # capitals start where the old ones did
        fx0, fy0, fx1, fy1 = frame
        placed = []
        for i, text in enumerate(lines):
            l, _, r, _ = font.getbbox(text, anchor="ls", stroke_width=stroke) if text else (0, 0, 0, 0)
            il, ir = l * condense, r * condense               # ink edges relative to the pen
            if m.get("row_x") is not None:
                x = m["row_x"]                                # menu bar laid out again
            elif align == "center":
                x = (fx0 + fx1) / 2 - (il + ir) / 2
            elif writer.rtl and len(lines) > 1:
                x = fx1 - ir                                  # right-to-left paragraphs: flush right
            else:
                x = bx0 - il if il < 0 else bx0
            if m.get("row_x") is None:
                x = max(fx0 - il, min(x, fx1 - ir))           # the letters never leave the frame
            placed.append((x, base + i * pitch, text))

        rects = []
        for ln in block.lines:                                # the original letters, with a margin
            ph, pv = max(1, int(ln.h * 0.12)), max(1, int(ln.h * 0.2))
            rect = (int(ln.x0) - ph, int(ln.y0) - pv, int(ln.x1 + 0.999) + ph, int(ln.y1 + 0.999) + pv)
            rects.append(grow_over_ink(src, rect, fg, bg, busy, max(2, int(ln.h * 0.6))))
        for x, y, text in placed:                             # wherever the new letters land
            rects.append(line_box(x, y, text, font, condense, stroke))
        jobs.append((rects, placed, font, fg, bg, condense, stroke, stroke_fill, m["uneven"], block.line_h))
        if layout is not None:     # where the new words are, for selecting them with the mouse
            layout[id(block)] = [(text, word_boxes(text, x, y, font, condense, writer)) for x, y, text in placed]

    for band, bg in bands:                            # 1) erase: menu bars as a whole …
        draw.rectangle(band, fill=bg)
    for rects, placed, font, fg, bg, condense, stroke, stroke_fill, busy, lh in jobs:   # … and every text
        if busy:   # picture or gradient behind the text: rebuild it piece by piece, not a flat rectangle
            from PIL import ImageFilter
            for rc in merge_rects(rects):
                rc = (max(0, rc[0]), max(0, rc[1]), min(W, rc[2]), min(H, rc[3]))
                if rc[2] <= rc[0] or rc[3] <= rc[1]:
                    continue
                patch = clean_background(src, rc)
                feather = 2
                mask = Image.new("L", (patch.width + 2 * feather, patch.height + 2 * feather), 0)
                ImageDraw.Draw(mask).rectangle((feather, feather, feather + patch.width - 1,
                                                feather + patch.height - 1), fill=255)
                mask = mask.filter(ImageFilter.BoxBlur(1))
                big = clean_background(src, (rc[0] - feather, rc[1] - feather, rc[2] + feather, rc[3] + feather))
                hard = Image.new("L", patch.size, 255)        # the old letters themselves: fully covered
                mask.paste(hard, (feather, feather))
                outer = (rc[0] - feather, rc[1] - feather, rc[2] + feather, rc[3] + feather)
                if big.size == mask.size and outer[0] >= 0 and outer[1] >= 0 and outer[2] <= W and outer[3] <= H:
                    # blend with the screenshot itself (not with whatever `target` holds — on the live
                    # overlay that is the transparent colour), then put the piece in place
                    piece = src.crop(outer)
                    piece.paste(big, (0, 0), mask)
                    target.paste(piece, outer[:2])
                else:
                    target.paste(patch, rc[:2])
        else:      # plain colour or a smooth gradient: blend each column from above to below
            for rc in merge_rects(rects):
                patch = smooth_fill(src, rc, bg)
                if patch is not None:
                    target.paste(patch, (max(0, int(rc[0])), max(0, int(rc[1]))))
    for strip, at in strips:                          # the icons and spaces of menu bars, moved
        target.paste(strip, at)
    if show_text:                                     # 2) then write: a later erase cannot cut a word
        for rects, placed, font, fg, bg, condense, stroke, stroke_fill, busy, lh in jobs:
            for x, y, text in placed:
                draw_line(target, x, y, text, font, fg, condense, stroke, stroke_fill)
    return len(jobs)


def render_translation(img, blocks, translations, font_path=None, writer=None, layout=None):
    """Full picture: the screenshot with every text replaced by its translation."""
    src = img.convert("RGB")
    out = src.copy()
    draw_translations(out, src, blocks, translations, font_path, writer, layout=layout)
    return out


def render_layer(img, blocks, translations, font_path=None, writer=None):
    """Live overlay: transparent (KEY_COLOR) everywhere except the patches with translations."""
    src = img.convert("RGB")
    out = Image.new("RGB", src.size, KEY_COLOR)
    draw_translations(out, src, blocks, translations, font_path, writer)
    return out


def taskbar_strips(mon):
    """The parts of this monitor that the Windows taskbar covers, in image coordinates:
    [(x0, y0, x1, y1)]. Empty when the taskbar is hidden or on another monitor."""
    if sys.platform != "win32" or not mon:
        return []
    with contextlib.suppress(Exception):
        class RECT(ctypes.Structure):
            _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                        ("right", ctypes.c_long), ("bottom", ctypes.c_long)]

        class MONITORINFO(ctypes.Structure):
            _fields_ = [("cbSize", ctypes.c_ulong), ("rcMonitor", RECT),
                        ("rcWork", RECT), ("dwFlags", ctypes.c_ulong)]

        user32 = ctypes.windll.user32
        area = RECT(mon["left"], mon["top"], mon["left"] + mon["width"], mon["top"] + mon["height"])
        handle = user32.MonitorFromRect(ctypes.byref(area), 2)          # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
            return []
        m, w = info.rcMonitor, info.rcWork
        W, H = mon["width"], mon["height"]
        ox, oy = mon["left"], mon["top"]
        strips = []
        if w.top > m.top:
            strips.append((0, 0, W, w.top - oy))
        if w.bottom < m.bottom:
            strips.append((0, w.bottom - oy, W, H))
        if w.left > m.left:
            strips.append((0, 0, w.left - ox, H))
        if w.right < m.right:
            strips.append((w.right - ox, 0, W, H))
        return strips
    return []


def _inside_strips(block, strips):
    """True if most of the block lies in one of the strips (the taskbar)."""
    area = max(1e-6, (block.x1 - block.x0) * (block.y1 - block.y0))
    for sx0, sy0, sx1, sy1 in strips:
        w = min(block.x1, sx1) - max(block.x0, sx0)
        h = min(block.y1, sy1) - max(block.y0, sy0)
        if w > 0 and h > 0 and w * h >= 0.3 * area:
            return True
    return False


LIVE_BOTTOM_BAND = 120   # px at the bottom of a monitor where live translations are never drawn
                         # (taskbar, the status lines and input bars of apps)


def align_lines(lines):
    """Evens out OCR jitter: pieces of one row get the same top and bottom, and lines whose left edges are almost
    equal (a column, a table, a list) get exactly the same left edge. Shifts are tiny (a few pixels) and the words
    move with their line, so text lands on a straight grid."""
    def shift(ln, dx=0.0, dy=0.0):
        ln.x0 += dx
        ln.x1 += dx
        ln.y0 += dy
        ln.y1 += dy
        ln.words = [(t, a + dx, b + dy, c + dx, d + dy) for (t, a, b, c, d) in ln.words]

    rows = []
    for ln in sorted(lines, key=lambda l: (l.y0 + l.y1) / 2):
        for row in rows:
            ref = row[0]
            tol = 0.3 * min(ref.h, ln.h)
            if abs((ref.y0 + ref.y1) / 2 - (ln.y0 + ln.y1) / 2) <= tol and abs(ref.h - ln.h) <= 0.35 * max(ref.h, ln.h):
                row.append(ln)
                break
        else:
            rows.append([ln])
    for row in rows:                      # one row — one baseline
        if len(row) > 1:
            top = sorted(l.y0 for l in row)[len(row) // 2]
            bottom = sorted(l.y1 for l in row)[len(row) // 2]
            for l in row:
                dy = ((top + bottom) - (l.y0 + l.y1)) / 2
                if abs(dy) <= 0.3 * l.h:
                    shift(l, dy=dy)
    cols = []
    for ln in sorted(lines, key=lambda l: l.x0):     # one column — one left edge
        for col in cols:
            if abs(col[0].x0 - ln.x0) <= max(2.0, 0.25 * min(col[0].h, ln.h)):
                col.append(ln)
                break
        else:
            cols.append([ln])
    for col in cols:
        if len(col) > 1:
            x = sorted(l.x0 for l in col)[len(col) // 2]
            for l in col:
                shift(l, dx=x - l.x0)
    return lines


def analyze(img, lang_tag, ocr=None, letters_only=True, mon=None, bottom_band=0):
    """OCR + grouping into paragraphs. letters_only: drop pieces without letters (numbers alone
    need no translation; for copying text everything is kept — phone numbers included).
    mon: the monitor the image comes from; text on the taskbar is left out."""
    lines = align_lines([l for l in (ocr or ocr_image)(img, lang_tag) if l.text.strip()])
    blocks = group_blocks(lines)
    strips = taskbar_strips(mon)
    if strips:
        blocks = [b for b in blocks if not _inside_strips(b, strips)]
    if bottom_band:                                  # nothing is drawn in the bottom band
        cut = img.height - bottom_band
        blocks = [b for b in blocks if (b.y0 + b.y1) / 2 < cut]
    return [b for b in blocks if needs_translation(b.text)] if letters_only else blocks


class TranslationCache:
    """Remembers translations, so in live mode only new text goes to Google."""

    def __init__(self, target, translate=translate_texts, limit=5000):
        self.target, self._translate, self.limit = target, translate, limit
        self.data = {}
        self.lock = threading.Lock()

    def set_target(self, target):
        with self.lock:
            if target != self.target:
                self.target = target
                self.data.clear()

    def translate(self, texts):
        with self.lock:
            target = self.target
            missing = list(dict.fromkeys(t for t in texts if t not in self.data))
        fresh = {}
        if missing:
            fresh = dict(zip(missing, self._translate(missing, target)))
            with self.lock:
                if self.target == target:       # the language was not switched meanwhile
                    if len(self.data) > self.limit:
                        self.data.clear()
                    self.data.update({k: v for k, v in fresh.items() if v is not None})
        with self.lock:
            return [fresh[t] if t in fresh else self.data.get(t) for t in texts]


# Names, brands and abbreviations are kept as they are: a translator turns "Claude" into a person's
# name, "EN" into "Эни". The word is swapped for {0}, {1}... before translation and put back after.
KEEP_WORDS = {
    "amazon", "alexa", "kindle", "claude", "google", "youtube", "windows", "microsoft", "chrome",
    "firefox", "fitbit", "apple", "iphone", "ipad", "netflix", "excel", "powerpoint", "outlook",
    "telegram", "whatsapp", "facebook", "instagram", "tiktok", "github", "python", "playstation",
    "xbox", "nintendo", "steam", "spotify", "paypal", "ebay", "etsy", "shopify", "wordpress",
    "skype", "discord", "linux", "android", "ios", "bluetooth", "wi-fi", "wifi", "usb", "hdmi",
    "pdf", "ok",
}
ENGLISH_CAPS = {  # ordinary English words that are written in capitals on sale banners and menus
    "NEW", "SALE", "BEST", "FREE", "NOW", "TOP", "HOT", "OFF", "ALL", "BUY", "SHOP", "GO", "UP",
    "DOWN", "OUR", "YOUR", "NOT", "AND", "THE", "FOR", "SEE", "MORE", "LESS", "NO", "YES", "TOTAL",
    "NEXT", "SAVE", "DEAL", "DEALS", "HERE", "WIN", "NEWS", "HOME", "MENU", "SEARCH", "LOGIN",
}
PROTECT_RE = re.compile(r"[A-Za-z][A-Za-z0-9\-]*")


def keep_word(word):
    if word.lower() in KEEP_WORDS:
        return True
    if word.isupper() and 2 <= len(word) <= 4 and word not in ENGLISH_CAPS:
        return True                                   # EN, ES, TV, SSD ...
    return bool(re.search(r"[a-z][A-Z]", word))       # iPhone, YouTube, PowerShell


def protect_names(text):
    """(text with the names replaced by {0}, {1} ..., the names in order)."""
    if "{" in text or "}" in text:
        return text, []
    kept = []

    def swap(match):
        word = match.group(0)
        if not keep_word(word):
            return word
        kept.append(word)
        return "{%d}" % (len(kept) - 1)

    return PROTECT_RE.sub(swap, text), kept


def restore_names(translated, kept):
    """Puts the names back. None when a placeholder was lost (the caller translates again)."""
    if translated is None or not kept:
        return translated
    for i in range(len(kept)):
        if translated.count("{%d}" % i) != 1:
            return None
    for i, word in enumerate(kept):
        translated = translated.replace("{%d}" % i, word)
    return translated


def translate_keeping_names(texts, target, translate):
    """translate(texts, target) with the names kept exactly as written in the source."""
    prepared = [protect_names(t) for t in texts]
    outs = translate([p for p, _ in prepared], target)
    results, again = [], []
    for i, (out, (_, kept)) in enumerate(zip(outs, prepared)):
        fixed = restore_names(out, kept)
        if fixed is None and out is not None:
            again.append(i)
        results.append(fixed if fixed is not None or out is None else None)
    if again:                                         # a placeholder was lost: plain translation
        for i, out in zip(again, translate([texts[i] for i in again], target)):
            results[i] = out
    return results


def translate_screens(shots, lang_tag, cache, ocr=None, bottom_band=0):
    """shots: [(image, monitor)]. Returns [(image, monitor, blocks, translations)], one Google
    round-trip for all monitors together."""
    analyzed = [(img, mon, analyze(img, lang_tag, ocr, mon=mon, bottom_band=bottom_band))
                for img, mon in shots]
    texts = [b.text for _, _, blocks in analyzed for b in blocks]
    translated = cache.translate(texts) if texts else []
    out, k = [], 0
    for img, mon, blocks in analyzed:
        out.append((img, mon, blocks, translated[k:k + len(blocks)]))
        k += len(blocks)
    return out


def translate_screenshot(img, lang_tag, target, ocr=None, translate=translate_texts):
    """Pipeline for one image. Returns (translated image or None if there is no text, info)."""
    (_, _, blocks, translations), = translate_screens([(img, None)], lang_tag,
                                                      TranslationCache(target, translate), ocr)
    if not blocks:
        return None, "no text"
    return render_translation(img, blocks, translations, writer=Writer(target)), f"blocks: {len(blocks)}"


# ---------------------------------------------------------------- selecting and copying text
@dataclass
class Unit:
    """A word (or a Chinese/Japanese character) on the screen that can be selected."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    line: int          # number of the line it belongs to
    sep: str = " "     # what follows it when copied: " ", "" or "\n" (end of a paragraph)


def reading_order(blocks):
    """Blocks top to bottom; blocks on the same row left to right."""
    rows = []
    for b in sorted(blocks, key=lambda b: b.y0):
        for row in rows:
            ref = row[0]
            if min(ref.y1, b.y1) - max(ref.y0, b.y0) > 0.5 * min(ref.line_h, b.line_h):
                row.append(b)
                break
        else:
            rows.append([b])
    return [b for row in rows for b in sorted(row, key=lambda b: b.x0)]


def _is_cjk(word):
    letters = [c for c in word if c.isalpha()]
    return bool(letters) and all(char_script(c) in ("han", "kana") for c in letters)


def selection_units(blocks, translations=None, layout=None):
    """All selectable words of a screen in reading order. Where a translation was drawn
    (layout from draw_translations) its words are used, elsewhere the recognized original."""
    layout = layout or {}
    units, line_no = [], 0
    for block in reading_order(blocks):
        translated = id(block) in layout
        if translated:   # lines were wrapped by us: inside a paragraph they are joined with spaces
            lines = [words for _, words in layout[id(block)]]
        else:            # the screen's own lines: copied line by line, as they are shown
            lines = [ln.words or [(ln.text, ln.x0, ln.y0, ln.x1, ln.y1)]
                     for ln in sorted(block.lines, key=lambda l: (l.y0, l.x0))]
        for li, words in enumerate(lines):
            for wi, (text, x0, y0, x1, y1) in enumerate(words):
                last_in_line, last_line = wi == len(words) - 1, li == len(lines) - 1
                if last_in_line and (last_line or not translated):
                    sep = "\n"
                elif _is_cjk(text) and (last_in_line or _is_cjk(words[wi + 1][0])):
                    sep = ""
                else:
                    sep = " "
                units.append(Unit(text, x0, y0, x1, y1, line_no, sep))
            line_no += 1
    return units


def copy_text(units, i, j):
    """Text of units i..j (inclusive) as it should land in the clipboard."""
    if not units:
        return ""
    i, j = sorted((max(0, i), min(len(units) - 1, j)))
    out = "".join(u.text + u.sep for u in units[i:j + 1])
    return out.strip()


def unit_at(units, x, y):
    """Index of the unit under (x, y), or of the nearest one; None if there are none."""
    best, best_d = None, None
    for k, u in enumerate(units):
        dx = max(u.x0 - x, 0, x - u.x1)
        dy = max(u.y0 - y, 0, y - u.y1)
        d = dx * dx + 4 * dy * dy          # prefer the same line
        if best_d is None or d < best_d:
            best, best_d = k, d
            if d == 0:
                break
    return best


def line_range(units, k):
    line = units[k].line
    idx = [i for i, u in enumerate(units) if u.line == line]
    return idx[0], idx[-1]


EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.UNICODE)
URL_RE = re.compile(r"(?:https?://|www\.)\S+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|org|info|biz|io|eu|pl|ru|ua|by|kz|"
                    r"de|es|fr|it|uk|pt|cz|sk|tr|nl|be|at|ch|se|no|dk|fi|gov|edu|app|dev)\b(?:/\S*)?", re.I)
PHONE_RE = re.compile(r"(?<![\w@/:.])\+?\(?\d[\d\s().\-]{5,}\d(?![\w@:])")
DATE_RE = re.compile(r"\b\d{1,4}[./-]\d{1,2}[./-]\d{2,4}\b")     # 09.10.2026, 2026-10-09


def find_smart_items(units):
    """Phone numbers, e-mails and links among the units: [(kind, text, first, last)].
    A click on one copies it whole."""
    items, used = [], set()
    # text of each line with the character span of every unit
    lines = {}
    for k, u in enumerate(units):
        lines.setdefault(u.line, []).append(k)
    for _, idx in sorted(lines.items()):
        text, spans = "", []
        for k in idx:
            start = len(text)
            text += units[k].text
            spans.append((start, len(text), k))
            text += " "
        for kind, rx in (("email", EMAIL_RE), ("url", URL_RE), ("phone", PHONE_RE)):
            for m in rx.finditer(text):
                value = m.group().strip().rstrip(".,;:)")
                if kind == "phone":
                    digits = sum(c.isdigit() for c in value)
                    if not 7 <= digits <= 15 or DATE_RE.search(value):
                        continue
                ks = [k for a, b, k in spans if a < m.start() + len(value) and b > m.start()]
                if not ks or any(k in used for k in ks):
                    continue
                used.update(ks)
                items.append((kind, value, ks[0], ks[-1]))
    return items


def key_of(mon):
    return (mon["left"], mon["top"], mon["width"], mon["height"])


def _overlap_block(a, b):
    return min(a.x1, b.x1) - max(a.x0, b.x0) > 0 and min(a.y1, b.y1) - max(a.y0, b.y0) > 0


# ---------------------------------------------------------------- live mode: noticing changes on the screen
THUMB_CELL = 24          # one thumbnail pixel = a 24×24 square of the screen


def screen_thumb(img):
    """Small grey copy of a screenshot for cheap comparisons."""
    w, h = max(1, img.width // THUMB_CELL), max(1, img.height // THUMB_CELL)
    return img.convert("L").resize((w, h), Image.Resampling.BOX)


def text_cells(size, blocks):
    """Thumbnail-sized mask of the places where translations are shown."""
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    for b in blocks:
        d.rectangle((int(b.x0 // THUMB_CELL), int(b.y0 // THUMB_CELL),
                     int(b.x1 // THUMB_CELL), int(b.y1 // THUMB_CELL)), fill=255)
    return mask


def _count(mask):
    return mask.histogram()[255] if mask.mode == "L" else 0


def screen_change(old, new, cells):
    """Compares two thumbnails of one monitor. Returns "none", "change" (something changed —
    translate again, the shown translation may stay meanwhile) or "scroll" (the text under the
    translations moved — hide them at once, they would be in the wrong places)."""
    if old is None or old.size != new.size:
        return "change"
    changed = ImageChops.difference(old, new).point(lambda v: 255 if v > 12 else 0)
    n_changed = _count(changed)
    if n_changed == 0:
        return "none"
    n_text = _count(cells) if cells is not None else 0
    if n_text:
        moved = _count(ImageChops.multiply(changed, cells))
        if moved >= 0.3 * n_text or (moved and n_changed >= 0.25 * new.width * new.height):
            return "scroll"
    return "change"


# ---------------------------------------------------------------- screen, windows, hotkeys
def grab_all_monitors():
    """Screenshots of every monitor: [(PIL image, monitor dict with left/top/width/height)]."""
    import mss
    out = []
    with mss.mss() as sct:
        for mon in sct.monitors[1:] or sct.monitors[:1]:
            shot = sct.grab(mon)
            out.append((Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX"), dict(mon)))
    return out


def _hwnd(win):
    win.update_idletasks()
    return int(win.wm_frame(), 16)


def exclude_from_capture(win):
    """Hides our window from screenshots (it stays visible on the monitor), so the program
    never reads its own translations. Windows 10 2004+. Returns True on success."""
    if sys.platform != "win32":
        return False
    with contextlib.suppress(Exception):
        return bool(ctypes.windll.user32.SetWindowDisplayAffinity(_hwnd(win), 0x11))  # WDA_EXCLUDEFROMCAPTURE
    return False


# ---- screenshots with the translation on them
# The live translation is hidden from screenshots (otherwise the program would read its own
# text), so Windows screenshots (PrtScr, Win+PrtScr, Win+Shift+S, Snipping Tool) show the
# original. The program does not fight the screenshot tools. Instead it waits for the finished
# picture — in the clipboard or in the "Screenshots" folder — finds where on the screen that
# picture was taken (pixel by pixel) and paints the translation that was shown there onto it.
VK_PRINT, VK_KEY_S, VK_LWIN, VK_RWIN, VK_ESCAPE = 0x2C, 0x53, 0x5B, 0x5C, 0x1B
VK_SHIFTS = {0x10, 0xA0, 0xA1}
SHOT_WAIT = 8.0             # after a screenshot key the live translation holds still (snip selection)
SHOT_KEEP = 60.0            # a translation that left the screen can still be matched this long
SHOT_MEMORY = 160_000_000   # bytes of remembered screens, at most
SHOT_MATCH = 0.75           # share of matching sample pixels needed to accept a position ...
SHOT_MATCH_SURE = 0.25      # ... or this much, when several pieces of rows matched there exactly
SHOT_VOTES_SURE = 3         # (a video or animation may have changed the rest)
SNIP_PROCESSES = {"screenclippinghost.exe", "snippingtool.exe", "screensketch.exe"}
SHOT_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp"}


class ScreenshotKeys:
    """Only watches (never blocks) the keys that start a screenshot, so the live translation can
    hold still while the user selects an area. The keys always reach Windows."""

    def __init__(self, on_key):
        self.on_key, self.held = on_key, set()

    def feed(self, msg, vk, flags=0):
        if msg in (0x0101, 0x0105):                      # key up
            self.held.discard(vk)
            return
        if msg not in (0x0100, 0x0104) or vk in self.held:   # not a press, or a held key repeating
            return
        self.held.add(vk)
        win, shift = bool(self.held & {VK_LWIN, VK_RWIN}), bool(self.held & VK_SHIFTS)
        if vk == VK_PRINT:
            self.on_key("print")
        elif vk == VK_KEY_S and win and shift:
            self.on_key("snip")
        elif vk == VK_ESCAPE:
            self.on_key("escape")


def layer_mask(layer):
    """255 where the live layer has translation pixels, 0 where it is transparent (KEY_COLOR)."""
    return _diff_map(layer, (0, 0) + layer.size, KEY_COLOR).point(lambda v: 255 if v else 0)


class ShotScene:
    """One set of live translations as it was shown: the screen under it (as screenshots see it)
    and the translation layers, per monitor."""

    def __init__(self, frames):                  # [(monitor, screen without translation, layer)]
        self.frames = frames
        self.gone = None                         # time.monotonic() when it left the screen
        self._virtual = None
        self.left = min(m["left"] for m, _, _ in frames)
        self.top = min(m["top"] for m, _, _ in frames)
        self.width = max(m["left"] + m["width"] for m, _, _ in frames) - self.left
        self.height = max(m["top"] + m["height"] for m, _, _ in frames) - self.top

    @property
    def nbytes(self):
        return sum(img.width * img.height * 6 for _, img, _ in self.frames)

    def virtual(self):
        """(screen, layer) of all monitors together, as one picture each."""
        if self._virtual is None:
            if len(self.frames) == 1:
                _, img, layer = self.frames[0]
                self._virtual = (img, layer)
            else:
                base = Image.new("RGB", (self.width, self.height), (0, 0, 0))
                layer = Image.new("RGB", (self.width, self.height), KEY_COLOR)
                for mon, img, lay in self.frames:
                    at = (mon["left"] - self.left, mon["top"] - self.top)
                    base.paste(img, at)
                    layer.paste(lay, at)
                self._virtual = (base, layer)
        return self._virtual

    def sizes(self):
        """Picture sizes a whole-screen screenshot of this scene would have, with their positions."""
        out = {(self.width, self.height): (0, 0)}
        for mon, _, _ in self.frames:
            out.setdefault((mon["width"], mon["height"]), (mon["left"] - self.left, mon["top"] - self.top))
        return out


def match_score(shot, base, off, grid=24):
    """Share of sample pixels of `shot` equal (±16) to `base` at offset `off`."""
    sp, bp = shot.load(), base.load()
    ox, oy = off
    w, h = shot.size
    good = total = 0
    for i in range(grid):
        y = min(h - 1, int((i + 0.5) * h / grid))
        for j in range(grid):
            x = min(w - 1, int((j + 0.5) * w / grid))
            a, b = sp[x, y], bp[ox + x, oy + y]
            total += 1
            good += max(abs(a[0] - b[0]), abs(a[1] - b[1]), abs(a[2] - b[2])) <= 16
    return good / total if total else 0.0


def find_in_screen(shot, base, hints=()):
    """Where in `base` (the screen) the picture `shot` was taken: ((x, y), score, exact row
    pieces found there) or None.
    Rows of the shot are looked up byte by byte in the screen (fast, done in C), then the best
    positions are confirmed on a grid of sample pixels."""
    W, H = base.size
    w, h = shot.size
    if w > W or h > H or w < 8 or h < 8:
        return None
    sb, bb = shot.tobytes(), base.tobytes()
    votes = {}
    for off in hints:
        if 0 <= off[0] <= W - w and 0 <= off[1] <= H - h:
            votes[off] = votes.get(off, 0) + 100
    seg = min(48, w)
    rows = sorted({min(h - 1, int(i * h / 24)) for i in range(1, 24)}, key=lambda y: abs(y - h / 2))
    for y in rows:                                   # rows from the middle outwards
        row = sb[y * w * 3:(y + 1) * w * 3]
        for fx in (0.5, 0.15, 0.85, 0.32, 0.68):
            x = min(w - seg, max(0, int(fx * w) - seg // 2))
            piece = row[x * 3:(x + seg) * 3]
            if len({piece[i:i + 3] for i in range(0, len(piece), 3)}) < 6:
                continue                         # a plain stretch would match everywhere
            pos, n = bb.find(piece), 0
            while pos != -1 and n < 40:
                if pos % 3 == 0:
                    by, bx = divmod(pos // 3, W)
                    off = (bx - x, by - y)
                    if bx + seg <= W and 0 <= off[0] <= W - w and 0 <= off[1] <= H - h:
                        votes[off] = votes.get(off, 0) + 1
                pos, n = bb.find(piece, pos + 1), n + 1
        if votes and max(votes.values()) % 100 >= 6:
            break
    best = None
    for off in sorted(votes, key=votes.get, reverse=True)[:12]:
        score = match_score(shot, base, off)
        if best is None or score > best[1]:
            best = (off, score, votes[off] % 100)
    return best


def shot_matches(found):
    return bool(found) and (found[1] >= SHOT_MATCH or (found[2] >= SHOT_VOTES_SURE and found[1] >= SHOT_MATCH_SURE))


def add_translation_to_shot(shot, scenes):
    """The screenshot `shot` with the live translation painted on it, or None when it does not
    come from a screen with a translation (then it stays as it is). scenes: newest first."""
    shot = shot.convert("RGB")
    best = None
    for scene in scenes:
        base, layer = scene.virtual()
        hint = scene.sizes().get(shot.size)
        found = find_in_screen(shot, base, [hint] if hint else ())
        if shot_matches(found) and (best is None or found[1] > best[1] + 0.02):
            best = (found[0], found[1], layer)
            if found[1] >= 0.97:
                break
    if best is None:
        return None
    (ox, oy), _, layer = best
    part = layer.crop((ox, oy, ox + shot.width, oy + shot.height))
    mask = layer_mask(part)
    if mask.getbbox() is None:
        return None                              # no translation in that part of the screen
    out = shot.copy()
    out.paste(part, (0, 0), mask)
    return out


# -- the Windows clipboard
def clipboard_seq():
    if sys.platform != "win32":
        return 0
    return ctypes.windll.user32.GetClipboardSequenceNumber()


def clipboard_has_image():
    if sys.platform != "win32":
        return False
    u32 = ctypes.windll.user32
    png = u32.RegisterClipboardFormatW("PNG")
    return any(u32.IsClipboardFormatAvailable(f) for f in (8, 17, 2, png))   # DIB, DIBV5, BITMAP, PNG


def clipboard_owner_process():
    """File name (lower case) of the program that put the current clipboard content, or ""."""
    if sys.platform != "win32":
        return ""
    with contextlib.suppress(Exception):
        from ctypes import wintypes
        u32, k32 = ctypes.windll.user32, ctypes.windll.kernel32
        u32.GetClipboardOwner.restype = wintypes.HWND
        hwnd = u32.GetClipboardOwner()
        if not hwnd:
            return ""
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        k32.OpenProcess.restype = wintypes.HANDLE
        handle = k32.OpenProcess(0x1000, False, pid.value)          # QUERY_LIMITED_INFORMATION
        if not handle:
            return ""
        try:
            buf, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
            if k32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name.lower()
        finally:
            k32.CloseHandle(handle)
    return ""


def clipboard_image():
    """The picture in the clipboard (RGB) or None."""
    with contextlib.suppress(Exception):
        from PIL import ImageGrab
        for _ in range(5):
            try:
                img = ImageGrab.grabclipboard()
            except OSError:                      # the clipboard is busy for a moment
                time.sleep(0.1)
                continue
            if isinstance(img, Image.Image):
                img.load()
                return img.convert("RGB")
            return None
    return None


def image_to_clipboard(img):
    """Puts a picture into the Windows clipboard (paste with Ctrl+V anywhere): as a bitmap and
    as PNG, like the Snipping Tool does."""
    if sys.platform != "win32":
        return False
    import io
    from ctypes import wintypes
    k32, u32 = ctypes.windll.kernel32, ctypes.windll.user32
    k32.GlobalAlloc.restype, k32.GlobalAlloc.argtypes = ctypes.c_void_p, [wintypes.UINT, ctypes.c_size_t]
    k32.GlobalLock.restype, k32.GlobalLock.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    k32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    k32.GlobalFree.argtypes = [ctypes.c_void_p]
    u32.OpenClipboard.argtypes = [wintypes.HWND]
    u32.SetClipboardData.restype, u32.SetClipboardData.argtypes = ctypes.c_void_p, [wintypes.UINT, ctypes.c_void_p]
    u32.CreateWindowExW.restype = wintypes.HWND
    u32.CreateWindowExW.argtypes = [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                                    ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                                    wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID]
    u32.DestroyWindow.argtypes = [wintypes.HWND]

    def global_copy(data):
        handle = k32.GlobalAlloc(0x0002, len(data))             # GMEM_MOVEABLE
        ptr = k32.GlobalLock(handle)
        ctypes.memmove(ptr, data, len(data))
        k32.GlobalUnlock(handle)
        return handle

    img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "BMP")
    dib = buf.getvalue()[14:]                                   # CF_DIB = the BMP without its file header
    buf = io.BytesIO()
    img.save(buf, "PNG", compress_level=1)
    png = buf.getvalue()
    # the clipboard needs an owner window, otherwise SetClipboardData fails (a hidden one is enough)
    owner = u32.CreateWindowExW(0, "STATIC", None, 0, 0, 0, 0, 0, None, None, None, None)
    for _ in range(20):
        if u32.OpenClipboard(owner):
            break
        time.sleep(0.05)
    else:
        if owner:
            u32.DestroyWindow(owner)
        return False
    try:
        u32.EmptyClipboard()
        ok = False
        for fmt, data in ((8, dib), (u32.RegisterClipboardFormatW("PNG"), png)):
            handle = global_copy(data)
            if u32.SetClipboardData(fmt, handle):
                ok = True                                       # the clipboard owns the memory now
            else:
                k32.GlobalFree(handle)
        return ok
    finally:
        u32.CloseClipboard()
        if owner:
            u32.DestroyWindow(owner)


def screenshots_folder():
    """Windows "Pictures > Screenshots" folder (wherever the user moved it)."""
    if sys.platform == "win32":
        with contextlib.suppress(Exception):
            from ctypes import wintypes

            class GUID(ctypes.Structure):
                _fields_ = [("d1", wintypes.DWORD), ("d2", wintypes.WORD), ("d3", wintypes.WORD),
                            ("d4", ctypes.c_ubyte * 8)]

            folder_id = GUID(0xB7BEDE81, 0xDF94, 0x4682,
                             (ctypes.c_ubyte * 8)(0xA7, 0xD8, 0x57, 0xA5, 0x26, 0x20, 0xB8, 0x6F))
            path = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None, ctypes.byref(path)) == 0:
                result = Path(path.value)
                ctypes.windll.ole32.CoTaskMemFree(path)
                return result
    return Path.home() / "Pictures" / "Screenshots"


class ShotWatcher:
    """Notices new screenshots — in the clipboard and in the Screenshots folder — and paints
    the live translation onto them. Runs in its own thread (run())."""

    def __init__(self, scenes, recent_key, on_done, folder=None):
        self.scenes = scenes            # () -> [ShotScene], newest first; [] = no translation to add
        self.recent_key = recent_key    # () -> was a screenshot key pressed a moment ago?
        self.on_done = on_done          # (where) -> None, after a screenshot got the translation
        self.folder = Path(folder) if folder is not None else screenshots_folder()
        self.started = time.time()
        self.seen, self.failures = {}, {}
        self.dir_mtime, self.pending = None, False    # the folder is listed again only when it changed
        self.last_seq = self.own_seq = clipboard_seq()
        for p in self._files():         # pictures that were there before: never touched
            with contextlib.suppress(OSError):
                self.seen[p.name] = p.stat().st_mtime

    def _files(self):
        with contextlib.suppress(OSError):
            return [p for p in self.folder.iterdir() if p.suffix.lower() in SHOT_SUFFIXES and p.is_file()]
        return []

    def check_clipboard(self):
        seq = clipboard_seq()
        if seq == self.last_seq:
            return False
        self.last_seq = seq
        if seq == self.own_seq or not clipboard_has_image():
            return False
        scenes = self.scenes()
        if not scenes:
            return False
        img = clipboard_image()
        if img is None:
            return False
        whole_screen = any(img.size in s.sizes() for s in scenes)
        if not (whole_screen or self.recent_key() or clipboard_owner_process() in SNIP_PROCESSES):
            return False                # a picture copied from a page or a document: not ours to change
        out = add_translation_to_shot(img, scenes)
        if out is None or not image_to_clipboard(out):
            return False
        self.last_seq = self.own_seq = clipboard_seq()
        self.on_done("clipboard")
        return True

    def check_folder(self):
        try:
            dir_mtime = self.folder.stat().st_mtime
        except OSError:
            return False
        if dir_mtime == self.dir_mtime and not self.pending:
            return False
        self.dir_mtime, self.pending = dir_mtime, False
        now, done = time.time(), False
        for p in self._files():
            try:
                mtime = p.stat().st_mtime
            except OSError:
                continue
            if self.seen.get(p.name) == mtime:
                continue
            if now - mtime < 0.4:                 # still being written: look again in a moment
                self.pending = True
                continue
            scenes = self.scenes() if mtime >= self.started else []
            if not scenes:
                self.seen[p.name] = mtime
                continue
            try:
                with Image.open(p) as im:
                    im.load()
                    fmt, img = im.format, im.convert("RGB")
            except Exception:  # noqa: BLE001 — the screenshot tool may still hold the file
                self.failures[p.name] = self.failures.get(p.name, 0) + 1
                if self.failures[p.name] > 20:
                    self.seen[p.name] = mtime
                else:
                    self.pending = True
                continue
            self.seen[p.name] = mtime
            out = add_translation_to_shot(img, scenes)
            if out is None:
                continue
            try:
                out.save(p, format=fmt or "PNG", **({"quality": 95} if fmt == "JPEG" else {}))
                self.seen[p.name] = p.stat().st_mtime
            except OSError:
                continue
            self.on_done(p.name)
            done = True
        return done

    def run(self, keep_going=lambda: True):
        tick = 0
        while keep_going():
            with contextlib.suppress(Exception):
                self.check_clipboard()
            if tick % 3 == 0:
                with contextlib.suppress(Exception):
                    self.check_folder()
            tick += 1
            time.sleep(0.15)


def make_click_through(win):
    """Mouse clicks go through the window to whatever is under it; it never takes focus."""
    if sys.platform != "win32":
        return
    with contextlib.suppress(Exception):
        hwnd = _hwnd(win)
        user32 = ctypes.windll.user32
        GWL_EXSTYLE = -20
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style |= 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000  # LAYERED|TRANSPARENT|TOOLWINDOW|NOACTIVATE
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)


VK_ESCAPE = 0x1B


def start_hotkey_listener(handlers, shot_keys=None, escape=None):
    """Global hotkeys {virtual-key code: callback}. On Windows the keys are also swallowed,
    so the active window (game, player) does not react to them. shot_keys: a ScreenshotKeys
    that only watches the screenshot keys (they always reach Windows)."""
    from pynput import keyboard

    listener = None

    def win32_filter(msg, data):
        if data.vkCode == VK_ESCAPE:            # passive: Esc always reaches the active window
            if escape is not None and msg in (0x0100, 0x0104):
                with contextlib.suppress(Exception):
                    escape()
            if shot_keys is not None:
                with contextlib.suppress(Exception):
                    shot_keys.feed(msg, data.vkCode, getattr(data, "flags", 0))
            return True
        handler = handlers.get(data.vkCode)
        if handler is None:
            if shot_keys is not None:
                with contextlib.suppress(Exception):   # an error here would stop the whole listener
                    shot_keys.feed(msg, data.vkCode, getattr(data, "flags", 0))
            return True
        if msg in (0x0100, 0x0104):          # WM_KEYDOWN, WM_SYSKEYDOWN
            handler()
        if SUPPRESS_HOTKEYS and hasattr(listener, "suppress_event"):
            listener.suppress_event()
        return False                          # never pass the hotkey on to on_press

    names = {VK_SNAPSHOT: "f9", VK_LIVE: "f8"}

    def on_press(key):                        # non-Windows fallback
        for vk, handler in handlers.items():
            if key == getattr(keyboard.Key, names.get(vk, ""), None):
                handler()

    if sys.platform == "win32":
        listener = keyboard.Listener(win32_event_filter=win32_filter)
    else:
        listener = keyboard.Listener(on_press=on_press)
    listener.daemon = True
    listener.start()
    return listener


# ---------------------------------------------------------------- interface languages
LANG_DIR = resource_path("stlang")
UI_ORDER = ("en", "ru", "uk", "be", "kk", "uz", "az", "hy", "ka", "es", "pt", "fr", "de", "it", "nl",
            "pl", "cs", "sk", "sl", "hr", "sr", "bg", "ro", "hu", "el", "tr", "he", "ar", "fa", "ur",
            "hi", "bn", "th", "vi", "id", "ms", "tl", "zh-CN", "zh-TW", "ja", "ko", "sv", "no", "da",
            "fi", "et", "lv", "lt", "ca", "sw")
RTL_LANGS = {"ar", "he", "fa", "ur"}
_strings = {}


def read_lang_file(code):
    try:
        return json.loads((LANG_DIR / f"{code}.json").read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def ui_languages():
    """[(code, native name)] of the interface languages installed next to the program."""
    out = []
    for code in UI_ORDER:
        name = read_lang_file(code).get("_name")
        if name:
            out.append((code, name))
    return out or [("en", "English")]


def set_ui_language(code):
    """Loads the interface strings; English fills any gaps."""
    _strings.clear()
    _strings.update(read_lang_file("en"))
    if code != "en":
        _strings.update({k: v for k, v in read_lang_file(code).items() if v})


def tr(key, **values):
    text = _strings.get(key, key)
    try:
        return text.format(snap=SNAPSHOT_KEY, live=LIVE_KEY, **values)
    except (KeyError, IndexError, ValueError):
        return text


def normalize_lang_code(raw):
    """'ru_RU' / 'zh_TW' / 'nb-NO' / 'zhcn' -> one of UI_ORDER, or None."""
    if not raw:
        return None
    raw = str(raw).replace("-", "_").strip()
    low = raw.lower()
    if low in ("zhcn", "zh_cn", "zh_hans", "zh_sg") or low.startswith("zh_hans"):
        return "zh-CN"
    if low in ("zhtw", "zh_tw", "zh_hk", "zh_mo", "zh_hant") or low.startswith("zh_hant"):
        return "zh-TW"
    base = low.split("_")[0]
    if base == "zh":
        return "zh-CN"
    base = {"nb": "no", "nn": "no", "fil": "tl", "iw": "he"}.get(base, base)
    return base if base in UI_ORDER else None


def windows_ui_language():
    if sys.platform != "win32":
        return None
    with contextlib.suppress(Exception):
        import locale
        lcid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        return normalize_lang_code(locale.windows_locale.get(lcid))
    return None


def installer_language():
    """The language chosen in the installer (written to install.ini next to the .exe)."""
    import configparser
    ini = Path(sys.executable).parent / "install.ini" if getattr(sys, "frozen", False) else None
    if ini is None or not ini.exists():
        return None
    cfg = configparser.ConfigParser()
    with contextlib.suppress(Exception):
        cfg.read(ini, encoding="utf-8")
        return normalize_lang_code(cfg.get("ui", "language", fallback=None))
    return None


def seed_shared_language(config):
    """First start inside Super Translation Panacea: the menu language chosen there is used here too
    (no "choose your language" question)."""
    if config.get("native_lang"):
        return
    code = None
    with contextlib.suppress(Exception):
        from sv.config import Config
        code = normalize_lang_code(Config.load().get("ui_lang"))
    if code and code in {c for c, _ in ui_languages()}:
        config.update({"native_lang": code, "ui_lang": code, "target_lang": code})
        save_config(config)


def back_to_menu():
    """Asks the main program (same .exe, local server) to show the 4-program menu."""
    def work():
        with contextlib.suppress(Exception):
            req = urllib.request.Request("http://127.0.0.1:47831/app/launcher", data=b"{}",
                                         headers={"Content-Type": "application/json"}, method="POST")
            urllib.request.urlopen(req, timeout=3).read()
    threading.Thread(target=work, daemon=True).start()


def quit_everything():
    """Asks the main program to close the whole Super Translation (all 4 programs)."""
    with contextlib.suppress(Exception):
        req = urllib.request.Request("http://127.0.0.1:47831/app/quit", data=b"{}",
                                     headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=3).read()


def pick_ui_language(config):
    available = {code for code, _ in ui_languages()}
    installer, windows = installer_language(), windows_ui_language()
    # the installer wizard has fewer languages than the program: an English wizard is often just a
    # fallback, so then the Windows language wins
    first = windows if installer in (None, "en") and windows in available else installer
    for candidate in (config.get("ui_lang"), first, installer, windows, "en"):
        if candidate in available:
            return candidate
    return "en"


# ---------------------------------------------------------------- single instance, autostart
MUTEX_NAME = "ScreenTranslatePanaceaMutex"     # the installer checks the same name (AppMutex)
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_VALUE = "ScreenTranslate"
_mutex = None


def acquire_single_instance():
    """False if another copy of the program is already running."""
    global _mutex
    if sys.platform != "win32":
        return True
    _mutex = ctypes.windll.kernel32.CreateMutexW(None, False, MUTEX_NAME)
    return ctypes.windll.kernel32.GetLastError() != 183      # ERROR_ALREADY_EXISTS


def autostart_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --screen --tray'
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    exe = pythonw if pythonw.exists() else Path(sys.executable)
    return f'"{exe}" "{Path(__file__).resolve()}" --tray'


def autostart_enabled():
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, RUN_VALUE)
            return True
    except OSError:
        return False


def set_autostart(enabled):
    if sys.platform != "win32":
        return
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, RUN_VALUE, 0, winreg.REG_SZ, autostart_command())
        else:
            with contextlib.suppress(OSError):
                winreg.DeleteValue(key, RUN_VALUE)


def app_icon_image(size=64):
    """Square icon picture for the tray and the window (from app.ico, else from the logo)."""
    for name in ("st_app.ico", "st_logo.png"):
        with contextlib.suppress(Exception):
            img = Image.open(resource_path(name)).convert("RGBA")
            alpha = img.split()[3]
            body = alpha.point(lambda v: 255 if v > 200 else 0).getbbox()
            if body:                         # drop stray faint pixels around the icon's shape
                keep = Image.new("L", img.size, 0)
                ImageDraw.Draw(keep).rectangle((body[0] - 4, body[1] - 4, body[2] + 3, body[3] + 3), fill=255)
                img.putalpha(ImageChops.multiply(alpha, keep))
            img.thumbnail((size, size), Image.Resampling.LANCZOS)
            square = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            square.paste(img, ((size - img.width) // 2, (size - img.height) // 2))
            return square
    return Image.new("RGBA", (size, size), (20, 220, 20, 255))


# ---------------------------------------------------------------- F9 window: select and copy
class SelectionWindow:
    """A still picture of one monitor laid over it, in which any text can be selected with the
    mouse and copied. Drag over text — it is copied when the button is released; double click —
    a word, triple click — a line; Ctrl+A — everything, Ctrl+C — copy again. Phone numbers,
    e-mails and links are underlined: one click copies them whole. Esc or right click — close."""
    HIGHLIGHT = (0, 120, 215)
    VK_A, VK_C = 65, 67            # Windows key codes: work with any keyboard layout

    def __init__(self, app, picture, mon, units):
        from PIL import ImageTk
        tk = app.tk
        self.app, self.units, self.ImageTk = app, units, ImageTk
        self.picture = picture.convert("RGB")
        self.items = find_smart_items(units)
        self.rows = {}                     # line -> (top, bottom): one even height for a highlighted line
        for u in units:
            top, bottom = self.rows.get(u.line, (u.y0, u.y1))
            self.rows[u.line] = (min(top, u.y0), max(bottom, u.y1))
        self.anchor, self.sel, self.dragged, self.multi, self.press = None, None, False, False, (0, 0)
        self.cache = {}
        win = self.win = tk.Toplevel(app.root)
        win.overrideredirect(True)
        win.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
        win.attributes("-topmost", True)
        c = self.canvas = tk.Canvas(win, width=mon["width"], height=mon["height"], highlightthickness=0,
                                    borderwidth=0, cursor="xterm")
        c.pack()
        self.photo = ImageTk.PhotoImage(self.picture)
        c.create_image(0, 0, image=self.photo, anchor="nw")
        for _kind, _text, i, j in self.items:          # phone numbers, e-mails, links: one line each
            for line in sorted({units[k].line for k in range(i, j + 1)}):
                ks = [k for k in range(i, j + 1) if units[k].line == line]
                y = max(units[k].y1 for k in ks) + 1
                c.create_line(units[ks[0]].x0, y, units[ks[-1]].x1, y, fill="#ff8c00", width=2)
        tk.Label(win, text=tr("overlay_hint"), bg="#16232c", fg="white", font=("Segoe UI", 9),
                 padx=8, pady=3).place(relx=1.0, rely=1.0, x=-10, y=-10, anchor="se")
        self.info = None                      # (picture, blocks, texts) of this screen: filled in by the app, enables editing
        from sv import st_editor
        btn = tk.Label(win, text=st_editor.label(getattr(app, "ui_lang", "ru"))["edit_btn"], bg="#0b6b3a", fg="white",
                       font=("Segoe UI", 10, "bold"), padx=12, pady=5, cursor="hand2")
        btn.place(relx=1.0, rely=1.0, x=-10, y=-44, anchor="se")
        btn.bind("<Button-1>", lambda e: self.edit())
        c.bind("<ButtonPress-1>", self.on_press)
        c.bind("<B1-Motion>", self.on_drag)
        c.bind("<ButtonRelease-1>", self.on_release)
        c.bind("<Double-Button-1>", self.on_double)
        c.bind("<Triple-Button-1>", self.on_triple)
        c.bind("<Motion>", self.on_motion)
        win.bind("<Escape>", lambda e: app.close_freeze())
        c.bind("<Button-3>", lambda e: app.close_freeze())
        win.bind("<Control-KeyPress>", self.on_ctrl_key)
        # not hidden from screenshots: PrtScr / Win+Shift+S can capture the translated picture

    # ---- mouse ----
    def item_at(self, x, y):
        for item in self.items:
            for k in range(item[2], item[3] + 1):
                u = self.units[k]
                if u.x0 - 3 <= x <= u.x1 + 3 and u.y0 - 3 <= y <= u.y1 + 3:
                    return item
        return None

    def on_press(self, e):
        self.press, self.dragged, self.multi = (e.x, e.y), False, False
        self.anchor = unit_at(self.units, e.x, e.y)

    def on_drag(self, e):
        if self.anchor is None:
            return
        if not self.dragged and abs(e.x - self.press[0]) + abs(e.y - self.press[1]) < 5:
            return
        self.dragged = True
        self.set_selection(self.anchor, unit_at(self.units, e.x, e.y))

    def on_release(self, e):
        if self.multi:
            return
        if self.dragged:
            self.copy()
            return
        item = self.item_at(e.x, e.y)
        if item is not None:                       # a click on a phone number / e-mail / link
            self.set_selection(item[2], item[3])
            self.app.copy_to_clipboard(item[1])
        else:
            self.set_selection(None, None)

    def on_double(self, e):
        self.multi = True
        k = unit_at(self.units, e.x, e.y)
        if k is not None:
            self.set_selection(k, k)
            self.copy()

    def on_triple(self, e):
        self.multi = True
        k = unit_at(self.units, e.x, e.y)
        if k is not None:
            self.set_selection(*line_range(self.units, k))
            self.copy()

    def on_motion(self, e):
        with contextlib.suppress(Exception):
            self.canvas.config(cursor="hand2" if self.item_at(e.x, e.y) else "xterm")

    def edit(self):
        if self.info is not None:
            info = self.info
            self.app.close_freeze()                # the editor window opens above everything
            self.app.open_editor(info)

    def on_ctrl_key(self, e):
        code = getattr(e, "keycode", None)
        if code == 69 or str(getattr(e, "keysym", "")).lower() == "e":
            self.edit()
        elif code == self.VK_A or str(getattr(e, "keysym", "")).lower() == "a":
            if self.units:
                self.set_selection(0, len(self.units) - 1)
                self.copy()
        elif code == self.VK_C or str(getattr(e, "keysym", "")).lower() == "c":
            self.copy()

    # ---- selection ----
    def set_selection(self, i, j):
        self.sel = None if i is None or j is None else (min(i, j), max(i, j))
        self.canvas.delete("sel")
        if self.sel is None:
            return
        for k in range(self.sel[0], self.sel[1] + 1):
            # within a line the highlight also covers the space up to the next selected word
            nxt = self.units[k + 1] if k < self.sel[1] else None
            joined = nxt is not None and nxt.line == self.units[k].line and nxt.x0 > self.units[k].x1
            photo, x, y = self._highlight(k, nxt.x0 if joined else None)
            if photo is not None:
                self.canvas.create_image(x, y, image=photo, anchor="nw", tags="sel")

    def _highlight(self, k, until=None):
        key = (k, until)
        if key not in self.cache:
            u = self.units[k]
            W, H = self.picture.size
            right = until if until is not None else u.x1 + 1
            top, bottom = self.rows.get(u.line, (u.y0, u.y1))
            box = (max(0, int(u.x0) - 1), max(0, int(top) - 1), min(W, int(right + 0.999)),
                   min(H, int(bottom + 0.999) + 1))
            if box[2] <= box[0] or box[3] <= box[1]:
                self.cache[key] = (None, 0, 0)
            else:
                crop = self.picture.crop(box)
                lit = Image.blend(crop, Image.new("RGB", crop.size, self.HIGHLIGHT), 0.38)
                self.cache[key] = (self.ImageTk.PhotoImage(lit), box[0], box[1])
        return self.cache[key]

    def selected_text(self):
        return copy_text(self.units, *self.sel) if self.sel else ""

    def copy(self):
        self.app.copy_to_clipboard(self.selected_text())

    def focus(self):
        with contextlib.suppress(Exception):
            self.win.after(50, lambda: (self.win.focus_force(), self.win.lift()))

    def close(self):
        with contextlib.suppress(Exception):
            self.win.destroy()


# ---------------------------------------------------------------- interface
class StatusBanner:
    """A small line at the top of the main screen saying which mode is on (live translation,
    text recognition). It lets clicks through and is hidden from screenshots."""

    def __init__(self, app):
        self.app, self.win, self.label, self.text, self.visible = app, None, None, None, False

    def show(self, text):
        tk = self.app.tk
        if self.win is None:
            win = tk.Toplevel(self.app.root)
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            self.label = tk.Label(win, bg="#16232c", fg="white", font=("Segoe UI", 10, "bold"),
                                  padx=14, pady=4)
            self.label.pack()
            win.update_idletasks()
            make_click_through(win)
            exclude_from_capture(win)
            self.win = win
        if text != self.text:
            self.label.config(text=text)
            self.text = text
        self.win.update_idletasks()
        x = (self.win.winfo_screenwidth() - self.win.winfo_reqwidth()) // 2
        self.win.geometry(f"+{x}+8")
        self.win.deiconify()
        self.visible = True

    def hide(self):
        self.visible = False
        if self.win is not None:
            with contextlib.suppress(Exception):
                self.win.withdraw()


# ---------------------------------------------------------------- pill buttons (the same look as in Video Translation)
try:
    import tkinter as _tk
    _CanvasBase = _tk.Canvas
except Exception:  # noqa: BLE001 — no Tk (tests on a server)
    _tk = None
    _CanvasBase = object


class PillBtn(_CanvasBase):
    """Rounded glossy button: command=, config(text=...), pack/grid like a ttk.Button."""
    KINDS = {                       # top, bottom, text, outline
        "blue":   ((70, 140, 255), (10, 70, 190), "#ffffff", (8, 45, 130)),
        "green":  ((90, 215, 70), (25, 135, 25), "#ffffff", (15, 95, 15)),
        "orange": ((255, 190, 60), (230, 100, 0), "#ffffff", (160, 70, 0)),
        "purple": ((175, 110, 255), (95, 40, 190), "#ffffff", (65, 25, 130)),
        "red":    ((255, 100, 95), (190, 20, 30), "#ffffff", (125, 10, 20)),
        "navy":   ((70, 95, 200), (18, 32, 110), "#ffffff", (10, 20, 75)),
        "gold":   ((255, 238, 110), (245, 180, 0), "#4a2a00", (170, 110, 0)),
    }
    _cache = {}
    H = 44

    def __init__(self, parent, text="", command=None, kind="blue", width=None):
        try:
            bg = parent.cget("background")
        except Exception:  # noqa: BLE001
            try:
                from tkinter import ttk
                bg = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
            except Exception:  # noqa: BLE001
                bg = "#f0f0f0"
        super().__init__(parent, height=self.H, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._icn, text = self._split_icon(text)
        self._text, self._cmd, self._kind, self._minw = text, command, (kind if kind in self.KINDS else "blue"), width
        self._hover = self._press = False
        self._font = ("Segoe UI", 11, "bold")
        self._img = None
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, press=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(press=True))
        self.bind("<ButtonRelease-1>", self._up)
        self._draw()

    @staticmethod
    def _split_icon(text):
        try:
            from sv import icons
            return icons.split(text)
        except Exception:  # noqa: BLE001
            return None, text

    def _measure(self):
        try:
            import tkinter.font as tkf
            w = tkf.Font(font=self._font).measure(self._text)
        except Exception:  # noqa: BLE001
            w = 8 * len(self._text)
        if self._icn:
            w += self.H - 14 + 6
        w += 34
        if self._minw:
            w = max(w, int(self._minw) * 9)
        return max(w, 60)

    @classmethod
    def _pill(cls, kind, w, h, hover, press):
        key = (kind, w, h, hover, press)
        if key in cls._cache:
            return cls._cache[key]
        from PIL import ImageTk
        from sv import theme
        top, bot, _, edge = cls.KINDS[kind]
        hx = lambda c: "#%02x%02x%02x" % tuple(c)
        ph = ImageTk.PhotoImage(theme.pill_pil(hx(bot), hx(top), hx(edge), "pressed" if press else ("active" if hover else "normal"), w, h))
        cls._cache[key] = ph
        return ph

    def _draw(self):
        w, h = self._measure(), self.H
        _CanvasBase.configure(self, width=w, height=h)
        self.delete("all")
        try:
            self._img = self._pill(self._kind, w, h, self._hover, self._press)
            self.create_image(0, 0, image=self._img, anchor="nw")
            col = self.KINDS[self._kind][2]
        except Exception:  # noqa: BLE001 — no Pillow/ImageTk: a flat button
            self.create_rectangle(1, 1, w - 1, h - 1, fill="#e8e8e8", outline="#999")
            col = "#000000"
        dy = 1 if self._press else 0
        ph = None
        if self._icn:
            try:
                from sv import icons
                ph = icons.photo(self._icn, h - 14)
            except Exception:  # noqa: BLE001
                ph = None
        if ph is not None:
            import tkinter.font as tkf
            tw = tkf.Font(font=self._font).measure(self._text)
            x0 = (w - (ph.width() + 6 + tw)) // 2
            self._ph = ph
            self.create_image(x0, h // 2 + dy, image=ph, anchor="w")
            self.create_text(x0 + ph.width() + 6, h // 2 + dy, text=self._text, fill=col, font=self._font, anchor="w")
        else:
            self.create_text(w // 2, h // 2 + dy, text=self._text, fill=col, font=self._font)

    def _set(self, hover=None, press=None):
        if hover is not None:
            self._hover = hover
        if press is not None:
            self._press = press
        self._draw()

    def _up(self, e):
        was = self._press
        self._press = False
        self._draw()
        if was and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self._cmd:
            self._cmd()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        redraw = False
        if "text" in kw:
            self._icn, self._text = self._split_icon(kw.pop("text"))
            redraw = True
        if "command" in kw:
            self._cmd = kw.pop("command")
        kw.pop("width", None)
        if kw:
            super().configure(**kw)
        if redraw:
            self._draw()
    config = configure


def compose_header(ban0, W, state="normal", label="Photo", HH=108, CW=104, CH=92, logo=None):
    """Шапка ScreenTranslator одной картинкой: слева торговая марка на чёрном, дальше логотип Screen Translator
    (logo) на светлом фоне, справа большая кнопка с фотоаппаратом. ban0 — старый баннер: из него берутся
    марка и картинка фотоаппарата. Возвращает (картинка RGB шириной W, прямоугольник кнопки (x0, y0, x1, y1))."""
    from sv import theme as _th
    if logo is None:                                 # прежний вид: баннер на синем фоне
        avail = W - CW - 22
        bh = max(40, int(avail * ban0.height / ban0.width))
        bn = ban0.resize((avail, bh), Image.Resampling.LANCZOS)
        im = Image.new("RGB", (W, HH))
        y0 = (HH - bh) // 2
        for y in range(HH):
            if y < y0 or y >= y0 + bh:
                src_y = 0 if y < y0 else bh - 1
                im.paste(bn.crop((0, src_y, avail, src_y + 1)), (0, y))
        im.paste(bn, (0, y0))
        for y in range(HH):
            edge = bn.getpixel((avail - 1, min(bh - 1, max(0, y - y0))))
            im.paste(edge, (avail, y, W, y + 1))
    else:
        bg = logo.getpixel((3, 3))
        im = Image.new("RGB", (W, HH), bg)
        sx = ban0.width / 1067.0
        panel = ban0.crop((0, 0, int(358 * sx), ban0.height))          # чёрная панель с торговой маркой
        ph = HH - 12
        panel = panel.resize((int(panel.width * ph / panel.height), ph), Image.Resampling.LANCZOS)
        im.paste(Image.new("RGB", (panel.width, HH), (0, 0, 0)), (0, 0))
        im.paste(panel, (0, (HH - ph) // 2))
        lx0 = panel.width + 6
        la, lh = W - CW - 22 - lx0, HH - 8
        k = min(la / logo.width, lh / logo.height)
        lg = logo.resize((max(1, int(logo.width * k)), max(1, int(logo.height * k))), Image.Resampling.LANCZOS)
        im.paste(lg, (lx0 + (la - lg.width) // 2, (HH - lg.height) // 2))
    rgba = im.convert("RGBA")
    hx = lambda c: "#%02x%02x%02x" % tuple(c)
    pill = _th.pill_pil(hx((230, 100, 0)), hx((255, 190, 60)), hx((160, 70, 0)), state, CW, CH)
    try:                                             # фотоаппарат — та самая картинка с баннера
        sx = ban0.width / 1067.0
        pic = ban0.crop((int(378 * sx), int(10 * sx), int(542 * sx), int(170 * sx)))
        iw, ih = CW - 14, CH - 12
        k = min(iw / pic.width, ih / pic.height)
        pic = pic.resize((max(1, int(pic.width * k)), max(1, int(pic.height * k))), Image.Resampling.LANCZOS)
        S = 4
        mask = Image.new("L", (pic.width * S, pic.height * S), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, pic.width * S - 1, pic.height * S - 1], radius=14 * S, fill=255)
        mask = mask.resize(pic.size, Image.LANCZOS)
        tile = Image.new("RGBA", pic.size, (0, 0, 0, 0))
        tile.paste(pic.convert("RGBA"), (0, 0), mask)
        pill.alpha_composite(tile, ((CW - pic.width) // 2, (CH - pic.height) // 2 + (1 if state == "pressed" else 0)))
    except Exception:  # noqa: BLE001
        pass
    px, py = W - CW - 10, (HH - CH) // 2
    rgba.alpha_composite(pill, (px, py))
    return rgba.convert("RGB"), (px, py, px + CW, py + CH)


class App:
    def __init__(self, forced_target=None, start_hidden=False, managed=False):
        self.managed = managed            # запущен главной программой при старте: без значка у часов, крестик только прячет окно, F8/F9 работают сразу
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk = tk, ttk
        self.config = load_config()
        self.ui_lang = pick_ui_language(self.config)
        set_ui_language(self.ui_lang)
        self.forced_target = forced_target               # --to on the command line
        self.target = self._wanted_target()
        self.writer = Writer(self.target)
        self.engine = self.config.get("engine") if self.config.get("engine") in ENGINES else "auto"
        smart = SmartTranslator(lambda: self.engine,
                                on_switch=lambda exc: self.events.put(("offline_used", exc)))
        self.smart = smart                # тот же переводчик нужен окну камеры
        self.cache = TranslationCache(self.target,
                                      lambda texts, target: translate_keeping_names(texts, target, smart))
        self.offline_busy = False         # the built-in translator is being downloaded
        self.offline_toast_at = -1e9
        self.events = queue.Queue()
        self.busy = False                 # an F9 snapshot is being prepared
        self.freeze = []                  # F9 result windows, one per monitor
        self.shot_info = {}               # id(picture) -> (screenshot, blocks, texts) for the editor
        self.live = False
        self.live_windows = {}            # monitor key -> (window, label)
        self.live_photos = {}
        self.capture_hidden_ok = None     # does "exclude from capture" work on this PC?
        self.ocr_tags = []                # recognizers in use: one per alphabet
        self.languages = []               # installed OCR languages: [(tag, name)]
        self.ocr_error = None
        self.toast = None
        self.banner = None
        self.tray = None
        self.last_live_error = 0.0
        self.worker = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        self.root = tk.Tk()
        # Errors inside button and timer callbacks: log them instead of losing them silently
        self.root.report_callback_exception = lambda t, v, tb: log_error("error in window", t, v, tb)
        with contextlib.suppress(Exception):
            self.root.iconbitmap(default=str(resource_path("st_app.ico")))
        self.root.protocol("WM_DELETE_WINDOW", self.hide_window)
        seed_shared_language(self.config)
        if not self.config.get("native_lang"):
            if managed:                   # при старте вместе с главной программой вопросов не задаём
                self.config.update({"native_lang": self.ui_lang, "target_lang": self.config.get("target_lang") or self.ui_lang})
                save_config(self.config)
            else:
                self.ask_native_language()
        self.frame = None
        self._build()
        self._start_tray()
        hide0 = start_hidden and (self.tray is not None or managed)
        if hide0:
            self.root.withdraw()
        self.win_state("hidden" if hide0 else "shown")
        self.banner = StatusBanner(self)
        self.root.after(50, self._poll)
        self.root.after(100, self._load_languages)
        self.shot_wait_until = 0.0        # the live translation holds still while a screenshot is taken
        self.shot_key_at = -SHOT_KEEP
        self.scenes, self.scenes_lock = [], threading.Lock()   # translations shown lately (ShotScene)
        self.shot_keys = ScreenshotKeys(lambda kind: self.events.put(("shot_key", kind)))
        if sys.platform == "win32":
            watcher = ShotWatcher(self.recent_scenes,
                                  lambda: time.monotonic() - self.shot_key_at < SHOT_KEEP,
                                  lambda where: self.events.put(("shot_done", where)))
            threading.Thread(target=watcher.run, daemon=True).start()
        start_hotkey_listener({
            VK_SNAPSHOT: lambda: self.events.put(("snapshot", None)),
            VK_LIVE: lambda: self.events.put(("live_toggle", None)),
        }, self.shot_keys, escape=lambda: self.events.put(("esc_key", None)))

    # ---- look: the style and the dark mode are shared with Subtitle Voice (sv.config: ui_style, ui_dark) ----
    @staticmethod
    def _look():
        try:
            from sv.config import Config
            c = Config.load()
            return str(c.get("st_style") or "ocean"), bool(c.get("ui_dark"))   # у ScreenTranslator свой стиль, по умолчанию «Океан»
        except Exception:  # noqa: BLE001
            return "ocean", False

    def set_look(self, style=None, dark=None):
        """Saves the chosen style / dark mode (the same settings as Subtitle Voice) and redraws the window at once."""
        with contextlib.suppress(Exception):
            from sv.config import Config
            c = Config.load()
            if style is not None:
                c["st_style"] = style
            if dark is not None:
                c["ui_dark"] = bool(dark)
            c.save()
        self._build(tab=1)

    # ---- main window ----
    def _build(self, tab=0):
        tk, ttk, root = self.tk, self.ttk, self.root
        if self.frame is not None:
            self.frame.destroy()
        from sv import theme
        style, dark = self._look()
        if style not in theme.STYLES:
            style = "ocean"
        theme.apply(root, style, dark)
        P = theme.P
        rtl = self.ui_lang in RTL_LANGS
        anchor, justify = ("e", "right") if rtl else ("w", "left")
        root.title(tr("app_title"))
        root.resizable(False, False)
        frame = self.frame = ttk.Frame(root, padding=10)
        frame.pack(fill="both", expand=True)
        width = 560

        # шапка: торговая марка на чёрном слева, баннер Screen Translator справа (одна картинка, как в Video Translation)
        head = tk.Frame(frame, bg="#fcfdfd", highlightbackground=P["border"], highlightthickness=3)
        head.pack(fill="x", pady=(0, 8))
        self.logo_img = self.banner_img = None
        self._hdr_w = 0
        try:
            from PIL import ImageTk
            ban = Image.open(resource_path("st_header.png")).convert("RGB")
            ban.thumbnail((640, 140), Image.Resampling.LANCZOS)
            self._hdr_ban = ban
            self.banner_img = ImageTk.PhotoImage(ban)
            hdr_lb = tk.Label(head, image=self.banner_img, bg="#fcfdfd", bd=0)
            hdr_lb.pack(fill="x")

            from sv import theme as _th
            self._cam_state = "normal"
            self._cam_rect = (0, 0, 0, 0)
            HH, CW, CH = 108, 104, 92

            def compose(state="normal"):
                W = head.winfo_width() - 6
                if W < 200:
                    return None
                im, self._cam_rect = compose_header(ban0, W, state, "Фото" if self.ui_lang in ("ru", "uk", "be", "kk") else "Photo", HH, CW, CH, logo=logo0)
                return im

            def fit_header(e=None, state=None):
                try:
                    W = head.winfo_width() - 6
                    st = state or self._cam_state
                    if W < 200 or (state is None and abs(W - self._hdr_w) < 3):
                        return
                    self._hdr_w = W
                    im = compose(st)
                    if im is not None:
                        self.banner_img = ImageTk.PhotoImage(im)
                        hdr_lb.config(image=self.banner_img)
                except Exception:  # noqa: BLE001
                    pass

            def over_cam(e):
                x0, y0, x1, y1 = self._cam_rect
                return x0 <= e.x <= x1 and y0 <= e.y <= y1

            def cam_motion(e):
                st = "active" if over_cam(e) else "normal"
                hdr_lb.config(cursor="hand2" if st == "active" else "")
                if st != self._cam_state:
                    self._cam_state = st
                    fit_header(state=st)

            def cam_down(e):
                if over_cam(e):
                    self._cam_state = "pressed"
                    fit_header(state="pressed")

            def cam_up(e):
                was = self._cam_state == "pressed"
                self._cam_state = "active" if over_cam(e) else "normal"
                fit_header(state=self._cam_state)
                if was and over_cam(e):
                    self.open_camera()

            def cam_leave(e):
                if self._cam_state != "normal":
                    self._cam_state = "normal"
                    fit_header(state="normal")
            ban0 = Image.open(resource_path("st_header.png")).convert("RGB")
            try:
                logo0 = Image.open(resource_path("st_logo_new.png")).convert("RGB")
            except Exception:  # noqa: BLE001
                logo0 = None
            hdr_lb.bind("<Motion>", cam_motion)
            hdr_lb.bind("<ButtonPress-1>", cam_down)
            hdr_lb.bind("<ButtonRelease-1>", cam_up)
            hdr_lb.bind("<Leave>", cam_leave)
            head.bind("<Configure>", fit_header)
        except Exception:  # noqa: BLE001
            tk.Label(head, text=APP_NAME, bg=P["head"], fg=P["border"], font=("Georgia", 22, "bold italic")).pack(side="left", padx=10)

        # main buttons in the form of Video Translation
        row = ttk.Frame(frame)
        row.pack(fill="x", pady=(0, 8))
        PillBtn(row, "◀ Назад", self.go_back, "gold").pack(side="left", padx=(0, 6))
        self.live_btn = PillBtn(row, tr("live_off_btn") if self.live else tr("live_on_btn"), self.toggle_live, "green")
        self.live_btn.pack(side="left", padx=(0, 6))
        PillBtn(row, "📸 " + tr("menu_snap"), self.on_snapshot, "orange").pack(side="left", padx=(0, 6))
        PillBtn(row, "✖", self.hide_window if self.managed else self.quit, "red", width=4).pack(side="right")
        PillBtn(row, "✖ Закрыть всё", self.close_everything, "red").pack(side="right", padx=(0, 6))
        self.gear_btn = PillBtn(row, "⚙", lambda: self.nb.select(1), "navy", width=4)       # шестерёнка — к остальным кнопкам
        self.gear_btn.pack(side="right", padx=(0, 6))

        nb = self.nb = ttk.Notebook(frame)
        nb.pack(fill="both", expand=True)
        page1, page2 = ttk.Frame(nb, padding=10), ttk.Frame(nb, padding=10)
        nb.add(page1, text="  🌐 " + tr("menu_live").split("(")[0].strip() + "  ")
        nb.add(page2, text="  ⚙  " + tr("ui_lang").rstrip(":") + " / " + tr("engine").rstrip(":") + "  ")

        def label(parent, text, bold=False, muted=False, pady=(0, 0)):
            kw = {"font": ("Segoe UI", 11, "bold")} if bold and sys.platform == "win32" else {}
            if muted:
                kw["foreground"] = P["fg"] if not dark else "#c9cfe3"
            w = ttk.Label(parent, text=text, wraplength=width, justify=justify, **kw)
            w.pack(anchor=anchor, pady=pady)
            return w

        # ---- tab 1: translation ----
        label(page1, tr("snap_title"), bold=True)
        label(page1, tr("snap_hint"), muted=True, pady=(2, 10))
        label(page1, tr("live_title"), bold=True)
        label(page1, tr("live_hint"), muted=True, pady=(2, 10))
        label(page1, tr("target_lang"), bold=True)
        self.ui_langs = ui_languages()
        codes = [code for code, _ in self.ui_langs]
        self.target_var = tk.StringVar()
        target_combo = ttk.Combobox(page1, textvariable=self.target_var, state="readonly", width=42,
                                    values=[name for _, name in self.ui_langs])
        if self.target in codes:
            target_combo.current(codes.index(self.target))
        else:
            target_combo.set(self.target)
        target_combo.bind("<<ComboboxSelected>>", lambda e: self.choose_target(codes[target_combo.current()]))
        target_combo.pack(anchor=anchor, pady=(2, 10))
        self.target_combo = target_combo
        self.status = tk.StringVar(value=tr("loading"))
        label(page1, "").config(textvariable=self.status)

        # ---- tab 2: settings (gear) ----
        label(page2, tr("ui_lang"), bold=True)
        self.ui_lang_var = tk.StringVar()
        ui_combo = ttk.Combobox(page2, textvariable=self.ui_lang_var, state="readonly", width=42,
                                values=[name for _, name in self.ui_langs])
        ui_combo.current(codes.index(self.ui_lang) if self.ui_lang in codes else 0)
        ui_combo.bind("<<ComboboxSelected>>", lambda e: self.change_ui_language(codes[ui_combo.current()]))
        ui_combo.pack(anchor=anchor, pady=(2, 10))

        label(page2, "🎨 " + {"ru": "Оформление", "uk": "Оформлення", "es": "Apariencia", "de": "Darstellung", "fr": "Apparence"}.get(self.ui_lang, "Appearance"), bold=True)
        style_combo = ttk.Combobox(page2, state="readonly", width=42, values=[v["name"] for v in theme.STYLES.values()])
        style_combo.current(list(theme.STYLES).index(style))
        style_combo.bind("<<ComboboxSelected>>", lambda e: self.set_look(style=list(theme.STYLES)[style_combo.current()]))
        style_combo.pack(anchor=anchor, pady=(2, 4))
        dark_var = tk.BooleanVar(value=dark)
        ttk.Checkbutton(page2, text={"ru": "Тёмный режим", "uk": "Темний режим", "es": "Modo oscuro", "de": "Dunkler Modus", "fr": "Mode sombre"}.get(self.ui_lang, "Dark mode"),
                        variable=dark_var, command=lambda: self.set_look(dark=dark_var.get())).pack(anchor=anchor, pady=(0, 10))

        label(page2, tr("engine"), bold=True)
        engine_combo = ttk.Combobox(page2, state="readonly", width=48,
                                    values=[tr("engine_auto"), tr("engine_offline"), tr("engine_online")])
        engine_combo.current(ENGINES.index(self.engine))
        engine_combo.bind("<<ComboboxSelected>>", lambda e: self.choose_engine(ENGINES[engine_combo.current()]))
        engine_combo.pack(anchor=anchor, pady=(2, 2))
        ready = offline_installed()
        self.offline_info = tk.StringVar(value=tr("offline_ready") if ready else tr("offline_missing"))
        label(page2, "", muted=True, pady=(0, 4)).config(textvariable=self.offline_info)
        self.offline_btn = ttk.Button(page2, text=tr("offline_download"), command=self.download_offline, style="Green.TButton")
        if not ready:
            self.offline_btn.pack(anchor=anchor, pady=(0, 10))
            if self.offline_busy:
                self.offline_btn.state(["disabled"])

        label(page2, tr("ocr_lang"))
        self.ocr_list = tk.StringVar(value="…")      # all alphabets are read at once
        label(page2, "").config(textvariable=self.ocr_list)
        label(page2, tr("ocr_hint"), muted=True, pady=(0, 10))
        self.autostart_var = tk.BooleanVar(value=autostart_enabled())
        if not self.managed:              # под главной программой запуск вместе с Windows общий
            ttk.Checkbutton(page2, text=tr("autostart"), variable=self.autostart_var, command=self._on_autostart).pack(anchor=anchor)
        if not self.managed and (self.tray is not None or self._tray_possible()):
            label(page2, tr("tray_hint"), muted=True, pady=(2, 6))
        nb.select(tab)
        self._fill_ocr_languages()

    def ask_native_language(self):
        """First start: "Choose your native language" — the program speaks it and translates
        everything on the screen into it."""
        tk, ttk = self.tk, self.ttk
        langs = ui_languages()
        codes = [code for code, _ in langs]
        chosen = {"code": self.ui_lang if self.ui_lang in codes else "en"}
        self.root.withdraw()
        dlg = tk.Toplevel(self.root)
        dlg.title(tr("app_title"))
        dlg.resizable(False, False)
        dlg.attributes("-topmost", True)
        frame = ttk.Frame(dlg, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=tr("native_q"), wraplength=380, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        box = ttk.Frame(frame)
        box.pack(fill="both", expand=True, pady=10)
        listbox = tk.Listbox(box, height=14, width=34, font=("Segoe UI", 12), activestyle="none",
                             exportselection=False)
        scroll = ttk.Scrollbar(box, orient="vertical", command=listbox.yview)
        listbox.configure(yscrollcommand=scroll.set)
        for _, name in langs:
            listbox.insert("end", name)
        listbox.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        start = codes.index(chosen["code"])
        listbox.selection_set(start)
        listbox.see(start)

        def accept(_event=None):
            sel = listbox.curselection()
            if sel:
                chosen["code"] = codes[sel[0]]
            dlg.destroy()

        listbox.bind("<Double-Button-1>", accept)
        listbox.bind("<Return>", accept)
        ttk.Button(frame, text="OK", command=accept).pack(anchor="e")
        dlg.protocol("WM_DELETE_WINDOW", accept)
        dlg.after(50, lambda: (dlg.lift(), listbox.focus_set()))
        self.root.wait_window(dlg)
        code = chosen["code"]
        self.config.update({"native_lang": code, "ui_lang": code, "target_lang": code})
        save_config(self.config)
        self.ui_lang = code
        set_ui_language(code)
        self.forced_target = None
        self.target = code
        self.writer = Writer(code)
        self.cache.set_target(code)
        self.root.deiconify()

    def change_ui_language(self, code):
        if code == self.ui_lang:
            return
        self.ui_lang = code
        self.config["ui_lang"] = code
        save_config(self.config)
        set_ui_language(code)
        self.set_target(self._wanted_target())   # follows the interface unless chosen separately
        self._build(tab=1)
        self._update_tray_menu()

    # ---- language of the translation ----
    def _wanted_target(self):
        return self.forced_target or self.config.get("target_lang") or self.ui_lang

    # ---- the built-in translator (no internet, no limits) ----
    def choose_engine(self, engine):
        self.engine = engine
        self.config["engine"] = engine
        save_config(self.config)
        if engine == "offline" and not offline_installed():
            self.show_toast(tr("offline_missing"), error=True)

    def download_offline(self):
        if self.offline_busy:
            return
        self.offline_busy = True
        with contextlib.suppress(Exception):
            self.offline_btn.state(["disabled"])
        last = {"t": 0.0}

        def progress(done, total):
            now = time.monotonic()
            if now - last["t"] >= 0.3 or done >= total:
                last["t"] = now
                self.events.put(("offline_progress", (done, total)))

        def work():
            try:
                if host_post("/translate/status") is not None:        # the shared model of the main program
                    host_post("/translate/download")
                    while True:
                        st = host_post("/translate/status") or {}
                        if st.get("ready"):
                            _host_ready_cache[:] = [0.0, False]
                            break
                        if st.get("error"):
                            raise RuntimeError(st["error"])
                        pct = int(st.get("pct") or 0)
                        progress(pct, 100)
                        time.sleep(1.0)
                else:
                    install_offline(progress)
            except Exception as exc:  # noqa: BLE001
                log_error("built-in translator download", type(exc), exc, exc.__traceback__)
                self.events.put(("offline_failed", exc))
                return
            problem = offline_selftest()          # a test sentence, so a broken install shows now
            if problem:
                log_error(f"built-in translator self-test: {problem}")
                self.events.put(("offline_failed", RuntimeError(problem)))
            else:
                self.events.put(("offline_done", None))

        threading.Thread(target=work, daemon=True).start()

    def on_offline_event(self, kind, payload):
        if kind == "offline_progress":
            done, total = payload
            self.offline_info.set(tr("offline_downloading", percent=int(100 * done / max(total, 1)),
                                     done=done // 1048576, total=total // 1048576))
        elif kind == "offline_done":
            self.offline_busy = False
            self.offline_info.set(tr("offline_ready"))
            with contextlib.suppress(Exception):
                self.offline_btn.pack_forget()
            self.show_toast(tr("offline_ready"), timeout=4000)
        elif kind == "offline_failed":
            self.offline_busy = False
            self.offline_info.set(tr("offline_failed", error=f"{type(payload).__name__}: {payload}"))
            with contextlib.suppress(Exception):
                self.offline_btn.state(["!disabled"])
        elif kind == "offline_used":                 # Google refused: the built-in translator took over
            if time.monotonic() - self.offline_toast_at > GOOGLE_PAUSE_LIMIT:
                self.offline_toast_at = time.monotonic()
                self.show_toast(tr("offline_used"), timeout=3500)

    def choose_target(self, code):
        """The user picked a language in the "Translate into" list."""
        self.config["target_lang"] = code
        save_config(self.config)
        self.forced_target = None
        self.set_target(code)

    def set_target(self, code):
        if code == self.target:
            return
        self.target = code
        self.writer = Writer(code)
        self.cache.set_target(code)
        self.close_freeze()

    def _on_autostart(self):
        try:
            set_autostart(self.autostart_var.get())
        except OSError as exc:
            self.status.set(tr("error_other", error=exc))
            self.autostart_var.set(autostart_enabled())

    def win_state(self, v):
        with contextlib.suppress(Exception):
            d = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Babelo"
            d.mkdir(parents=True, exist_ok=True)
            (d / "win_st.txt").write_text(v)

    def open_camera(self):
        """Большая кнопка с фотоаппаратом: навести, поймать фокус, снять, прочитать текст и перевести."""
        try:
            from sv import camera_tr
            camera_tr.open_camera(self)
        except Exception:  # noqa: BLE001
            log_error("camera", *sys.exc_info())

    def go_back(self):
        """«Назад»: окно прячется (F8/F9 остаются включены), открывается меню 4 программ."""
        self.win_state("closed")
        self.root.withdraw()
        back_to_menu()

    def close_everything(self):
        """Красная кнопка: полностью закрыть всю программу (все 4 направления)."""
        if self.managed:
            threading.Thread(target=quit_everything, daemon=True).start()
        else:
            self.quit()

    def hide_window(self):
        self.win_state("closed")                      # крестик: F10 главной программы снова открывает меню 4 программ
        if self.tray is None and not self.managed:
            self.quit()
        else:
            self.root.withdraw()

    def show_window(self):
        """Показывает окно на экране поверх остальных (в центре при первом показе) и даёт ему фокус."""
        self.win_state("shown")
        self.root.deiconify()
        with contextlib.suppress(Exception):
            if not getattr(self, "_centered", False):
                self._centered = True
                self.root.update_idletasks()
                w, h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
                x = max(0, (self.root.winfo_screenwidth() - w) // 2)
                y = max(0, (self.root.winfo_screenheight() - h) // 3)
                self.root.geometry("+%d+%d" % (x, y))
        self.root.lift()
        with contextlib.suppress(Exception):
            self.root.attributes("-topmost", True)
            self.root.after(400, lambda: self.root.attributes("-topmost", False))
        with contextlib.suppress(Exception):
            self.root.focus_force()
        if sys.platform == "win32":
            with contextlib.suppress(Exception):
                import ctypes
                ctypes.windll.user32.SetForegroundWindow(self.root.winfo_id() and ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id())

    def quit(self):
        self.live = False
        with contextlib.suppress(Exception):
            OFFLINE.close()                      # stops the helper process of the built-in translator
        if self.banner is not None:
            self.banner.hide()
        if self.tray is not None:
            with contextlib.suppress(Exception):
                self.tray.stop()
        self.root.destroy()

    # ---- tray icon next to the clock ----
    @staticmethod
    def _tray_possible():
        try:
            import pystray  # noqa: F401
            return True
        except Exception:  # noqa: BLE001
            return False

    def _tray_menu(self):
        import pystray
        post = self.events.put
        return pystray.Menu(
            pystray.MenuItem(tr("menu_open"), lambda: post(("show", None)), default=True),
            pystray.MenuItem(tr("menu_snap"), lambda: post(("snapshot", None))),
            pystray.MenuItem(tr("menu_live"), lambda: post(("live_toggle", None)),
                             checked=lambda item: self.live),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(tr("menu_exit"), lambda: post(("quit", None))),
        )

    def _start_tray(self):
        if self.managed or not self._tray_possible():      # под главной программой отдельного значка у часов нет
            return
        try:
            import pystray
            self.tray = pystray.Icon("ScreenTranslate", app_icon_image(), tr("app_title"), self._tray_menu())
            threading.Thread(target=self.tray.run, daemon=True).start()
        except Exception:  # noqa: BLE001 — no tray: closing the window simply exits
            self.tray = None

    def _update_tray_menu(self):
        if self.tray is None:
            return
        with contextlib.suppress(Exception):
            self.tray.title = tr("app_title")
            self.tray.menu = self._tray_menu()
            self.tray.update_menu()

    # ---- OCR languages ----
    def _load_languages(self):
        try:
            self.languages = ocr_available_languages()
            self.ocr_error = None
        except Exception as exc:  # noqa: BLE001
            self.languages, self.ocr_error = [], exc
        self._fill_ocr_languages()

    def _fill_ocr_languages(self):
        if self.ocr_error is not None:
            self.status.set(tr("ocr_unavailable", error=f"{type(self.ocr_error).__name__}: {self.ocr_error}"))
            return
        if not self.languages:
            return
        names = dict(self.languages)
        self.ocr_tags = choose_ocr_languages(list(names))
        self.ocr_list.set(", ".join(f"{names[t]}" for t in self.ocr_tags))
        self.status.set(tr("ready"))

    # ---- events from other threads ----
    def _check_toggle_flag(self):
        """F10 of the main program: show the window of ScreenTranslator, F10 once more — hide it (like the other directions)."""
        flag = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Babelo" / "st_toggle.flag"
        with contextlib.suppress(Exception):
            if flag.exists():
                try:
                    mode = flag.read_text().strip()
                except Exception:
                    mode = ""
                flag.unlink()
                if str(self.root.state()) in ("withdrawn", "iconic") or mode == "show":
                    self.show_window()
                else:
                    self.win_state("hidden")
                    self.root.withdraw()

    def _poll(self):
        self._check_toggle_flag()
        with contextlib.suppress(queue.Empty):
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "snapshot":
                    self.on_snapshot()
                elif kind == "snapshot_done":
                    self.on_snapshot_done(*payload)
                elif kind == "live_toggle":
                    self.toggle_live()
                elif kind == "esc_key":
                    self.on_escape()
                elif kind == "live_frames":
                    self.on_live_frames(*payload)
                elif kind == "live_error":
                    self.on_live_error(payload)
                elif kind == "live_hide":
                    self._set_live_alpha(0.0)
                    self.root.update_idletasks()
                    self.root.after(60, payload.set)
                elif kind == "live_show":
                    self._set_live_alpha(1.0)
                elif kind == "live_clear":            # the page is scrolling: hide old translations
                    self._set_live_alpha(0.0)
                    self._remember_scene([])
                elif kind.startswith("offline_"):
                    self.on_offline_event(kind, payload)
                elif kind == "shot_key":
                    self.on_shot_key(payload)
                elif kind == "shot_done":
                    self.on_shot_done(payload)
                elif kind == "show":
                    self.show_window()
                elif kind == "quit":
                    self.quit()
                    return
        self._keep_banner_on_top()
        self.root.after(30, self._poll)

    def _keep_banner_on_top(self):
        """Once a second the banner is raised again (a full-screen player can cover it)."""
        now = time.monotonic()
        if self.banner is not None and self.banner.visible and now - getattr(self, "_banner_raised", 0) > 1:
            self._banner_raised = now
            with contextlib.suppress(Exception):
                self.banner.win.attributes("-topmost", True)
                self.banner.win.lift()

    def capture(self):
        """Screenshot of all monitors without our own windows on it (Tk thread)."""
        hide = not self.capture_hidden_ok and (self.live_windows or self.toast
                                               or (self.banner is not None and self.banner.visible))
        if hide:
            self._set_live_alpha(0.0)
            self.close_toast()
            self.root.update()
            time.sleep(0.06)
        try:
            return grab_all_monitors()
        finally:
            if hide:
                self._set_live_alpha(1.0)

    # ---- F9: recognize the screen, select and copy text ----
    def on_snapshot(self):
        if self.freeze:
            self.close_freeze()
            return
        if self.busy:
            return
        try:
            shots = self.capture()
        except Exception as exc:  # noqa: BLE001
            self.show_toast(tr("error_capture", error=exc), error=True)
            return
        self.busy = True
        self.show_toast(tr("working"))
        tags, started, live, writer = list(self.ocr_tags), time.monotonic(), self.live, self.writer

        def job():
            try:
                frames = []
                if live:   # live translation is on: what is selected and copied is the translation
                    for img, mon, blocks, trs in translate_screens(shots, tags, self.cache,
                                                                   bottom_band=LIVE_BOTTOM_BAND):
                        layout = {}
                        picture = render_translation(img, blocks, trs, writer=writer, layout=layout)
                        others = [b for b in analyze(img, tags, letters_only=False, mon=mon)
                                  if not any(_overlap_block(b, t) for t in blocks)]
                        self.shot_info[id(picture)] = (img, blocks, list(trs))
                        with contextlib.suppress(Exception):
                            from sv import history
                            history.add("screen", "", getattr(self, "target", ""), " ".join(b.text for b in blocks), " ".join(trs))
                        frames.append((picture, mon, selection_units(blocks + others, layout=layout)))
                else:      # just the text on the screen, in whatever language it is
                    for img, mon in shots:
                        found = analyze(img, tags, letters_only=False, mon=mon)
                        self.shot_info[id(img)] = (img, found, [b.text for b in found])
                        frames.append((img, mon, selection_units(found)))
                return frames, None
            except Exception as exc:  # noqa: BLE001
                log_error("F9 text recognition", type(exc), exc, exc.__traceback__)
                return None, exc

        def finished(fut):
            frames, exc = fut.result()
            self.events.put(("snapshot_done", (frames, exc, time.monotonic() - started)))

        self.worker.submit(job).add_done_callback(finished)

    def on_snapshot_done(self, frames, exc, seconds):
        self.busy = False
        self.close_toast()
        if exc is not None:
            text = describe_error(exc)
            self.status.set(text)
            self.show_toast(text, error=True)
            return
        count = sum(len(units) for _, _, units in frames)
        if not count:
            self.status.set(tr("no_text"))
            self.show_toast(tr("no_text"), error=True)
            return
        self.status.set(tr("found", count=count, seconds=f"{seconds:.1f}"))
        self.close_freeze()
        for picture, mon, units in frames:
            sel = SelectionWindow(self, picture, mon, units)
            sel.info = self.shot_info.get(id(picture))
            self.freeze.append(sel)
        if self.freeze:
            self.freeze[0].focus()
        self.refresh_banner()

    def open_editor(self, info):
        """Edit the recognised text and save it as TXT / Word / PDF / JPEG / PNG or send it; the text keeps its place and size."""
        from sv import st_editor
        img, blocks, texts = info
        order = reading_order(blocks)
        by_id = {id(b): t for b, t in zip(blocks, texts)}
        texts = [by_id[id(b)] for b in order]
        font_path = find_font_path()
        src = img.convert("RGB")
        items = []
        for b in order:
            box = (int(b.x0), int(b.y0), int(b.x1), int(b.y1))
            bg, fg, busy = estimate_colors(src, box)
            size = original_font_size(b, font_path)
            lines = sorted(b.lines, key=lambda l: l.y0)
            step = (lines[-1].y0 - lines[0].y0) / (len(lines) - 1) if len(lines) > 1 else size * 1.25
            items.append({"x": b.x0, "y": b.y0 - max(0.0, (step - b.lines[0].h) / 2), "w": b.x1 - b.x0, "h": b.y1 - b.y0,
                          "size_px": size, "line_h": max(step, size), "fg": fg, "bold": looks_bold(src, b, fg, bg, size, font_path)})
        sizes = sorted({round(it["size_px"], 1) for it in items})            # near-equal sizes become one: table cells look even
        groups, cur = [], []
        for v in sizes:
            if cur and v > cur[0] * 1.12:
                groups.append(cur)
                cur = []
            cur.append(v)
        if cur:
            groups.append(cur)
        for g in groups:
            mid = g[len(g) // 2]
            for it in items:
                if round(it["size_px"], 1) in g:
                    it["size_px"] = mid
        writer = self.writer
        render = lambda tx: render_translation(img, order, [t if t.strip() else " " for t in tx], writer=writer)
        plate = lambda: render_translation(img, order, [" "] * len(order), writer=writer)
        st_editor.EditorWindow(self.tk, self.root, getattr(self, "ui_lang", "ru"), items, texts, src.size, render, plate,
                               clipboard_image=image_to_clipboard)

    def close_freeze(self):
        for item in self.freeze:
            item.close()
        self.freeze = []
        self.shot_info = {}
        self.refresh_banner()

    def on_escape(self):
        """Esc turns the active mode off: the text recognition window first, then live translation."""
        if self.freeze:
            self.close_freeze()
        elif self.live:
            self.toggle_live()

    def refresh_banner(self):
        """The line at the top of the screen: which mode is on right now."""
        if self.banner is None:
            return
        parts = []
        if self.live:
            parts.append(tr("banner_live"))          # {live} is filled in by tr()
        if self.freeze:
            parts.append(tr("banner_ocr"))
        if parts:
            self.banner.show("     |     ".join(parts))
        else:
            self.banner.hide()

    def copy_to_clipboard(self, text):
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update_idletasks()
        short = " ".join(text.split())
        short = short if len(short) <= 60 else short[:57] + "…"
        self.show_toast(tr("copied", text=short), timeout=1800)

    # ---- F8: live translation ----
    def toggle_live(self):
        self.live = not self.live
        self.refresh_banner()
        self._minimize_for_live(self.live)
        if self.live:
            self.live_btn.config(text=tr("live_off_btn"))
            self.status.set(tr("live_enabled"))
            self.show_toast(tr("live_enabled"), timeout=2500)
            threading.Thread(target=self._live_loop, daemon=True).start()
        else:
            self.live_btn.config(text=tr("live_on_btn"))
            self.status.set(tr("live_disabled"))
            for win, _ in self.live_windows.values():
                with contextlib.suppress(Exception):
                    win.destroy()
            self.live_windows.clear()
            self.live_photos.clear()
            self._remember_scene([])
            self.refresh_banner()
            self.show_toast(tr("live_disabled"), timeout=1500)
        if self.tray is not None:
            with contextlib.suppress(Exception):
                self.tray.update_menu()

    def _minimize_for_live(self, on):
        """The program window is minimized while live translation runs, so it does not cover the
        bottom of the screen (games, videos). It comes back when live translation is turned off,
        if it was open before."""
        with contextlib.suppress(Exception):
            if on:
                self._was_open = self.root.state() == "normal"
                if self._was_open:
                    self.root.iconify()
            elif getattr(self, "_was_open", False):
                self._was_open = False
                self.root.deiconify()

    def _live_capture(self):
        """Live thread: screenshot without our overlay on it."""
        if self.capture_hidden_ok or not self.live_windows:
            return grab_all_monitors()
        hidden = threading.Event()        # this PC cannot exclude windows from screenshots:
        self.events.put(("live_hide", hidden))   # make the overlay invisible for a moment
        hidden.wait(1.0)
        try:
            return grab_all_monitors()
        finally:
            self.events.put(("live_show", None))

    def _live_loop(self):
        """Translates the screen again whenever it changes: scrolling, a new window or file,
        a new subtitle. While the text under the translations is moving they are hidden (they
        would stand in the wrong places) and come back as soon as it settles."""
        thumbs, cells, last = {}, {}, 0.0
        while self.live:
            if self.freeze or self.busy or time.monotonic() < self.shot_wait_until:
                time.sleep(0.1)            # (a screenshot is being taken: do not read the screen now)
                continue
            watch = bool(self.capture_hidden_ok) and bool(thumbs)
            if watch and time.monotonic() - last < LIVE_REFRESH:
                time.sleep(LIVE_WATCH)
                try:
                    now = {key_of(mon): screen_thumb(img) for img, mon in grab_all_monitors()}
                except Exception:  # noqa: BLE001
                    continue
                kinds = {screen_change(thumbs.get(k), t, cells.get(k)) for k, t in now.items()}
                if kinds == {"none"}:
                    continue
                if "scroll" in kinds:
                    self.events.put(("live_clear", None))
                    self._wait_until_still(now)
            started = time.monotonic()
            try:
                shots = self._live_capture()
                writer = self.writer
                result = translate_screens(shots, list(self.ocr_tags), self.cache,
                                           bottom_band=LIVE_BOTTOM_BAND)
                frames = [(mon, render_layer(img, blocks, tr_, writer=writer), len(blocks), img)
                          for img, mon, blocks, tr_ in result]
                thumbs = {key_of(mon): screen_thumb(img) for img, mon, _, _ in result}
                cells = {key_of(mon): text_cells(thumbs[key_of(mon)].size,
                                                  [b for b, t in zip(blocks, tr_) if t and not same_text(t, b.text)])
                         for img, mon, blocks, tr_ in result}
                last = time.monotonic()
                if self.live:
                    self.events.put(("live_frames", (frames, last - started)))
            except Exception as exc:  # noqa: BLE001
                log_error("live translation", type(exc), exc, exc.__traceback__)
                self.events.put(("live_error", exc))
                time.sleep(5)
            if not self.capture_hidden_ok:   # no cheap watching possible: plain repetition
                time.sleep(max(0.05, LIVE_INTERVAL - (time.monotonic() - started)))

    # ---- PrtScr / Win+Shift+S / Win+PrtScr: let the screenshot see the translation ----
    # ---- PrtScr / Win+Shift+S / Win+PrtScr / Snipping Tool: the translation on the screenshot ----
    def on_shot_key(self, kind):
        """A screenshot key was pressed (the key itself goes on to Windows)."""
        if kind == "escape":                      # the screen snip was cancelled
            if self.shot_wait_until:
                self.shot_wait_until = min(self.shot_wait_until, time.monotonic() + 0.5)
            return
        self.shot_key_at = time.monotonic()
        if self.live:                             # keep the translation still while an area is selected
            self.shot_wait_until = time.monotonic() + SHOT_WAIT

    def on_shot_done(self, where):
        self.shot_wait_until = 0.0
        self.show_toast(tr("shot_done"), timeout=2500)

    def recent_scenes(self):
        """Translations that were on the screen lately, newest first (any thread)."""
        now = time.monotonic()
        with self.scenes_lock:
            return [s for s in reversed(self.scenes) if s.gone is None or now - s.gone < SHOT_KEEP]

    def _remember_scene(self, frames):
        """frames [(monitor, layer, count, screen)] are on the screen now ([] = nothing is)."""
        now = time.monotonic()
        scene = None
        if frames and sum(f[2] for f in frames):
            scene = ShotScene([(mon, img, layer) for mon, layer, _count, img in frames])
        with self.scenes_lock:
            for old in self.scenes:
                if old.gone is None:
                    old.gone = now
            if scene is not None:
                self.scenes.append(scene)
            self.scenes = [x for x in self.scenes if x.gone is None or now - x.gone < SHOT_KEEP]
            while len(self.scenes) > 1 and sum(x.nbytes for x in self.scenes) > SHOT_MEMORY:
                self.scenes.pop(0)

    def _wait_until_still(self, previous, limit=1.5):
        """Waits (at most `limit` s) until two screenshots in a row are the same."""
        end = time.monotonic() + limit
        while self.live and time.monotonic() < end:
            time.sleep(LIVE_WATCH)
            try:
                now = {key_of(mon): screen_thumb(img) for img, mon in grab_all_monitors()}
            except Exception:  # noqa: BLE001
                return
            if all(screen_change(previous.get(k), t, None) == "none" for k, t in now.items()):
                return
            previous = now

    def on_live_frames(self, frames, seconds):
        if not self.live:
            return
        from PIL import ImageTk
        tk = self.tk
        seen = set()
        for mon, layer, _count, _screen in frames:
            key = key_of(mon)
            seen.add(key)
            if key not in self.live_windows:
                win = tk.Toplevel(self.root)
                win.overrideredirect(True)
                win.geometry(f"{mon['width']}x{mon['height']}+{mon['left']}+{mon['top']}")
                win.configure(bg=KEY_HEX)
                win.attributes("-topmost", True)
                with contextlib.suppress(tk.TclError):
                    win.attributes("-transparentcolor", KEY_HEX)
                label = tk.Label(win, bg=KEY_HEX, borderwidth=0, highlightthickness=0)
                label.place(x=0, y=0)
                win.update_idletasks()
                make_click_through(win)
                ok = exclude_from_capture(win)
                self.capture_hidden_ok = ok if self.capture_hidden_ok is None else (self.capture_hidden_ok and ok)
                self.live_windows[key] = (win, label)
            win, label = self.live_windows[key]
            photo = ImageTk.PhotoImage(layer)
            label.config(image=photo)
            self.live_photos[key] = photo          # keep a reference, or Tk drops the picture
            with contextlib.suppress(Exception):
                win.attributes("-topmost", True)   # stay above a player that went full screen
        for key in [k for k in self.live_windows if k not in seen]:
            with contextlib.suppress(Exception):
                self.live_windows.pop(key)[0].destroy()
            self.live_photos.pop(key, None)
        self._set_live_alpha(1.0)
        self._remember_scene(frames)
        count = sum(f[2] for f in frames)
        self.status.set(tr("live_status", count=count, seconds=f"{seconds:.1f}"))

    def on_live_error(self, exc):
        text = describe_error(exc)
        self.status.set(text)
        if time.monotonic() - self.last_live_error > 30:
            self.last_live_error = time.monotonic()
            self.show_toast(text, error=True)

    def _set_live_alpha(self, value):
        windows = [win for win, _ in self.live_windows.values()]
        if self.banner is not None and self.banner.win is not None:
            windows.append(self.banner.win)
        for win in windows:
            with contextlib.suppress(Exception):
                win.attributes("-alpha", value)

    # ---- small notice at the top of the main screen ----
    def show_toast(self, text, error=False, timeout=None):
        tk = self.tk
        self.close_toast()
        t = self.toast = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        tk.Label(t, text=text, bg="#b8442f" if error else "#16232c", fg="white",
                 font=("Segoe UI", 11), padx=16, pady=8, wraplength=600).pack()
        t.update_idletasks()
        top = 48 if self.banner is not None and self.banner.visible else 20
        t.geometry(f"+{(t.winfo_screenwidth() - t.winfo_reqwidth()) // 2}+{top}")
        make_click_through(t)
        exclude_from_capture(t)
        if error or timeout:
            t.after(timeout or 4000, lambda win=t: self.close_toast(win))

    def close_toast(self, only=None):
        if self.toast is not None and (only is None or only is self.toast):
            with contextlib.suppress(Exception):
                self.toast.destroy()
            self.toast = None

    def run(self):
        self.root.mainloop()


def describe_error(exc):
    if isinstance(exc, ModuleNotFoundError) and "winrt" in str(exc):
        return tr("error_winrt")
    if isinstance(exc, OfflineUnavailable):
        return tr("offline_missing") if not offline_installed() else tr("error_other", error=exc)
    if isinstance(exc, urllib.error.HTTPError) and exc.code in (429, 403):
        return tr("error_limit") + ("" if offline_installed() else " " + tr("offline_missing"))
    if isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)):
        return tr("error_net", error=exc) + ("" if offline_installed() else " " + tr("offline_missing"))
    return tr("error_other", error=f"{type(exc).__name__}: {exc}")


# ---------------------------------------------------------------- log of errors and crashes
# The program window can close without any message (a crash inside a library, an error in a
# background thread). The log keeps the traceback so the cause can be found afterwards.
LOG_FILE = OFFLINE_DIR.parent / "log.txt"     # %LOCALAPPDATA%\ScreenTranslate\log.txt
_log_file = None


def log_error(where, exc_type=None, exc_value=None, tb=None):
    """Writes an error with its traceback to the log. Never raises."""
    with contextlib.suppress(Exception):
        if _log_file is None:
            return
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        lines = [f"[{stamp}] {where}"]
        if exc_type is not None:
            lines += traceback.format_exception(exc_type, exc_value, tb)
        _log_file.write("\n".join(lines) + "\n")
        _log_file.flush()


def setup_log():
    """Opens the log and records errors from every thread, plus native crashes (faulthandler)."""
    global _log_file
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        _log_file = open(LOG_FILE, "a", encoding="utf-8", buffering=1)
    except OSError:
        return
    _log_file.write(f"\n=== start {time.strftime('%Y-%m-%d %H:%M:%S')}, Python {sys.version.split()[0]}\n")
    with contextlib.suppress(Exception):
        faulthandler.enable(file=_log_file, all_threads=True)   # a crash inside a library
    sys.excepthook = lambda t, v, tb: log_error("uncaught error", t, v, tb)

    def thread_hook(args):
        log_error(f"error in thread {getattr(args.thread, 'name', '?')}", args.exc_type, args.exc_value,
                  args.exc_traceback)
    threading.excepthook = thread_hook


def run_offline_setup():
    """`--setup-offline`, started by the installer: downloads the built-in translator with a small
    progress window. Closing the window stops the download (the program offers it again later)."""
    import tkinter as tk
    from tkinter import ttk
    set_ui_language(pick_ui_language(load_config()))
    if offline_installed():
        return
    root = tk.Tk()
    root.title(APP_NAME)
    root.resizable(False, False)
    with contextlib.suppress(Exception):
        root.iconbitmap(default=str(resource_path("st_app.ico")))
    frame = ttk.Frame(root, padding=16)
    frame.pack(fill="both", expand=True)
    bold = ("Segoe UI", 11, "bold") if sys.platform == "win32" else None
    ttk.Label(frame, text=tr("offline_download"), font=bold, wraplength=440).pack(anchor="w")
    info = tk.StringVar(value=tr("offline_downloading", percent=0, done=0,
                                 total=offline_download_size() // 1048576))
    ttk.Label(frame, textvariable=info, wraplength=440).pack(anchor="w", pady=(8, 6))
    bar = ttk.Progressbar(frame, length=440, maximum=1000)
    bar.pack(anchor="w")
    button = ttk.Button(frame, text="OK", command=root.destroy)
    state = {"stop": False}
    events = queue.Queue()

    def work():
        try:
            install_offline(lambda d, t: events.put(("progress", (d, t))), stop=lambda: state["stop"])
        except DownloadCancelled:
            return
        except Exception as exc:  # noqa: BLE001
            log_error("built-in translator download (installer)", type(exc), exc, exc.__traceback__)
            events.put(("failed", exc))
            return
        problem = offline_selftest()
        if problem:
            log_error(f"built-in translator self-test (installer): {problem}")
            events.put(("failed", RuntimeError(problem)))
        else:
            events.put(("done", None))

    def poll():
        last = None
        with contextlib.suppress(queue.Empty):
            while True:
                kind, payload = events.get_nowait()
                if kind == "progress":
                    last = payload
                elif kind == "done":
                    bar["value"] = 1000
                    info.set(tr("offline_ready"))
                    root.after(2000, root.destroy)
                    return
                elif kind == "failed":
                    info.set(tr("offline_failed", error=f"{type(payload).__name__}: {payload}"))
                    button.pack(anchor="e", pady=(10, 0))
                    return
        if last:
            done, total = last
            bar["value"] = int(1000 * done / max(total, 1))
            info.set(tr("offline_downloading", percent=int(100 * done / max(total, 1)),
                        done=done // 1048576, total=total // 1048576))
        root.after(200, poll)

    def close():
        state["stop"] = True
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", close)
    threading.Thread(target=work, daemon=True).start()
    root.after(200, poll)
    root.mainloop()
    state["stop"] = True


def main():
    if "--offline-worker" in sys.argv or "--screen-offline-worker" in sys.argv:   # helper process of the built-in translator
        offline_worker_main()
        return
    sys.argv = [a for a in sys.argv if a != "--screen"]
    set_dpi_aware()
    p = argparse.ArgumentParser(description="Screen Translator")
    p.add_argument("--to", default=None,
                   help="translate into this language (overrides the choice in the window), e.g. ru, de, zh-CN")
    p.add_argument("--tray", action="store_true", help="start hidden in the notification area")
    p.add_argument("--hidden", action="store_true", help="started by the main program: hidden, no tray icon, hotkeys active")
    p.add_argument("--setup-offline", action="store_true",
                   help="download the built-in translator (no internet needed afterwards) and exit")
    args = p.parse_args()
    setup_log()
    if args.setup_offline:
        run_offline_setup()
        return
    if not acquire_single_instance():
        if args.hidden:               # уже работает (например, старый значок у часов): молча выходим
            return
        import tkinter as tk
        from tkinter import messagebox
        set_ui_language(pick_ui_language(load_config()))
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(tr("app_title"), tr("already_running"), parent=root)
        root.destroy()
        return
    if args.hidden:
        with contextlib.suppress(Exception):
            if autostart_enabled():   # отдельный автозапуск больше не нужен: ScreenTranslator стартует вместе с главной программой
                set_autostart(False)
    App(forced_target=args.to, start_hidden=args.tray or args.hidden, managed=args.hidden).run()


if __name__ == "__main__":
    main()
