"""Проверка распознавания на синтетических «скриншотах» (CI): текст рисуется разными шрифтами, цветами и размерами,
затем проходит ту же подготовку и распознавание, что и в программе. Результат - доля совпадения с эталоном."""
import difflib
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from sv import tessocr
from sv.capture import preprocess
from sv.config import DEFAULTS

CASES = [
    # (язык, текст, размер шрифта, цвет текста, фон, описание)
    ("es", "Operador de plataformas elevadoras móvil, teórico-práctico", 30, (255, 255, 255), "dark", "игра, белый на тёмном"),
    ("es", "Experiencia reciente en España en montaje de estructuras metálicas", 16, (20, 20, 20), "light", "PDF, мелкий чёрный на белом"),
    ("es", "Vitaly Health Sen Laboral de la Construcción, Valencia", 24, (255, 255, 255), "video", "видео, белый на кадре"),
    ("ru", "Здравствуй, незнакомец. Это проверка голоса.", 30, (255, 255, 255), "dark", "игра, русский"),
    ("ru", "Оператор мобильных подъёмных платформ, практика и теория", 18, (30, 30, 30), "light", "страница, русский"),
    ("en", "Hello stranger, this is a voice test for subtitles.", 26, (255, 230, 80), "video", "видео, жёлтый"),
    ("uk", "Добрий день, це перевірка озвучення субтитрів.", 28, (255, 255, 255), "dark", "украинский"),
]


def _bg(kind, size, rnd):
    w, h = size
    if kind == "dark":
        return Image.new("RGB", size, (24, 26, 34))
    if kind == "light":
        return Image.new("RGB", size, (250, 250, 248))
    img = Image.new("RGB", size)                       # «кадр видео»: градиент с шумом
    px = img.load()
    for y in range(h):
        for x in range(w):
            v = 60 + int(70 * x / w) + rnd.randint(-14, 14)
            px[x, y] = (v, max(0, v - 10), min(255, v + 15))
    return img.filter(ImageFilter.GaussianBlur(1.2))


def _norm(s):
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in s).split())


def run(log_line, min_mean=0.55):
    """Возвращает (ok, средняя оценка). log_line(text) пишет строку отчёта."""
    rnd = random.Random(7)
    cfg = dict(DEFAULTS)
    scores = []
    for lang, text, size, color, bg, what in CASES:
        if not tessocr.available(lang):
            log_line(f"OCRTEST skip {lang} ({what}): нет языкового файла")
            continue
        font = ImageFont.truetype("arial.ttf", size)
        w = int(font.getlength(text)) + 60
        h = size + 40
        img = _bg(bg, (w, h), rnd)
        d = ImageDraw.Draw(img)
        if bg == "video":
            d.text((30, 18), text, font=font, fill=(0, 0, 0), stroke_width=2, stroke_fill=(0, 0, 0))
        d.text((30, 18), text, font=font, fill=color)
        proc, _ink = preprocess(img, cfg)
        got, _bb = tessocr.TessEngine(lang).recognize(proc)
        sc = difflib.SequenceMatcher(None, _norm(text), _norm(got)).ratio()
        scores.append(sc)
        log_line(f"OCRTEST {lang} {sc:.2f} [{what}] -> {got.strip()[:70]!r}")
    mean = sum(scores) / len(scores) if scores else 0.0
    log_line(f"OCRTEST mean {mean:.2f} ({len(scores)} cases)")
    return (mean >= min_mean and bool(scores)), mean
