"""Захват области экрана, распознавание текста (OCR Windows), автоопределение языка, перевод,
защита от повторов и управление чёрной плашкой с переводом."""
import asyncio
import ctypes
import difflib
import queue
import re
import threading
import time
from collections import OrderedDict

import mss
from PIL import Image, ImageOps
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import (
    BitmapAlphaMode,
    BitmapPixelFormat,
    SoftwareBitmap,
)
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

from sv import tessocr
from sv.config import log
from sv.translate import CJK, LANGS, OCR_LANGS, detect, same_language
from sv.translate import translate as translate_text


def select_region(master):
    """Полноэкранный полупрозрачный слой: выделите мышью область субтитров. Возвращает dict или None."""
    import tkinter as tk

    result = {}
    top = tk.Toplevel(master)
    top.attributes("-fullscreen", True)
    top.attributes("-topmost", True)
    top.attributes("-alpha", 0.3)
    top.configure(bg="black", cursor="cross")
    canvas = tk.Canvas(top, bg="black", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    canvas.create_text(
        top.winfo_screenwidth() // 2, 70,
        text="Выделите мышью область, где появляются субтитры.   Esc — отмена",
        fill="white", font=("Segoe UI", 22),
    )
    state = {"x0": 0, "y0": 0, "rect": None}

    def on_press(e):
        state["x0"], state["y0"] = e.x_root, e.y_root
        if state["rect"]:
            canvas.delete(state["rect"])
        state["rect"] = canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=3)

    def on_drag(e):
        if state["rect"]:
            canvas.coords(state["rect"], state["x0"], state["y0"], e.x_root, e.y_root)

    def on_release(e):
        x0, y0, x1, y1 = state["x0"], state["y0"], e.x_root, e.y_root
        w, h = abs(x1 - x0), abs(y1 - y0)
        if w > 20 and h > 10:
            result["region"] = {"left": min(x0, x1), "top": min(y0, y1), "width": w, "height": h}
        top.destroy()

    top.bind("<ButtonPress-1>", on_press)
    top.bind("<B1-Motion>", on_drag)
    top.bind("<ButtonRelease-1>", on_release)
    top.bind("<Escape>", lambda e: top.destroy())
    top.focus_force()
    top.grab_set()
    master.wait_window(top)
    return result.get("region")


def preprocess(img, cfg, scale=None, thr=None):
    """Подготовка кадра. Возвращает (картинка для OCR, доля «чернил» после порога).
    scale/thr - подобранные для этой области значения (иначе из настроек)."""
    img = img.convert("L")
    scale = max(1, int(scale if scale is not None else cfg["scale"]))
    if scale > 1:
        img = img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
    thr = int(thr if thr is not None else cfg["threshold"])
    ink = 1.0
    if thr > 0:
        hist = img.histogram()
        if sum(hist[thr + 1:]) > 0.35 * img.width * img.height:
            thr = 0           # светлый фон (страница PDF, браузер): не бинаризуем по яркости, а выравниваем контраст
    if thr > 0:
        # светлый текст -> чёрный на белом фоне
        img = img.point(lambda p: 0 if p > thr else 255)
        ink = img.histogram()[0] / float(img.width * img.height)
    else:
        img = ImageOps.autocontrast(img)
    return img.convert("RGBA"), ink


def text_quality(text, lang):
    """Оценка 0..1, насколько распознанный текст похож на настоящий текст на этом языке (а не на мусор)."""
    chars = [ch for ch in text if not ch.isspace()]
    words = re.findall(r"[^\W_]+(?:['’\-][^\W_]+)*", text, re.U)
    if not chars or not words:
        return 0.0
    letters = sum(1 for ch in chars if ch.isalpha()) / len(chars)
    def good(w):
        if len(w) < 2 or not w.isalpha():
            return False
        rest = w[1:]
        return not (any(ch.isupper() for ch in rest) and any(ch.islower() for ch in rest))   # «UuTaTb» - мусор
    wordfrac = sum(1 for w in words if good(w)) / len(words)
    script = script_ratio(text, lang)
    det = 0.5
    if len(text) >= 12:
        g, p = detect(text)
        det = p if g == lang else 0.2
    return 0.2 * letters + 0.45 * wordfrac + 0.15 * script + 0.2 * det


async def recognize(engine, img):
    """Возвращает (текст, рамка текста (x, y, w, h) в пикселях img или None)."""
    r, g, b, a = img.split()
    bgra = Image.merge("RGBA", (b, g, r, a))
    writer = DataWriter()
    writer.write_bytes(bytearray(bgra.tobytes()))
    bmp = SoftwareBitmap(BitmapPixelFormat.BGRA8, img.width, img.height, BitmapAlphaMode.PREMULTIPLIED)
    bmp.copy_from_buffer(writer.detach_buffer())
    result = await engine.recognize_async(bmp)
    x0 = y0 = 10 ** 9
    x1 = y1 = -1
    try:
        for line in result.lines:
            for word in line.words:
                rc = word.bounding_rect
                x0, y0 = min(x0, rc.x), min(y0, rc.y)
                x1, y1 = max(x1, rc.x + rc.width), max(y1, rc.y + rc.height)
    except Exception:
        x1 = -1
    bbox = (x0, y0, x1 - x0, y1 - y0) if x1 >= 0 else None
    return result.text, bbox


_SCRIPT = {"ru": "cyr", "uk": "cyr", "bg": "cyr", "el": "gre", "ar": "ara", "he": "heb", "th": "tha",
           "hi": "dev", "ja": "cjk", "zh": "cjk", "ko": "hangul"}


def _char_script(ch):
    cp = ord(ch)
    if 0x400 <= cp <= 0x52F:
        return "cyr"
    if 0x370 <= cp <= 0x3FF:
        return "gre"
    if 0x600 <= cp <= 0x6FF:
        return "ara"
    if 0x590 <= cp <= 0x5FF:
        return "heb"
    if 0xE00 <= cp <= 0xE7F:
        return "tha"
    if 0x900 <= cp <= 0x97F:
        return "dev"
    if 0xAC00 <= cp <= 0xD7AF or 0x1100 <= cp <= 0x11FF:
        return "hangul"
    if 0x3040 <= cp <= 0x30FF or 0x4E00 <= cp <= 0x9FFF:
        return "cjk"
    return "lat"


def script_ratio(text, code):
    """Доля букв текста, написанных алфавитом языка code (1.0, если букв слишком мало для оценки)."""
    letters = [c for c in text if c.isalpha()]
    if len(letters) < 4:
        return 1.0
    want = _SCRIPT.get(code, "lat")
    return sum(1 for c in letters if _char_script(c) == want) / len(letters)


SPEAKER_RE = re.compile(r"^\s*[A-ZА-ЯЁ][\w .'\-]{0,24}:\s+")
_CJK_CH = "　-鿿가-힯＀-￯"
CJK_SPACE_RE = re.compile(rf"(?<=[{_CJK_CH}]) +(?=[{_CJK_CH}])")


def clean(text, cfg, lang):
    text = re.sub(r"\s*[•●▪■◦·►▶→➔➜➤⇒]\s*", ". ", text)
    text = re.sub(r"(\w)-\s*\n\s*(\w)", r"\1\2", text)           # перенос слова по слогам на конце строки
    text = text.replace("\n", " ").replace("\r", " ")
    text = re.sub(r"[|_~^<>\\\[\]{}]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    if lang in CJK:
        # распознавание китайского/японского/корейского вставляет пробелы между знаками
        text = CJK_SPACE_RE.sub("", text)
    if cfg["skip_speaker_name"]:
        text = SPEAKER_RE.sub("", text, count=1)
    return text


def make_native_engine(code):
    """Движок распознавания Windows именно для этого языка или None, если он не установлен."""
    info = LANGS.get(code)
    if not info or not info["ocr"]:
        return None
    try:
        return OcrEngine.try_create_from_language(Language(info["ocr"]))
    except Exception as e:
        log(f"Ошибка запуска распознавания ({info['ocr']}): {e}")
        return None


def make_engine(code):
    """Движок для языка. Если пакет распознавания этого языка не установлен, берём установленный язык
    с тем же алфавитом (латиница: английский и т.д.): текст читается, пусть и без части диакритики."""
    e = make_native_engine(code)
    if e is not None:
        return e
    if tessocr.available(code):
        return tessocr.TessEngine(code)
    want = _SCRIPT.get(code, "lat")
    for c, info in LANGS.items():
        if c != code and info["ocr"] and _SCRIPT.get(c, "lat") == want and not info.get("cjk_only"):
            e2 = make_native_engine(c)
            if e2 is not None:
                log(f"Для языка «{LANGS[code]['name']}» нет своего распознавания: использую «{info['name']}» (тот же алфавит).")
                return e2
    return None


def ocr_available(code):
    return make_engine(code) is not None


def ocr_native(code):
    """Есть ли «настоящее» распознавание этого языка (Windows или встроенное)."""
    return make_native_engine(code) is not None or tessocr.available(code)


def ocr_kind(code):
    if make_native_engine(code) is not None:
        return "windows"
    return "builtin" if tessocr.available(code) else ("alike" if make_engine(code) is not None else None)


class PhraseMemory:
    """Помнит уже озвученные фразы (и их переводы), чтобы не повторять одно и то же."""

    def __init__(self):
        self.items = OrderedDict()
        self.lock = threading.Lock()

    @staticmethod
    def norm(text):
        return re.sub(r"[\W_]+", " ", text.lower()).strip()

    def lookup(self, text, ratio=0.92):
        """(найдена ли такая фраза, её перевод или None)."""
        n = self.norm(text)
        if not n:
            return False, None
        ratio = max(ratio, 0.92)
        with self.lock:
            if n in self.items:
                return True, self.items[n]
            if len(n) < 12:                    # короткие фразы сравниваем только точно
                return False, None
            sm = difflib.SequenceMatcher(autojunk=False)
            sm.set_seq2(n)
            for key, tr in reversed(self.items.items()):
                sm.set_seq1(key)
                if sm.real_quick_ratio() >= ratio and sm.quick_ratio() >= ratio and sm.ratio() >= ratio:
                    return True, tr
        return False, None

    def add(self, text, translation, cap):
        n = self.norm(text)
        if not n:
            return
        with self.lock:
            self.items[n] = translation
            self.items.move_to_end(n)
            while len(self.items) > max(10, int(cap)):
                self.items.popitem(last=False)

    def clear(self):
        with self.lock:
            self.items.clear()


def ratio(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0


def foreground_key():
    """Окно в фокусе: (дескриптор, заголовок). Меняется при открытии нового окна или вкладки."""
    try:
        u = ctypes.windll.user32
        h = u.GetForegroundWindow()
        buf = ctypes.create_unicode_buffer(256)
        u.GetWindowTextW(h, buf, 255)
        return (h, buf.value)
    except Exception:
        return None


class Reader(threading.Thread):
    """Фоновый поток: читает область экрана, определяет язык, переводит и отправляет фразы на озвучку."""

    def __init__(self, cfg, speaker):
        super().__init__(daemon=True)
        self.cfg = cfg
        self.speaker = speaker
        self._unit_txt = {}
        self._unit_gen = 0
        self._unit_shown = False
        speaker.on_unit = self._on_unit
        self.active = threading.Event()      # озвучка включена
        self.test_flag = threading.Event()   # запрос на пробное распознавание
        self.test_q = queue.Queue()          # результат пробного распознавания
        self.quit = False
        self.ocr_missing_cap = None          # имя компонента Windows, если нет ни одного языка распознавания
        self.on_overlay = None               # callback(rect, text); rect=None -> убрать плашку
        self.current_lang = None             # язык субтитров, определённый сейчас
        self.memory = PhraseMemory()
        self.engines = {}
        self.engine_fail = {}
        self.probe_n = 0
        self.switch_to = None
        self.switch_n = 0
        self.back_n = 0
        self.loop = None
        self.beat = time.time()              # метка живости потока (проверяется приложением)
        self.fg = None
        self.fg_reset_at = 0.0

    # ------------------------------------------------------------------ движки и языки
    def get_engine(self, code):
        e = self.engines.get(code)
        if e is not None:
            return e
        if time.time() - self.engine_fail.get(code, 0) < 20:
            return None
        e = make_engine(code)
        if e is None:
            if code not in self.engine_fail:
                log(f"Нет распознавания текста Windows для языка «{LANGS[code]['name']}».")
            self.engine_fail[code] = time.time()
        else:
            self.engines[code] = e
        return e

    def available(self):
        src = self.cfg["source_lang"]
        tgt = self.cfg["target_lang"]
        if self.cfg["translate_off"] and tgt in OCR_LANGS:
            cands = [tgt]                                  # перевод выключен: только язык озвучки
        elif src == "auto":
            cands = [c for c in self.cfg["auto_candidates"] if c in OCR_LANGS] or ["ru"]
        else:
            cands = [src] if src in OCR_LANGS else ["ru"]
        avail = [c for c in cands if self.get_engine(c)]
        self.ocr_missing_cap = None if avail else LANGS[cands[0]]["cap"]
        return avail

    def read(self, proc, code):
        eng = self.engines[code]
        if isinstance(eng, tessocr.TessEngine):
            text, bbox = eng.recognize(proc)
        else:
            text, bbox = self.loop.run_until_complete(recognize(eng, proc))
        return clean(text, self.cfg, code), bbox

    def _ocr_override(self):
        try:
            a = self.cfg["areas"][self.cfg["area_idx"]]
            o = a.get("ocr") or {}
            return {"scale": o.get("scale"), "thr": o.get("thr")}
        except Exception:
            return {}

    def _maybe_tune(self, img, lang, text, bbox):
        """Текст похож на мусор: пробуем другой масштаб/контраст и запоминаем лучший вариант для этой области."""
        if not self.cfg["auto_tune"] or len(text) < 6 or time.time() - getattr(self, "_tune_at", 0) < 25:
            return text, bbox
        q0 = text_quality(text, lang)
        if q0 >= 0.72:
            return text, bbox
        self._tune_at = time.time()
        cur = self._ocr_override()
        cur_s = cur.get("scale") or int(self.cfg["scale"])
        cur_t = cur.get("thr") if cur.get("thr") is not None else int(self.cfg["threshold"])
        best = (q0 * (sum(ch.isalpha() for ch in text) ** 0.5), cur_s, cur_t, text, bbox)
        for s in (2, 3, 4):
            for t in {int(self.cfg["threshold"]), 0}:
                if (s, t) == (cur_s, cur_t):
                    continue
                try:
                    p2, _ink = preprocess(img, self.cfg, s, t)
                    t2, b2 = self.read(p2, lang)
                except Exception:
                    continue
                sc = text_quality(t2, lang) * (sum(ch.isalpha() for ch in t2) ** 0.5)
                if sc > best[0]:
                    best = (sc, s, t, t2, b2)
        if best[1:3] != (cur_s, cur_t) and best[0] > 1.15 * (q0 * (sum(ch.isalpha() for ch in text) ** 0.5)):
            try:
                self.cfg["areas"][self.cfg["area_idx"]]["ocr"] = {"scale": best[1], "thr": best[2]}
                self.cfg.save()
            except Exception:
                pass
            log(f"Подобраны настройки распознавания для области: масштаб ×{best[1]}, "
                f"{'контраст' if best[2] == 0 else 'порог ' + str(best[2])}.")
            return best[3], best[4]
        return text, bbox

    def pick_language(self, proc, ink, avail, cur):
        """Определяет язык субтитров. Возвращает (язык, текст, рамка).
        Язык меняется только при уверенном определении, совпадении алфавита и двух кадрах подряд,
        чтобы случайная ошибка не включала перевод посреди обычных субтитров."""
        min_chars = int(self.cfg["min_chars"])
        tgt = self.cfg["target_lang"]
        if cur not in avail:
            cur = tgt if tgt in avail else avail[0]
        text, bbox = self.read(proc, cur)
        if len(avail) == 1 or ink < 0.002:
            self.switch_to, self.switch_n = None, 0
            return cur, text, bbox
        # прочитано не на языке озвучки: проверяем, не вернулись ли субтитры на него
        # (русский текст не переводится, поэтому возврат на язык озвучки должен быть быстрым)
        if cur != tgt and tgt in avail:
            self.back_n += 1
            if self.back_n % 2 == 0:
                t0, b0 = self.read(proc, tgt)
                g0, p0 = detect(t0) if len(t0) >= 12 else (None, 0.0)
                if (len(t0) >= max(min_chars, int(len(text) * 0.6)) and script_ratio(t0, tgt) >= 0.8
                        and (g0 == tgt or (g0 is None and _SCRIPT.get(tgt) not in (None, _SCRIPT.get(cur))))
                        and (g0 is None or p0 >= 0.8)):
                    self.switch_to, self.switch_n = None, 0
                    return tgt, t0, b0
        guess, prob = detect(text) if len(text) >= 12 else (None, 0.0)
        if guess and guess != cur and script_ratio(text, guess) < 0.6:
            guess = None                                   # алфавит не тот - определение ошибочное
        want = guess if (guess and guess != cur and guess in avail and prob >= 0.95) else None
        if want:
            self.switch_n = self.switch_n + 1 if self.switch_to == want else 1
            self.switch_to = want
            if self.switch_n >= 2:
                t2, b2 = self.read(proc, want)
                if (len(t2) >= max(min_chars, int(len(text) * 0.6)) and script_ratio(t2, want) >= 0.6):
                    self.switch_to, self.switch_n = None, 0
                    return want, t2, b2
            return cur, text, bbox
        self.switch_to, self.switch_n = None, 0
        poor = len(text) < min_chars or script_ratio(text, cur) < 0.6
        if not poor and len(text) >= 25 and guess != cur:
            g2, p2 = detect(text)                          # не опознаётся как текущий язык: возможно, читаем не тем движком
            if g2 != cur or p2 < 0.8:
                poor = True
        self.probe_n += 1
        if poor and self.probe_n % 2 == 0:           # раз в 4 кадра пробуем остальные языки
            for c in avail:
                if c == cur:
                    continue
                t, b = self.read(proc, c)
                g, p = detect(t) if len(t) >= 12 else (None, 0.0)
                if g == c and p >= 0.9 and script_ratio(t, c) >= 0.6:
                    return c, t, b
        return cur, text, bbox

    def _extension(self, old, new):
        """Если new = old + продолжение (появилась вторая строка субтитра), возвращает только продолжение."""
        sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
        m = sm.find_longest_match(0, len(old), 0, len(new))
        if m.size < 0.8 * len(old) or m.a > 3 or m.b > 5 or m.a + m.size < len(old) - 3:
            return None
        rem = new[m.b + m.size:].strip(" ,.-—")
        return rem if len(rem) >= int(self.cfg["min_chars"]) else None

    def _say_units(self, src, full_tr, lang, tgt, mode, rect=None):
        """Режимы «оригинал, затем перевод»: по слову, по фразам, по предложениям или весь текст.
        rect: где показывать плашку с озвучиваемым куском (None - без плашки)."""
        if mode == "all":
            units = [src]
        elif mode == "sent":
            units = [u for u in re.split(r"(?<=[.!?…])\s+", src) if u.strip()]
        elif mode == "phrase":
            from sv.docreader import split_phrases
            units = [src[a:b] for a, b in split_phrases(src, 0)]
        else:
            units = re.findall(r"\w+(?:['’\-]\w+)*", src, re.U)
            if len(units) > 40:                       # слишком длинный текст: читаем по предложениям
                units = [u for u in re.split(r"(?<=[.!?…])\s+", src) if u.strip()]
        self._unit_gen += 1
        gen = self._unit_gen
        self._unit_txt = {}
        for i, u in enumerate(units):
            t = full_tr if mode == "all" else (translate_text(u, lang, tgt) or "")
            to = ("sv", gen, i, "o")
            self._unit_txt[to] = (u, rect)
            self.speaker.say(u, lang, tag=to)
            if t:
                tt = ("sv", gen, i, "t")
                self._unit_txt[tt] = (t, rect)
                self.speaker.say(t, tgt, tag=tt)

    def _on_unit(self, kind, tag):
        """Из потока озвучки: показываем плашку с тем куском, который сейчас звучит."""
        item = self._unit_txt.get(tag)
        if kind == "start" and item and item[1] is not None:
            self._unit_shown = True
            self._overlay(item[1], item[0])

    def _hide_unit_plate(self):
        if self._unit_shown and self.speaker.backlog() == 0:
            self._unit_shown = False
            self._overlay(None)

    # ------------------------------------------------------------------ плашка с переводом
    def _overlay(self, rect, text=""):
        cb = self.on_overlay
        if cb:
            try:
                cb(rect, text)
            except Exception as e:
                log(f"Плашка: {e}")

    def _prect(self, bbox, plate):
        """Прямоугольник плашки: поверх оригинала или (режим «оригинал оставить») рядом с ним."""
        r = self._rect(bbox)
        if plate != "below":
            return r
        l, t, w, h = r
        try:
            sh = int(ctypes.windll.user32.GetSystemMetrics(1))
        except Exception:
            sh = 10 ** 6
        if t + 2 * h + 4 <= sh:
            return l, t + h + 4, w, h
        return l, max(0, t - h - 4), w, h

    def _rect(self, bbox):
        """Прямоугольник на экране (left, top, w, h), закрывающий оригинальный текст."""
        reg = self.cfg["region"]
        s = max(1, int(self.cfg["scale"]))
        pad = int(self.cfg["overlay_pad"])
        x, y, w, h = bbox
        cx = reg["left"] + (x + w / 2) / s
        top = reg["top"] + y / s - pad
        height = h / s + 2 * pad
        width = min(reg["width"], (w / s) * 1.3 + 2 * pad)       # запас под более длинный перевод
        left = max(reg["left"], min(cx - width / 2, reg["left"] + reg["width"] - width))
        return int(left), int(top), int(width), int(height)

    # ------------------------------------------------------------------ основной цикл
    def run(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        cur = None
        last_read = last_spoken = ""
        empty = 0
        shown_src = shown_tr = ""
        last_rect = None
        overlay_on = False
        warned_tr = False
        last_err = ""

        with mss.mss() as sct:
            while not self.quit:
                self.beat = time.time()
                self._hide_unit_plate()
                try:
                    # новое окно или вкладка: сбрасываем состояние распознавания и начинаем заново
                    fg = foreground_key()
                    if fg is not None and fg != self.fg:
                        first = self.fg is None
                        self.fg = fg
                        if not first and time.time() - self.fg_reset_at > 1.5:
                            self.fg_reset_at = time.time()
                            cur = None
                            last_read = ""
                            empty = 0
                            self.engines.clear()
                            self.engine_fail.clear()
                            self.switch_to, self.switch_n, self.probe_n, self.back_n = None, 0, 0, 0
                            if overlay_on:
                                self._overlay(None)
                                overlay_on = False
                                shown_src = ""
                            try:
                                sct.close()
                                sct = mss.mss()
                            except Exception:
                                pass
                    active = self.active.is_set() and self.cfg["region"]
                    if not active and not self.test_flag.is_set():
                        if overlay_on:
                            self._overlay(None)
                            overlay_on = False
                        last_read = last_spoken = shown_src = ""
                        empty = 0
                        time.sleep(0.1)
                        continue

                    avail = self.available()
                    if not avail:
                        if self.test_flag.is_set():
                            self.test_flag.clear()
                            self.test_q.put("Не установлено распознавание текста Windows ни для одного языка.")
                        time.sleep(0.5)
                        continue

                    reg = self.cfg["region"]
                    if not reg:
                        self.test_flag.clear()
                        self.test_q.put("Область субтитров не выбрана.")
                        continue
                    shot = sct.grab(reg)
                    img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
                    proc, ink = preprocess(img, self.cfg, **self._ocr_override())
                    lang, text, bbox = self.pick_language(proc, ink, avail, cur)
                    if lang not in avail or (self.cfg["translate_off"] and lang != self.cfg["target_lang"]
                                             and self.cfg["target_lang"] in avail):
                        lang = self.cfg["target_lang"] if self.cfg["target_lang"] in avail else avail[0]
                        text, bbox = self.read(proc, lang)      # проверка: язык должен быть из выбранных
                    cur = lang
                    self.current_lang = lang
                    text, bbox = self._maybe_tune(img, lang, text, bbox)

                    if self.test_flag.is_set():
                        self.test_flag.clear()
                        self.test_q.put(f"Язык: {LANGS[lang]['name']}\n{text or '(текст не найден)'}")
                        if not self.active.is_set():
                            continue

                    tgt = self.cfg["target_lang"] if self.cfg["target_lang"] in LANGS else "ru"
                    off = bool(self.cfg["translate_off"])
                    mode = self.cfg["sub_mode"]
                    same = off or mode == "orig" or lang == tgt or same_language(lang, tgt)   # перевод выключен или язык совпал - только озвучка
                    voice_lang = lang if (off or mode == "orig") else tgt
                    min_chars = int(self.cfg["min_chars"])
                    same_ratio = float(self.cfg["same_ratio"])

                    # текст другим алфавитом, чем язык распознавания (например, английский при русском движке) -
                    # это не наши субтитры: не озвучиваем и не трогаем
                    foreign = len(text) >= min_chars and script_ratio(text, lang) < 0.5
                    if len(text) < min_chars or foreign:
                        empty += 1
                        if empty >= 3 and overlay_on:        # субтитр исчез - убираем плашку
                            self._overlay(None)
                            overlay_on = False
                            shown_src = ""
                        if empty >= 4:
                            last_read = last_spoken = ""
                        time.sleep(float(self.cfg["interval"]))
                        continue
                    empty = 0

                    if off or not self.cfg["overlay"] or self.on_overlay is None or not bbox:
                        plate = None
                    elif same:
                        plate = "orig" if self.cfg["overlay_highlight"] else None    # язык совпал: плашка с тем же текстом ради подсветки
                    elif mode == "replace":
                        plate = "tr"                                                # перевод поверх оригинала
                    elif mode == "keep":
                        plate = "below"                                             # перевод рядом, оригинал остаётся
                    else:
                        plate = None
                    use_overlay = plate is not None
                    if use_overlay:
                        rect = self._prect(bbox, plate)
                        if not shown_src or ratio(text, shown_src) < same_ratio:
                            _, cached = self.memory.lookup(text, same_ratio)
                            shown_src, shown_tr = text, (text if plate == "orig" else (cached or "…"))
                            self._overlay(rect, shown_tr)
                            overlay_on, last_rect = True, rect
                        elif last_rect is None or max(abs(a - b) for a, b in zip(rect, last_rect)) > 6:
                            self._overlay(rect, shown_tr)
                            overlay_on, last_rect = True, rect
                    elif overlay_on:
                        self._overlay(None)
                        overlay_on = False
                        shown_src = ""

                    # фраза должна быть стабильной два кадра подряд
                    stable = ratio(text, last_read) > 0.97
                    last_read = text
                    if stable:
                        ext = None
                        if last_spoken and len(text) > len(last_spoken) * 1.1:
                            ext = self._extension(last_spoken, text)     # дописалась вторая строка
                        playing_now = ext is None and bool(last_spoken) and ratio(text, last_spoken) >= same_ratio
                        seen = ext is None and bool(self.cfg["dedupe"]) and self.memory.lookup(text, same_ratio)[0]
                        if ext is not None or (not playing_now and not seen):
                            say_src = ext if ext is not None else text
                            tr_full = None
                            out = say_src
                            if not same:
                                tr_part = translate_text(say_src, lang, tgt)
                                if not tr_part:
                                    if not warned_tr:
                                        warned_tr = True
                                        log(f"Перевод {LANGS[lang]['name']} → {LANGS[tgt]['name']} недоступен: "
                                            "установите языковые пакеты на вкладке «Язык и перевод». "
                                            "Оригинал на экране не закрывается и не озвучивается.")
                                    if overlay_on:
                                        self._overlay(None)
                                        overlay_on = False
                                        shown_src = ""
                                    last_spoken = text
                                    time.sleep(float(self.cfg["interval"]))
                                    continue
                                warned_tr = False
                                out = tr_part
                                tr_full = tr_part
                                if use_overlay:
                                    if ext is not None:
                                        tr_full = translate_text(text, lang, tgt) or tr_part
                                    shown_tr = tr_full
                                    self._overlay(self._prect(bbox, plate), tr_full)
                                    overlay_on, last_rect = True, self._prect(bbox, plate)
                            log("» " + say_src + ("\n→ " + out if not same else ""))
                            self.memory.add(text, tr_full, self.cfg["dedupe_memory"])
                            if not same and mode in ("word", "phrase", "sent", "all"):
                                uplate = bool(self.cfg["overlay"]) and self.on_overlay is not None and bbox
                                self._say_units(say_src, out, lang, tgt, mode, self._prect(bbox, "below") if uplate else None)
                            else:
                                self.speaker.say(out, voice_lang)
                            last_spoken = text
                    time.sleep(float(self.cfg["interval"]))
                except Exception as e:
                    if str(e) != last_err:
                        log(f"Ошибка чтения субтитров: {e}")
                        last_err = str(e)
                    time.sleep(0.5)
        if overlay_on:
            self._overlay(None)
