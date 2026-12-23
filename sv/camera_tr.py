"""Камера в ScreenTranslator: навести на цель, поймать фокус, снять, прочитать даже мелкий текст,
перевести на любой язык; результат можно приближать, править, копировать, озвучивать и отправлять.

Камера — OpenCV (DirectShow). Всё остальное (резкость, подготовка снимка, чтение текста) работает
на Pillow/numpy и распознавателе Windows, поэтому проверяется и без камеры."""
import contextlib
import os
import queue
import re
import sys
import threading
import time
import urllib.parse

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

# ------------------------------------------------------------------ тексты (ru / en)
_LANG = ["en"]
_S = {
    "title": ("Камера — снять и перевести", "Camera — shoot and translate"),
    "hint": ("Наведите рамку на текст. Щёлкните по картинке — рамка перейдёт туда, колесо мыши меняет её размер.",
             "Aim the frame at the text. Click the picture to move the frame, mouse wheel resizes it."),
    "opening": ("Открываю камеру…", "Opening the camera…"),
    "nocam": ("Камера не найдена или занята другой программой. Можно открыть готовое фото кнопкой «Из файла».",
              "No camera found or it is busy. You can open a ready photo with “From file”."),
    "nocv": ("В этой сборке нет модуля камеры. Можно открыть готовое фото кнопкой «Из файла».",
             "This build has no camera module. You can open a ready photo with “From file”."),
    "focus_bad": ("Фокус не пойман — наведитесь на текст и держите ровно", "Not in focus — aim at the text and hold steady"),
    "focus_mid": ("Почти резко — держите ровно", "Almost sharp — hold steady"),
    "focus_ok": ("Фокус пойман — можно снимать", "In focus — ready to shoot"),
    "shoot": ("Снять", "Shoot"),
    "force": ("Фокус не пойман. Нажмите «Снять» ещё раз, чтобы снять без проверки.",
              "Not in focus. Press “Shoot” again to shoot without the check."),
    "focus": ("Поймать фокус", "Catch focus"),
    "focusing": ("Ловлю фокус…", "Catching focus…"),
    "focus_done": ("Фокус подобран автоматически", "Focus set automatically"),
    "focus_manual": ("Эта камера не управляется программой: отодвиньте или придвиньте её, пока индикатор не станет зелёным.",
                     "This camera cannot be focused by the program: move it closer or farther until the bar turns green."),
    "auto": ("Снимать самому, когда фокус пойман", "Shoot by itself when in focus"),
    "file": ("Из файла", "From file"),
    "cam": ("Камера", "Camera"),
    "close": ("Закрыть", "Close"),
    "sharp": ("Резкость", "Sharpness"),
    "res": ("Разрешение", "Resolution"),
    "r_title": ("Распознанный и переведённый текст", "Recognized and translated text"),
    "src": ("Распознанный текст (можно исправить)", "Recognized text (editable)"),
    "dst": ("Перевод (можно исправить)", "Translation (editable)"),
    "to": ("Перевести на:", "Translate into:"),
    "translate": ("Перевести", "Translate"),
    "copy": ("Копировать", "Copy"),
    "c_src": ("Копировать текст", "Copy text"),
    "c_dst": ("Копировать перевод", "Copy translation"),
    "c_both": ("Копировать оба", "Copy both"),
    "c_img": ("Копировать фото", "Copy photo"),
    "read": ("Читать", "Read aloud"),
    "stop": ("Стоп", "Stop"),
    "r_src": ("Читать текст", "Read text"),
    "r_dst": ("Читать перевод", "Read translation"),
    "send": ("Отправить", "Send"),
    "mail": ("По почте", "By e-mail"),
    "tg": ("В Telegram", "To Telegram"),
    "wa": ("В WhatsApp", "To WhatsApp"),
    "save_txt": ("Сохранить в файл .txt", "Save to .txt file"),
    "save_img": ("Сохранить фото", "Save photo"),
    "again": ("Ещё снимок", "Another shot"),
    "tab_text": ("Текст", "Text"),
    "tab_photo": ("Фото", "Photo"),
    "reading": ("Читаю текст на фото…", "Reading the text in the photo…"),
    "translating": ("Перевожу…", "Translating…"),
    "done": ("Готово. Ctrl + колесо (или щипок на тачпаде) — приблизить и отдалить.",
             "Done. Ctrl + wheel (or touchpad pinch) zooms in and out."),
    "empty": ("Текст на фото не найден. Снимите ближе, при хорошем свете и в фокусе.",
              "No text found in the photo. Shoot closer, in good light and in focus."),
    "copied": ("Скопировано", "Copied"),
    "saved": ("Сохранено: ", "Saved: "),
    "novoice": ("Нет голоса для этого языка. Добавьте его: Параметры Windows → Время и язык → Речь.",
                "No voice for this language. Add one: Windows Settings → Time & language → Speech."),
    "err": ("Ошибка: ", "Error: "),
    "toolong": ("Текст длинный — в письмо вошло только начало, остальное скопируйте кнопкой «Копировать».",
                "The text is long — only the start went into the message; use “Copy” for the rest."),
    "ocr_langs": ("Нет языков распознавания в Windows", "Windows has no text recognition languages"),
}


def set_lang(code):
    _LANG[0] = "ru" if code in ("ru", "uk", "be", "kk") else "en"


def T(key):
    pair = _S.get(key)
    if not pair:
        return key
    return pair[0] if _LANG[0] == "ru" else pair[1]


def _sc():
    """Модуль screen_core (в окне ScreenTranslator он уже загружен)."""
    m = sys.modules.get("sv.screen_core")
    if m is None:
        from sv import screen_core as m
    return m


# ------------------------------------------------------------------ резкость
def sharpness(img, roi=None):
    """Резкость области: дисперсия лапласиана, картинка предварительно приводится к ширине 480 —
    число не зависит от разрешения камеры. img — PIL или массив; roi — доли кадра (x0, y0, x1, y1)."""
    if not isinstance(img, Image.Image):
        a = np.asarray(img)
        img = Image.fromarray(a if a.ndim == 2 else a[:, :, ::-1][:, :, :3])
    g = img.convert("L")
    if roi:
        w, h = g.size
        g = g.crop((int(roi[0] * w), int(roi[1] * h), max(int(roi[2] * w), int(roi[0] * w) + 8), max(int(roi[3] * h), int(roi[1] * h) + 8)))
    if g.width > 480:
        g = g.resize((480, max(8, int(g.height * 480 / g.width))), Image.Resampling.BILINEAR)
    a = np.asarray(g, dtype=np.float32)
    if a.shape[0] < 4 or a.shape[1] < 4:
        return 0.0
    lap = -4.0 * a[1:-1, 1:-1] + a[:-2, 1:-1] + a[2:, 1:-1] + a[1:-1, :-2] + a[1:-1, 2:]
    return float(lap.var())


ABS_SHARP = 40.0          # меньше этого — на кадре нет резких деталей
REL_SHARP = 0.70          # и не меньше этой доли лучшего значения за сеанс


class FocusJudge:
    """Решает, пора ли снимать: резкость высокая, держится ровно (камера не качается)."""

    def __init__(self):
        self.best = 0.0
        self.hist = []

    def feed(self, s):
        self.best = max(self.best * 0.995, s)
        self.hist = (self.hist + [s])[-5:]
        return self.state()

    def state(self):
        """0 — размыто, 1 — почти, 2 — можно снимать."""
        if not self.hist:
            return 0
        s = self.hist[-1]
        if s < ABS_SHARP:
            return 0
        near = s >= REL_SHARP * self.best
        mean = sum(self.hist) / len(self.hist)
        steady = len(self.hist) >= 4 and (max(self.hist) - min(self.hist)) <= 0.35 * mean
        if near and steady:
            return 2
        return 1 if s >= 0.5 * self.best else 0


# ------------------------------------------------------------------ камера
class Camera:
    RES = ((3840, 2160), (2592, 1944), (1920, 1080), (1280, 720), (640, 480))

    def __init__(self, index=0):
        import cv2
        self.cv2 = cv2
        cap = cv2.VideoCapture(index, cv2.CAP_DSHOW) if sys.platform == "win32" else cv2.VideoCapture(index)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(index)
        if not cap.isOpened():
            cap.release()
            raise RuntimeError("camera %d did not open" % index)
        with contextlib.suppress(Exception):
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        for w, h in self.RES:                                 # самое большое разрешение, которое камера принимает
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
            if int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) >= int(w * 0.95):
                break
        with contextlib.suppress(Exception):
            cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)
        self.cap, self.index = cap, index
        self.frame = None
        self.seq = 0
        self.lock = threading.Lock()
        self.alive = True
        threading.Thread(target=self._reader, daemon=True).start()

    def _reader(self):
        bad = 0
        while self.alive:
            ok, fr = self.cap.read()
            if not ok or fr is None:
                bad += 1
                if bad > 50:
                    break
                time.sleep(0.05)
                continue
            bad = 0
            with self.lock:
                self.frame, self.seq = fr, self.seq + 1

    def size(self):
        return int(self.cap.get(self.cv2.CAP_PROP_FRAME_WIDTH)), int(self.cap.get(self.cv2.CAP_PROP_FRAME_HEIGHT))

    def grab(self):
        """Последний кадр как PIL RGB или None."""
        with self.lock:
            fr, n = self.frame, self.seq
        if fr is None:
            return None, n
        return Image.fromarray(self.cv2.cvtColor(fr, self.cv2.COLOR_BGR2RGB)), n

    def wait_new(self, last, timeout=1.5):
        t = time.monotonic()
        while time.monotonic() - t < timeout:
            if self.seq != last:
                return
            time.sleep(0.01)

    def focus_sweep(self, roi):
        """Перебирает ручную фокусировку и оставляет положение с наибольшей резкостью.
        True — камера слушается и фокус выставлен; False — ручной фокус не поддерживается."""
        cv2, cap = self.cv2, self.cap

        def measure(v):
            if not cap.set(cv2.CAP_PROP_FOCUS, v):
                return None
            time.sleep(0.30)
            vals = []
            for _ in range(2):
                _img, n = self.grab()
                self.wait_new(n)
                img, n = self.grab()
                if img is not None:
                    vals.append(sharpness(img, roi))
            return max(vals) if vals else None

        try:
            cap.set(cv2.CAP_PROP_AUTOFOCUS, 0)
            scores = {}
            for v in range(0, 256, 20):
                s = measure(v)
                if s is None:
                    break
                scores[v] = s
            if len(scores) < 4 or max(scores.values()) < 1.15 * max(0.001, min(scores.values())):
                cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)
                return False
            best = max(scores, key=scores.get)
            for v in range(max(0, best - 18), min(255, best + 18) + 1, 4):
                s = measure(v)
                if s is not None:
                    scores[v] = s
            best = max(scores, key=scores.get)
            cap.set(cv2.CAP_PROP_FOCUS, best)
            time.sleep(0.3)
            return True
        except Exception:  # noqa: BLE001
            with contextlib.suppress(Exception):
                cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)
            return False

    def refocus(self):
        """Заставляет автофокус сработать заново."""
        with contextlib.suppress(Exception):
            self.cap.set(self.cv2.CAP_PROP_AUTOFOCUS, 0)
            time.sleep(0.15)
            self.cap.set(self.cv2.CAP_PROP_AUTOFOCUS, 1)

    def burst(self, roi, n=6):
        """Несколько кадров подряд — берём самый резкий в рамке."""
        best, best_s = None, -1.0
        last = -1
        for _ in range(n):
            self.wait_new(last, 0.6)
            img, last = self.grab()
            if img is None:
                continue
            s = sharpness(img, roi)
            if s > best_s:
                best, best_s = img, s
        return best

    def close(self):
        self.alive = False
        time.sleep(0.05)
        with contextlib.suppress(Exception):
            self.cap.release()


# ------------------------------------------------------------------ чтение текста с фото
def photo_variants(img):
    """Варианты одного снимка: как есть; выровненный свет + увеличение + резкость (мелкий шрифт);
    то же с более сильным контрастом. Распознаватель Windows лучше читает буквы высотой 20–40 px."""
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    out = [("orig", img)]
    g = ImageOps.grayscale(img)
    radius = max(15, min(w, h) // 18)
    bg = np.asarray(g.filter(ImageFilter.GaussianBlur(radius)), dtype=np.float32)
    flat = np.clip(np.asarray(g, dtype=np.float32) / np.maximum(bg, 1.0) * 232.0, 0, 255).astype(np.uint8)
    flat = Image.fromarray(flat)
    long_side = max(w, h)
    scale = 1.0 if long_side >= 3200 else min(3.0, 3200.0 / long_side)
    if scale > 1.05:
        flat = flat.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
    flat = ImageOps.autocontrast(flat, cutoff=1)
    soft = flat.filter(ImageFilter.UnsharpMask(radius=1.6, percent=95, threshold=2))
    out.append(("flat", soft.convert("RGB")))
    hard = ImageOps.autocontrast(soft, cutoff=3).point(lambda v: 0 if v < 105 else (255 if v > 175 else int((v - 105) * 255 / 70)))
    out.append(("hard", hard.convert("RGB")))
    return out


def _score(blocks):
    """Сколько в найденном «настоящих» слов: буквы и цифры слов из двух и более знаков."""
    n = 0
    for b in blocks:
        for word in re.findall(r"\w{2,}", b.text):
            n += len(word)
    return n


def read_photo(img, tags, analyze=None):
    """Читает весь текст со снимка. Возвращает (абзацы, название варианта, оценка).
    analyze(img, tags) -> [Block]; по умолчанию screen_core.analyze без отбрасывания чисел."""
    sc = _sc()
    run = analyze or (lambda im, t: sc.analyze(im, t, letters_only=False))
    best = ([], "", -1, None)
    for name, im in photo_variants(img):
        try:
            blocks = sc.reading_order(run(im, tags))
        except Exception:  # noqa: BLE001
            continue
        s = _score(blocks)
        if s > best[2]:
            best = (blocks, name, s, im)
    if best[2] < 12 and best[3] is not None:            # почти ничего: возможно, снимок повёрнут
        for ang in (90, 270, 180):
            try:
                blocks = sc.reading_order(run(best[3].rotate(ang, expand=True), tags))
            except Exception:  # noqa: BLE001
                continue
            s = _score(blocks)
            if s > best[2] * 1.5 and s >= 12:
                best = (blocks, "rot%d" % ang, s, best[3])
                break
    return [b.text for b in best[0]], best[1], max(0, best[2])


def split_paragraphs(text):
    parts = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if len(parts) == 1 and parts[0].count("\n") >= 1:
        parts = [p.strip() for p in parts[0].split("\n") if p.strip()]
    return parts


def translate_text(app, text, target):
    parts = split_paragraphs(text)
    if not parts:
        return ""
    done = app.smart(parts, target)
    return "\n\n".join((t if t else p) for p, t in zip(parts, done))


# ------------------------------------------------------------------ голос
LANGID = {"en": 9, "ru": 0x19, "es": 0x0a, "de": 7, "fr": 0x0c, "it": 0x10, "pt": 0x16, "pl": 0x15, "uk": 0x22,
          "zh": 4, "ja": 0x11, "ko": 0x12, "ar": 1, "tr": 0x1f, "nl": 0x13, "cs": 5, "sv": 0x1d, "da": 6, "fi": 0x0b,
          "nb": 0x14, "el": 8, "he": 0x0d, "hi": 0x39, "hu": 0x0e, "id": 0x21, "ro": 0x18, "sk": 0x1b, "sl": 0x24,
          "bg": 2, "hr": 0x1a, "sr": 0x1a, "th": 0x1e, "vi": 0x2a, "ca": 3, "lt": 0x27, "lv": 0x26, "et": 0x25,
          "ms": 0x3e, "fa": 0x29, "ur": 0x20}


class Speaker:
    def __init__(self, say_error):
        self.say_error = say_error
        self.stop_flag = False
        self.thread = None
        self.on_end = None

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def stop(self):
        self.stop_flag = True

    def speak(self, text, lang, on_end=None):
        self.stop()
        t = self.thread
        if t is not None:
            t.join(1.5)
        self.stop_flag = False
        self.on_end = on_end
        self.thread = threading.Thread(target=self._run, args=(text, lang), daemon=True)
        self.thread.start()

    def _run(self, text, lang):
        try:
            try:
                self._sapi(text, lang)
            except LookupError:
                self._edge(text, lang)
        except LookupError:
            self.say_error(T("novoice"))
        except Exception as exc:  # noqa: BLE001
            self.say_error(T("err") + str(exc)[:160])
        finally:
            if self.on_end:
                self.on_end()

    def _sapi(self, text, lang):
        import pythoncom
        import win32com.client
        pythoncom.CoInitialize()
        try:
            v = win32com.client.Dispatch("SAPI.SpVoice")
            want = LANGID.get(lang or "")
            voices = v.GetVoices()
            chosen = None
            for i in range(voices.Count):
                tok = voices.Item(i)
                with contextlib.suppress(Exception):
                    ids = [int(x, 16) & 0x3FF for x in tok.GetAttribute("Language").split(";") if x]
                    if want in ids:
                        chosen = tok
                        break
            if chosen is None:
                raise LookupError(lang)
            v.Voice = chosen
            v.Speak(text, 1)
            while not v.WaitUntilDone(100):
                if self.stop_flag:
                    v.Speak("", 3)
                    break
        finally:
            pythoncom.CoUninitialize()

    def _edge(self, text, lang):
        import asyncio
        import tempfile
        import edge_tts
        path = os.path.join(tempfile.gettempdir(), "babelo_cam_voice.mp3")

        async def make():
            voices = await edge_tts.list_voices()
            pick = [v for v in voices if v["Locale"].lower().startswith((lang or "en").lower() + "-")]
            if not pick:
                raise LookupError(lang)
            await edge_tts.Communicate(text[:3000], pick[0]["ShortName"]).save(path)

        asyncio.run(make())
        import pygame
        pygame.mixer.init()
        pygame.mixer.music.load(path)
        pygame.mixer.music.play()
        while pygame.mixer.music.get_busy() and not self.stop_flag:
            time.sleep(0.1)
        pygame.mixer.music.stop()
        pygame.mixer.quit()


# ------------------------------------------------------------------ значок фотоаппарата
def camera_icon(size):
    """Белый фотоаппарат с синим объективом, прозрачный фон."""
    S = 4
    W = size * S
    im = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = W / 100.0

    def box(x0, y0, x1, y1):
        return [x0 * u, y0 * u, x1 * u, y1 * u]
    d.rounded_rectangle(box(34, 20, 66, 36), radius=int(5 * u), fill=(235, 240, 250, 255), outline=(25, 40, 90, 255), width=int(2.2 * u))
    d.rounded_rectangle(box(6, 28, 94, 84), radius=int(12 * u), fill=(250, 252, 255, 255), outline=(25, 40, 90, 255), width=int(2.6 * u))
    d.rounded_rectangle(box(11, 33, 89, 50), radius=int(7 * u), fill=(225, 232, 246, 255))
    cx, cy = 50 * u, 58 * u
    for r, col in ((25, (25, 40, 90)), (21, (70, 80, 120)), (17, (30, 70, 180)), (11, (60, 130, 245)), (5.5, (170, 215, 255))):
        d.ellipse([cx - r * u, cy - r * u, cx + r * u, cy + r * u], fill=col + (255,))
    d.ellipse([cx - 9 * u, cy - 11 * u, cx - 3 * u, cy - 5 * u], fill=(255, 255, 255, 235))
    d.ellipse(box(78, 34, 85, 41), fill=(255, 160, 40, 255))
    return im.resize((size, size), Image.LANCZOS)


# ------------------------------------------------------------------ окно камеры
class CameraWindow:
    PW, PH = 720, 405

    def __init__(self, app, on_photo):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk, self.app, self.on_photo = tk, ttk, app, on_photo
        sc = self.sc = _sc()
        self.cam = None
        self.index = 0
        self.judge = FocusJudge()
        self.roi_c = [0.5, 0.5]            # центр рамки (доли кадра)
        self.roi_s = [0.55, 0.40]          # ширина и высота рамки
        self.force = False
        self.busy = False
        self.closed = False
        self.last_n = -1
        self._rect = (0, 0, self.PW, self.PH)
        self.hold_until = 0.0
        self.events = queue.Queue()
        w = self.win = tk.Toplevel(app.root)
        w.title(T("title"))
        w.resizable(False, False)
        with contextlib.suppress(Exception):
            w.iconbitmap(default=str(sc.resource_path("st_app.ico")))
        w.protocol("WM_DELETE_WINDOW", self.close)
        body = ttk.Frame(w, padding=10)
        body.pack(fill="both", expand=True)
        ttk.Label(body, text=T("hint"), wraplength=self.PW).pack(anchor="w", pady=(0, 6))
        self.cv = tk.Canvas(body, width=self.PW, height=self.PH, bg="#101820", highlightthickness=2, highlightbackground="#0a3cbe", cursor="crosshair")
        self.cv.pack()
        self.cv.bind("<Button-1>", self._click)
        self.cv.bind("<MouseWheel>", self._wheel)
        self.msg = tk.StringVar(value=T("opening"))
        ttk.Label(body, textvariable=self.msg, wraplength=self.PW, font=("Segoe UI", 11, "bold")).pack(anchor="w", pady=(6, 2))
        self.bar = tk.Canvas(body, width=self.PW, height=22, bg="#e6ebf5", highlightthickness=1, highlightbackground="#8896b8")
        self.bar.pack(anchor="w")
        self.info = tk.StringVar(value="")
        ttk.Label(body, textvariable=self.info).pack(anchor="w", pady=(2, 4))
        self.auto = tk.BooleanVar(value=False)
        ttk.Checkbutton(body, text=T("auto"), variable=self.auto).pack(anchor="w", pady=(0, 6))
        row = ttk.Frame(body)
        row.pack(fill="x")
        PB = sc.PillBtn
        PB(row, "◀ Назад" if _LANG[0] == "ru" else "◀ Back", self.close, "gold").pack(side="left", padx=(0, 6))
        self.shoot_btn = PB(row, "📷 " + T("shoot"), self.shoot, "orange")
        self.shoot_btn.pack(side="left", padx=(0, 6))
        PB(row, "🎯 " + T("focus"), self.catch_focus, "green").pack(side="left", padx=(0, 6))
        PB(row, "🖼 " + T("file"), self.from_file, "navy").pack(side="left", padx=(0, 6))
        self.cam_btn = PB(row, "⟳ " + T("cam") + " 1", self.next_camera, "purple")
        self.cam_btn.pack(side="left")
        self.photo = None
        self._place()
        self._open(0)
        self.win.after(100, self._tick)
        self.win.after(60, self._poll)

    def _place(self):
        w = self.win
        with contextlib.suppress(Exception):
            w.update_idletasks()
            rw, rh = w.winfo_reqwidth(), w.winfo_reqheight()
            x = max(0, (w.winfo_screenwidth() - rw) // 2)
            y = max(0, (w.winfo_screenheight() - rh) // 3)
            w.geometry("+%d+%d" % (x, y))
            w.lift()
            w.attributes("-topmost", True)
            w.after(300, lambda: w.attributes("-topmost", False))
            w.focus_force()

    # --- камера
    def _open(self, index):
        self.msg.set(T("opening"))
        old = self.cam
        self.cam = None

        def work():
            if old is not None:
                old.close()
            try:
                cam = Camera(index)
                self.events.put(("cam", cam, index))
            except ImportError:
                self.events.put(("err", T("nocv")))
            except Exception:  # noqa: BLE001
                self.events.put(("err", T("nocam")))
        threading.Thread(target=work, daemon=True).start()

    def next_camera(self):
        self.index = (self.index + 1) % 4
        self.cam_btn.configure(text="⟳ " + T("cam") + " %d" % (self.index + 1))
        self._open(self.index)

    def _poll(self):
        if self.closed:
            return
        try:
            while True:
                ev = self.events.get_nowait()
                if ev[0] == "cam":
                    if self.closed:
                        ev[1].close()
                    else:
                        self.cam = ev[1]
                        self.judge = FocusJudge()
                        self.msg.set(T("focus_bad"))
                elif ev[0] == "err":
                    self.msg.set(ev[1])
                elif ev[0] == "msg":
                    self.msg.set(ev[1])
                elif ev[0] == "focus_end":
                    self.busy = False
                    self.judge = FocusJudge()
                    self.note(T("focus_done") if ev[1] else T("focus_manual"), 6.0)
                elif ev[0] == "shot":
                    self.busy = False
                    if ev[1] is not None and not self.closed:
                        self.close()
                        self.on_photo(ev[1])
                        return
        except queue.Empty:
            pass
        self.win.after(60, self._poll)

    def note(self, text, seconds=3.0):
        """Сообщение, которое индикатор не затирает несколько секунд."""
        self.msg.set(text)
        self.hold_until = time.monotonic() + seconds

    # --- рамка-цель
    def roi(self):
        cx, cy = self.roi_c
        sw, sh = self.roi_s
        return (max(0.0, cx - sw / 2), max(0.0, cy - sh / 2), min(1.0, cx + sw / 2), min(1.0, cy + sh / 2))

    def _click(self, e):
        if self.cam is None:
            return
        x0, y0, pw, ph = self._rect
        self.roi_c = [min(0.9, max(0.1, (e.x - x0) / max(1, pw))), min(0.9, max(0.1, (e.y - y0) / max(1, ph)))]
        self.judge = FocusJudge()
        self.force = False
        self.cam.refocus()                    # автофокус заново — уже на новую цель

    def _wheel(self, e):
        k = 1.1 if e.delta > 0 else 1 / 1.1
        self.roi_s = [min(0.95, max(0.12, self.roi_s[0] * k)), min(0.95, max(0.12, self.roi_s[1] * k))]
        self.judge = FocusJudge()

    # --- кадры и индикатор
    def _tick(self):
        if self.closed:
            return
        try:
            self._frame()
        except Exception:  # noqa: BLE001
            pass
        self.win.after(90, self._tick)

    def _frame(self):
        self._rect = (0, 0, self.PW, self.PH)
        if self.cam is None:
            return
        img, n = self.cam.grab()
        if img is None or n == self.last_n:
            return
        self.last_n = n
        fw, fh = img.size
        k = min(self.PW / fw, self.PH / fh)
        pw, ph = int(fw * k), int(fh * k)
        x0, y0 = (self.PW - pw) // 2, (self.PH - ph) // 2
        self._rect = (x0, y0, pw, ph)
        s = sharpness(img, self.roi())
        st = self.judge.feed(s)
        view = img.resize((pw, ph), Image.Resampling.BILINEAR)
        from PIL import ImageTk
        self.photo = ImageTk.PhotoImage(view)
        cv = self.cv
        cv.delete("all")
        cv.create_image(x0, y0, image=self.photo, anchor="nw")
        r = self.roi()
        bx0, by0, bx1, by1 = x0 + r[0] * pw, y0 + r[1] * ph, x0 + r[2] * pw, y0 + r[3] * ph
        col = ("#ff4545", "#ffc233", "#38e060")[st]
        cv.create_rectangle(bx0, by0, bx1, by1, outline=col, width=2)
        L = 22
        for (cx, cy, dx, dy) in ((bx0, by0, 1, 1), (bx1, by0, -1, 1), (bx0, by1, 1, -1), (bx1, by1, -1, -1)):
            cv.create_line(cx, cy, cx + dx * L, cy, fill=col, width=5)
            cv.create_line(cx, cy, cx, cy + dy * L, fill=col, width=5)
        mx, my = (bx0 + bx1) / 2, (by0 + by1) / 2
        cv.create_line(mx - 10, my, mx + 10, my, fill=col)
        cv.create_line(mx, my - 10, mx, my + 10, fill=col)
        # индикатор резкости
        bar = self.bar
        bar.delete("all")
        top = max(self.judge.best, ABS_SHARP * 2)
        frac = min(1.0, s / top)
        bar.create_rectangle(0, 0, int(self.PW * frac), 22, fill=col, outline="")
        bar.create_line(int(self.PW * min(1.0, ABS_SHARP / top)), 0, int(self.PW * min(1.0, ABS_SHARP / top)), 22, fill="#223", width=2)
        self.info.set("%s: %d   %s: %dx%d" % (T("sharp"), s, T("res"), fw, fh))
        if not self.busy and time.monotonic() >= self.hold_until:
            self.msg.set((T("focus_bad"), T("focus_mid"), T("focus_ok"))[st])
        if st == 2:
            self.force = False
            if self.auto.get() and not self.busy:
                self.shoot()

    # --- действия
    def catch_focus(self):
        if self.cam is None or self.busy:
            return
        self.busy = True
        self.note(T("focusing"), 0.0)
        cam, roi = self.cam, self.roi()

        def work():
            ok = cam.focus_sweep(roi)
            self.events.put(("focus_end", ok))
        threading.Thread(target=work, daemon=True).start()

    def shoot(self):
        if self.cam is None or self.busy:
            return
        if self.judge.state() < 2 and not self.force:
            self.force = True
            self.note(T("force"), 4.0)
            self.cam.refocus()
            return
        self.busy = True
        cam, roi = self.cam, self.roi()
        self.msg.set(T("reading"))

        def work():
            img = cam.burst(roi)
            self.events.put(("shot", img))
        threading.Thread(target=work, daemon=True).start()

    def from_file(self):
        from tkinter import filedialog
        path = filedialog.askopenfilename(parent=self.win, filetypes=[("Images", "*.jpg *.jpeg *.png *.bmp *.webp *.tif *.tiff *.heic"), ("All", "*.*")])
        if not path:
            return
        try:
            img = Image.open(path)
            img.load()
        except Exception as exc:  # noqa: BLE001
            self.msg.set(T("err") + str(exc)[:140])
            return
        self.close()
        self.on_photo(ImageOps.exif_transpose(img).convert("RGB"))

    def close(self):
        if self.closed:
            return
        self.closed = True
        cam, self.cam = self.cam, None
        if cam is not None:
            threading.Thread(target=cam.close, daemon=True).start()
        with contextlib.suppress(Exception):
            self.win.destroy()


# ------------------------------------------------------------------ окно результата
class ResultWindow:
    def __init__(self, app, img, reopen):
        import tkinter as tk
        from tkinter import ttk
        self.tk, self.ttk, self.app, self.img, self.reopen = tk, ttk, app, img, reopen
        sc = self.sc = _sc()
        self.closed = False
        self.events = queue.Queue()
        self.speaker = Speaker(lambda m: self.events.put(("msg", m)))
        self.size = 13
        self.zoom, self.ox, self.oy = 1.0, 0.0, 0.0
        self.fit = 1.0
        self._drag = None
        self.src_lang = None
        w = self.win = tk.Toplevel(app.root)
        w.title(T("r_title"))
        w.geometry("920x700")
        w.minsize(640, 480)
        with contextlib.suppress(Exception):
            w.iconbitmap(default=str(sc.resource_path("st_app.ico")))
        w.protocol("WM_DELETE_WINDOW", self.close)
        PB = sc.PillBtn
        top = ttk.Frame(w, padding=(10, 8, 10, 2))
        top.pack(fill="x")
        PB(top, "◀ Назад" if _LANG[0] == "ru" else "◀ Back", self.close, "gold").pack(side="left", padx=(0, 6))
        PB(top, "📷 " + T("again"), self.again, "orange").pack(side="left", padx=(0, 6))
        self.read_btn = PB(top, "🔊 " + T("read"), self.read_menu, "green")
        self.read_btn.pack(side="left", padx=(0, 6))
        self._copy_btn = PB(top, "📋 " + T("copy"), self.copy_menu, "blue")
        self._copy_btn.pack(side="left", padx=(0, 6))
        self._send_btn = PB(top, "📤 " + T("send"), self.send_menu, "purple")
        self._send_btn.pack(side="left", padx=(0, 6))
        PB(top, "✖", self.close, "red", width=4).pack(side="right")
        row2 = ttk.Frame(w, padding=(10, 4, 10, 2))
        row2.pack(fill="x")
        ttk.Label(row2, text=T("to")).pack(side="left")
        self.langs = sc.ui_languages()
        self.codes = [c for c, _ in self.langs]
        self.lang_var = tk.StringVar()
        cb = self.combo = ttk.Combobox(row2, textvariable=self.lang_var, state="readonly", width=30, values=[n for _, n in self.langs])
        tgt = app.target if app.target in self.codes else "en"
        cb.current(self.codes.index(tgt))
        cb.pack(side="left", padx=6)
        cb.bind("<<ComboboxSelected>>", lambda e: self.retranslate())
        PB(row2, "🌐 " + T("translate"), self.retranslate, "blue").pack(side="left", padx=(4, 12))
        PB(row2, "A−", lambda: self.zoom_by(1 / 1.15), "navy", width=4).pack(side="left", padx=(0, 4))
        PB(row2, "A+", lambda: self.zoom_by(1.15), "navy", width=4).pack(side="left")
        self.status = tk.StringVar(value=T("reading"))
        ttk.Label(w, textvariable=self.status, padding=(10, 2)).pack(fill="x")
        nb = self.nb = ttk.Notebook(w)
        nb.pack(fill="both", expand=True, padx=10, pady=(2, 10))
        tab_t, tab_p = ttk.Frame(nb), ttk.Frame(nb)
        nb.add(tab_t, text="  " + T("tab_text") + "  ")
        nb.add(tab_p, text="  " + T("tab_photo") + "  ")
        pan = ttk.PanedWindow(tab_t, orient="vertical")
        pan.pack(fill="both", expand=True)
        self.t_src = self._text_box(pan, T("src"))
        self.t_dst = self._text_box(pan, T("dst"))
        self.cv = tk.Canvas(tab_p, bg="#101820", highlightthickness=0, cursor="fleur")
        self.cv.pack(fill="both", expand=True)
        self.cv.bind("<Configure>", lambda e: self._redraw())
        self.cv.bind("<MouseWheel>", self._img_wheel)
        self.cv.bind("<ButtonPress-1>", self._drag_start)
        self.cv.bind("<B1-Motion>", self._drag_move)
        self.cv.bind("<Double-Button-1>", lambda e: self._fit_view())
        w.bind("<Control-plus>", lambda e: self.zoom_by(1.15))
        w.bind("<Control-equal>", lambda e: self.zoom_by(1.15))
        w.bind("<Control-minus>", lambda e: self.zoom_by(1 / 1.15))
        w.bind("<Control-0>", lambda e: self.reset_zoom())
        w.bind("<Escape>", lambda e: self.close())
        self._place()
        self.win.after(120, self._fit_view)
        self.win.after(80, self._poll)
        threading.Thread(target=self._process, daemon=True).start()

    def _place(self):
        w = self.win
        with contextlib.suppress(Exception):
            w.update_idletasks()
            x = max(0, (w.winfo_screenwidth() - 920) // 2)
            y = max(0, (w.winfo_screenheight() - 700) // 3)
            w.geometry("920x700+%d+%d" % (x, y))
            w.lift()
            w.attributes("-topmost", True)
            w.after(300, lambda: w.attributes("-topmost", False))
            w.focus_force()

    def _text_box(self, pan, title):
        tk, ttk = self.tk, self.ttk
        fr = ttk.LabelFrame(pan, text=title, padding=4)
        pan.add(fr, weight=1)
        sb = ttk.Scrollbar(fr, orient="vertical")
        t = tk.Text(fr, wrap="word", font=("Segoe UI", self.size), undo=True, yscrollcommand=sb.set, padx=8, pady=6)
        sb.config(command=t.yview)
        sb.pack(side="right", fill="y")
        t.pack(side="left", fill="both", expand=True)
        t.bind("<Control-MouseWheel>", self._text_wheel)
        return t

    # --- масштаб
    def _text_wheel(self, e):
        self.zoom_by(1.1 if e.delta > 0 else 1 / 1.1, text_only=True)
        return "break"

    def zoom_by(self, k, text_only=False):
        if not text_only and self.nb.index(self.nb.select()) == 1:
            self._zoom_img(k, self.cv.winfo_width() / 2, self.cv.winfo_height() / 2)
            return
        self.size = max(7, min(90, self.size * k))
        for t in (self.t_src, self.t_dst):
            t.configure(font=("Segoe UI", int(round(self.size))))

    def reset_zoom(self):
        if self.nb.index(self.nb.select()) == 1:
            self._fit_view()
        else:
            self.size = 13
            for t in (self.t_src, self.t_dst):
                t.configure(font=("Segoe UI", 13))

    def _fit_view(self):
        cw, ch = max(50, self.cv.winfo_width()), max(50, self.cv.winfo_height())
        iw, ih = self.img.size
        self.fit = min(cw / iw, ch / ih)
        self.zoom = self.fit
        self.ox = -(cw / self.zoom - iw) / 2
        self.oy = -(ch / self.zoom - ih) / 2
        self._redraw()

    def _redraw(self):
        cw, ch = self.cv.winfo_width(), self.cv.winfo_height()
        if cw < 10 or ch < 10:
            return
        z = self.zoom
        box = (self.ox, self.oy, self.ox + cw / z, self.oy + ch / z)
        iw, ih = self.img.size
        x0, y0, x1, y1 = max(0, box[0]), max(0, box[1]), min(iw, box[2]), min(ih, box[3])
        self.cv.delete("all")
        if x1 <= x0 or y1 <= y0:
            return
        part = self.img.crop((int(x0), int(y0), int(x1) + 1, int(y1) + 1))
        sw, sh = max(1, int((x1 - x0) * z)), max(1, int((y1 - y0) * z))
        part = part.resize((sw, sh), Image.Resampling.BILINEAR if z < 2.5 else Image.Resampling.NEAREST)
        from PIL import ImageTk
        self._ph = ImageTk.PhotoImage(part)
        self.cv.create_image(int((x0 - self.ox) * z), int((y0 - self.oy) * z), image=self._ph, anchor="nw")

    def _zoom_img(self, k, cx, cy):
        z0 = self.zoom
        z1 = max(self.fit * 0.5, min(24.0, z0 * k))
        sx, sy = self.ox + cx / z0, self.oy + cy / z0
        self.zoom = z1
        self.ox, self.oy = sx - cx / z1, sy - cy / z1
        self._redraw()

    def _img_wheel(self, e):
        self._zoom_img(1.15 if e.delta > 0 else 1 / 1.15, e.x, e.y)

    def _drag_start(self, e):
        self._drag = (e.x, e.y, self.ox, self.oy)

    def _drag_move(self, e):
        if self._drag:
            x, y, ox, oy = self._drag
            self.ox, self.oy = ox - (e.x - x) / self.zoom, oy - (e.y - y) / self.zoom
            self._redraw()

    # --- распознавание и перевод
    def target_code(self):
        i = self.combo.current()
        return self.codes[i] if 0 <= i < len(self.codes) else "en"

    def _tags(self):
        app, sc = self.app, self.sc
        if app.ocr_tags:
            return list(app.ocr_tags)
        names = dict(sc.ocr_available_languages())
        tags = sc.choose_ocr_languages(list(names))
        if not tags:
            raise RuntimeError(T("ocr_langs"))
        return tags

    def _process(self):
        try:
            tags = self._tags()
            paras, variant, score = read_photo(self.img, tags)
            text = "\n\n".join(paras)
            self.events.put(("src", text))
            if not text.strip():
                self.events.put(("msg", T("empty")))
                return
            self.events.put(("msg", T("translating")))
            self.events.put(("dst", translate_text(self.app, text, self.target_code())))
            self.events.put(("msg", T("done")))
        except Exception as exc:  # noqa: BLE001
            self.events.put(("msg", T("err") + str(exc)[:200]))

    def retranslate(self):
        text = self.t_src.get("1.0", "end").strip()
        if not text:
            return
        self.status.set(T("translating"))
        target = self.target_code()

        def work():
            try:
                self.events.put(("dst", translate_text(self.app, text, target)))
                self.events.put(("msg", T("done")))
            except Exception as exc:  # noqa: BLE001
                self.events.put(("msg", T("err") + str(exc)[:200]))
        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        if self.closed:
            return
        try:
            while True:
                kind, val = self.events.get_nowait()
                if kind == "src":
                    self.t_src.delete("1.0", "end")
                    self.t_src.insert("1.0", val)
                    self.src_lang = self.sc.detect_lang(val) if val.strip() else None
                elif kind == "dst":
                    self.t_dst.delete("1.0", "end")
                    self.t_dst.insert("1.0", val)
                elif kind == "msg":
                    self.status.set(val)
                elif kind == "speech_end":
                    self.read_btn.configure(text="🔊 " + T("read"))
        except queue.Empty:
            pass
        self.win.after(80, self._poll)

    # --- меню действий
    def _menu(self, widget, items):
        m = self.tk.Menu(self.win, tearoff=0, font=("Segoe UI", 11))
        for label, cmd in items:
            m.add_command(label=label, command=cmd)
        x = widget.winfo_rootx()
        y = widget.winfo_rooty() + widget.winfo_height()
        with contextlib.suppress(Exception):
            m.tk_popup(x, y)
        m.grab_release()

    def _get(self, which):
        src = self.t_src.get("1.0", "end").strip()
        dst = self.t_dst.get("1.0", "end").strip()
        return src if which == "src" else dst if which == "dst" else (src + "\n\n— — —\n\n" + dst if src and dst else src or dst)

    def copy_menu(self):
        self._menu(self._copy_btn, [(T("c_src"), lambda: self._copy("src")), (T("c_dst"), lambda: self._copy("dst")),
                                    (T("c_both"), lambda: self._copy("both")), (T("c_img"), lambda: self._copy("img"))])

    def _copy(self, which):
        if which == "img":
            ok = self.sc.image_to_clipboard(self.img)
        else:
            self.win.clipboard_clear()
            self.win.clipboard_append(self._get(which))
            ok = True
        self.status.set(T("copied") if ok else T("err") + "clipboard")

    def read_menu(self):
        if self.speaker.busy():
            self.speaker.stop()
            self.read_btn.configure(text="🔊 " + T("read"))
            return
        self._menu(self.read_btn, [(T("r_src"), lambda: self._read("src")), (T("r_dst"), lambda: self._read("dst"))])

    def _read(self, which):
        text = self._get(which)
        if not text:
            return
        lang = self.src_lang if which == "src" else self.target_code()
        if which == "src" and not lang:
            lang = self.sc.detect_lang(text) or "en"
        self.read_btn.configure(text="⏹ " + T("stop"))
        self.speaker.speak(text, lang, on_end=lambda: self.events.put(("speech_end", "")))

    def send_menu(self):
        self._menu(self._send_btn, [
            (T("mail"), self.send_mail), (T("tg"), lambda: self.send_web("tg")), (T("wa"), lambda: self.send_web("wa")),
            (T("save_txt"), self.save_txt), (T("save_img"), self.save_img)])

    def send_mail(self):
        text = self._get("both")
        body = text
        if len(urllib.parse.quote(body)) > 1800:
            body = text[:700] + "…"
            self.status.set(T("toolong"))
        url = "mailto:?subject=" + urllib.parse.quote(T("r_title")) + "&body=" + urllib.parse.quote(body)
        with contextlib.suppress(Exception):
            os.startfile(url)  # noqa: S606

    def send_web(self, kind):
        import webbrowser
        text = urllib.parse.quote(self._get("both")[:3500])
        webbrowser.open(("https://t.me/share/url?url=%20&text=" if kind == "tg" else "https://wa.me/?text=") + text)

    def save_txt(self):
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(parent=self.win, defaultextension=".txt", initialfile="camera-text.txt", filetypes=[("Text", "*.txt")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(self._get("both"))
            self.status.set(T("saved") + p)

    def save_img(self):
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(parent=self.win, defaultextension=".jpg", initialfile="camera-photo.jpg", filetypes=[("JPEG", "*.jpg"), ("PNG", "*.png")])
        if p:
            self.img.save(p, quality=95)
            self.status.set(T("saved") + p)

    def again(self):
        self.close()
        self.reopen()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.speaker.stop()
        with contextlib.suppress(Exception):
            self.win.destroy()


# ------------------------------------------------------------------ вход
def open_camera(app):
    """Кнопка с фотоаппаратом в окне ScreenTranslator."""
    set_lang(app.ui_lang)

    def got(img):
        win = ResultWindow(app, img, lambda: open_camera(app))
        app._camera_result = win
    CameraWindow(app, got)
