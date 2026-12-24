"""Объёмные значки (набор пользователя) вместо символов-эмодзи на кнопках всех программ.
install() один раз подменяет создание/настройку кнопок: если текст начинается с известного символа (⚙ ⟳ ▶ ⏸ ✖ …),
символ заменяется картинкой слева от текста. Если картинок нет или Pillow недоступен — кнопки остаются как были."""
import os
import sys
from pathlib import Path

GLYPHS = {
    "⚙": "gear", "⟳": "refresh", "↺": "refresh", "🔄": "refresh", "📖": "doc", "📄": "doc", "📜": "doc", "📋": "doc", "✏": "pencil", "✎": "pencil",
    "🕘": "history", "⚡": "star", "🩺": "info", "ℹ": "info", "✖": "close", "✕": "close", "✔": "check", "✅": "check",
    "▶": "play", "⏯": "play", "⏸": "pause", "■": "stop", "⏹": "stop", "●": "record", "➕": "docadd",
    "🗑": "broom", "🧹": "broom", "📂": "folder", "📁": "folder", "⛶": "expand", "🎯": "expand", "📸": "expand",
    "🔊": "volume", "🎚": "sliders", "⬇": "docadd", "🗣": "volume", "🎙": "mic", "🎤": "mic", "🎓": "cap", "🎧": "speaker", "🌐": "globe", "❓": "help",
}
_cache = {}
_gens = [0]


def _path(name):
    rel = "ic/%s.png" % name
    for base in (getattr(sys, "_MEIPASS", None), os.path.dirname(os.path.abspath(sys.executable)),
                 str(Path(__file__).resolve().parent / "assets")):
        if base and os.path.exists(os.path.join(base, rel)):
            return os.path.join(base, rel)
    return None


def photo(name, h=22, w=None):
    """Картинка заданной высоты (PhotoImage); None, если не получилось."""
    import tkinter as tk
    root = getattr(tk, "_default_root", None)
    gen = 0
    if root is not None:
        gen = getattr(root, "_ic_gen", None)
        if gen is None:
            _gens[0] += 1
            gen = root._ic_gen = _gens[0]
    key = (name, h, w, gen)                           # картинки принадлежат своему окну Tk: у нового окна — новые
    if key in _cache:
        return _cache[key]
    ph = None
    try:
        from PIL import Image, ImageTk
        p = _path(name)
        if p:
            im = Image.open(p).convert("RGBA")
            if w is None:
                w = max(1, round(im.width * h / im.height))
            ph = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS), master=root)
    except Exception:
        ph = None
    _cache[key] = ph
    return ph


def split(text):
    """('⚙ Настройки') -> ('gear', 'Настройки'); без значка -> (None, text)."""
    if not isinstance(text, str) or len(text) < 1:
        return None, text
    t = text.lstrip()
    for n in (2, 1):                                        # эмодзи бывают из двух знаков (символ + вариант оформления)
        g = t[:n].replace("\ufe0f", "")
        if g in GLYPHS:
            return GLYPHS[g], t[n:].lstrip()
    return None, text


def is_back(text):
    return isinstance(text, str) and text.strip().replace("◀", "").strip().lower() == "назад" and "◀" in text


def _apply(widget, kw, h=26):
    """Подготавливает параметры кнопки: text -> (картинка + остаток текста)."""
    text = kw.get("text")
    if not isinstance(text, str) or kw.get("image") not in (None, ""):
        return kw
    kw = dict(kw)
    if is_back(text):                                       # «◀ Назад» — зелёная кнопка «Назад» из набора
        img = photo("back", 34)
        if img is not None:
            widget._ic = img
            kw.update(text="", image=img, compound="center")
            return kw
    name, rest = split(text)
    if name:
        img = photo(name, h)
        if img is not None:
            widget._ic = img
            kw.update(text=rest, image=img, compound="left" if rest else "center")
    elif getattr(widget, "_ic", None) is not None:        # раньше был значок, теперь обычный текст
        widget._ic = None
        kw.update(image="", compound="none")
    return kw


_done = [False]


def install():
    if _done[0]:
        return
    _done[0] = True
    import tkinter as tk
    from tkinter import ttk
    def conf_for(oc):
        def conf(self, cnf=None, **kw):
            try:
                if "text" in kw:
                    kw = _apply(self, kw, 32 if isinstance(self, ttk.Button) else 26)
            except Exception:
                pass
            return oc(self, cnf, **kw)
        return conf

    oi_t = ttk.Button.__init__

    def init_t(self, master=None, **kw):                  # ttk.Button(master, **kw)
        try:
            kw = _apply(self, kw, 32)
        except Exception:
            pass
        oi_t(self, master, **kw)

    oi_k = tk.Button.__init__

    def init_k(self, master=None, cnf={}, **kw):          # tk.Button(master, cnf, **kw)
        try:
            kw = _apply(self, kw)
        except Exception:
            pass
        oi_k(self, master, cnf, **kw)
    ttk.Button.__init__ = init_t
    tk.Button.__init__ = init_k
    for cls in (ttk.Button, tk.Button):
        c = conf_for(cls.configure)
        cls.configure = c
        cls.config = c

    nb_add = ttk.Notebook.add                              # закладки: значок слева от названия, как в Super Planner Calendar

    def add(self, child, **kw):
        try:
            t = kw.get("text")
            if isinstance(t, str) and kw.get("image") in (None, ""):
                name, rest = split(t)
                img = photo(name, 32) if name else None
                if img is not None:
                    if not hasattr(self, "_tab_ics"):
                        self._tab_ics = []
                    self._tab_ics.append(img)
                    kw.update(text=" " + rest + " ", image=img, compound="left")
        except Exception:
            pass
        return nb_add(self, child, **kw)
    ttk.Notebook.add = add
