# -*- coding: utf-8 -*-
"""Непрерывный перевод (лекция): запись звука, mp3, текстовый файл, автоусиление микрофона и сопоставление слов оригинала и перевода.
Модуль без окон (tkinter не нужен) — поэтому проверяется автотестами отдельно."""
import os
import re
import time
import wave

import numpy as np

WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)


def lectures_dir():
    """Папка для записей лекций: Документы\\Super Translation Panacea\\Lectures (создаётся сама)."""
    base = os.path.join(os.path.expanduser("~"), "Documents")
    if not os.path.isdir(base):
        base = os.path.expanduser("~")
    d = os.path.join(base, "Super Translation Panacea", "Lectures")
    os.makedirs(d, exist_ok=True)
    return d


def new_stem():
    return "lecture_" + time.strftime("%Y%m%d_%H%M%S")


class Agc:
    """Автоусиление: тихий звук (телевизор в другой части комнаты, далёкий голос) поднимается до уровня, нормального для распознавания.
    Уровень голоса отслеживается медленно, поэтому громкие и тихие места выравниваются без «качания» шума."""
    TARGET = 0.09
    MAX_GAIN = 60.0

    def __init__(self, manual=0.0):
        self.track = 0.0            # медленно спадающий максимум уровня
        self.manual = manual        # >0: усиление задано вручную

    def apply(self, x):
        if not len(x):
            return x, 1.0
        rms = float(np.sqrt(np.mean(x * x)))
        self.track = max(rms, self.track * 0.9985)
        if self.manual > 0:
            g = self.manual
        else:
            g = min(self.MAX_GAIN, max(1.0, self.TARGET / max(self.track, 1e-5)))
        y = np.clip(x * g, -0.98, 0.98)
        return y.astype(np.float32), g


class Recorder:
    """Пишет звук лекции в wav по мере поступления (не копится в памяти), потом превращает в mp3."""
    def __init__(self, stem=None, folder=None):
        self.dir = folder or lectures_dir()
        self.stem = stem or new_stem()
        self.wav = os.path.join(self.dir, self.stem + ".wav")
        self.mp3 = os.path.join(self.dir, self.stem + ".mp3")
        self.txt = os.path.join(self.dir, self.stem + ".txt")
        self.w = None
        self.rate = 0
        self.frames = 0

    def write(self, x, rate):
        if self.w is None:
            self.rate = int(rate)
            self.w = wave.open(self.wav, "wb")
            self.w.setnchannels(1); self.w.setsampwidth(2); self.w.setframerate(self.rate)
        self.w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
        self.frames += len(x)

    def seconds(self):
        return self.frames / float(self.rate) if self.rate else 0.0

    def close(self):
        if self.w is not None:
            try:
                self.w.close()
            except Exception:
                pass
            self.w = None

    def to_mp3(self):
        """wav → mp3 (кодер lameenc, входит в программу). Возвращает путь к mp3 или None, если кодера нет."""
        self.close()
        if not os.path.exists(self.wav):
            return None
        try:
            import lameenc
        except Exception:
            return None
        with wave.open(self.wav, "rb") as r:
            rate = r.getframerate()
            enc = lameenc.Encoder()
            enc.set_bit_rate(64); enc.set_in_sample_rate(rate); enc.set_channels(1); enc.set_quality(4)
            with open(self.mp3, "wb") as out:
                while True:
                    raw = r.readframes(rate * 30)
                    if not raw:
                        break
                    out.write(enc.encode(raw))
                out.write(enc.flush())
        try:
            os.remove(self.wav)
        except Exception:
            pass
        return self.mp3

    def audio_path(self):
        return self.mp3 if os.path.exists(self.mp3) else (self.wav if os.path.exists(self.wav) else None)


def export_txt(pairs, path, title="", src="", dst=""):
    """Текстовый файл: для каждого предложения — оригинал и под ним перевод."""
    lines = []
    if title:
        lines += [title, "=" * len(title)]
    if src or dst:
        lines.append("%s → %s" % (src, dst))
    lines.append("")
    for i, (o, r) in enumerate(pairs, 1):
        lines += ["%d. %s" % (i, o), "   %s" % r, ""]
    with open(path, "w", encoding="utf-8-sig") as f:
        f.write("\n".join(lines))
    return path


def words(text):
    """[(слово, начало, конец)] — слова текста с позициями."""
    return [(m.group(0), m.start(), m.end()) for m in WORD.finditer(text or "")]


def norm(w):
    return (w or "").lower().replace("ё", "е").strip(".,;:!?…\"'«»()[]—-– ")


def _same(a, b):
    a, b = norm(a), norm(b)
    if not a or not b:
        return False
    if a == b:
        return True
    n = min(len(a), len(b))
    return n >= 4 and a[:4] == b[:4] and (a.startswith(b[:max(4, n - 2)]) or b.startswith(a[:max(4, n - 2)]))


def counterpart(this_words, i, other_words, align=None, rev=None, from_orig=True):
    """Какое слово другого окна соответствует слову №i этого окна.
    align — список (слово перевода, слово оригинала) от модели перевода (по её «вниманию»);
    rev — перевод самого слова на язык другого окна (запасной способ);
    иначе — то же место в предложении по порядку. Возвращает номер слова в other_words или -1."""
    if not other_words or not this_words:
        return -1
    w = this_words[i][0]
    n, m = len(this_words), len(other_words)
    occ = sum(1 for k in range(i) if _same(this_words[k][0], w))            # какое по счёту такое же слово в предложении
    base = int(round(i * (m - 1) / max(n - 1, 1)))
    if align:
        hits = []
        for tw, ow in align:
            mine, theirs = (ow, tw) if from_orig else (tw, ow)
            if mine and _same(mine, w):
                hits.append(theirs)
        if hits:
            theirs = hits[min(occ, len(hits) - 1)]
            cand = [k for k, x in enumerate(other_words) if _same(x[0], theirs)]
            if cand:
                return min(cand, key=lambda k: abs(k - base))
    if rev:
        toks = [t[0] for t in words(rev)]
        cand = [k for k, x in enumerate(other_words) if any(_same(x[0], t) for t in toks)]
        if cand:
            return min(cand, key=lambda k: abs(k - base))
    return max(0, min(m - 1, base))


def has_hit(this_words, i, align, from_orig=True):
    """Есть ли слово №i в сопоставлении модели перевода (иначе придётся переводить слово отдельно)."""
    if not align:
        return False
    w = this_words[i][0]
    for tw, ow in align:
        mine = ow if from_orig else tw
        if mine and _same(mine, w):
            return True
    return False
