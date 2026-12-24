"""Talking Translator для Windows: говорите — программа распознаёт, переводит и озвучивает.
Окно из двух половин (верхняя перевёрнута для собеседника), 🎓 режим «Лекция» (непрерывный перевод), история и избранное.
Распознавание, перевод и голоса — общие с остальными направлениями (api передаёт главное окно программы)."""
import os
import re
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np
import tkinter.font as tkfont

try:
    from PIL import Image, ImageDraw
except Exception:
    Image = ImageDraw = None
try:
    from sv import talk_gfx as gfx                              # объёмные кнопки и значки (Pillow)
    from PIL import ImageTk
except Exception:
    gfx = None

STYLES = [  # название, основной, светлый, тёмный оттенок
    ("Зелёный неон (как на баннере)", "#00c853", "#76ff03", "#00793a"),
    ("Синий неон", "#2979ff", "#40c4ff", "#1746b0"),
    ("Фиолетовый", "#7c4dff", "#b388ff", "#4527a0"),
    ("Оранжевый", "#ff6d00", "#ffab40", "#bf4300"),
    ("Бирюзовый (классика)", "#009688", "#4db6ac", "#00796b"),
]
NOISE = re.compile(r"\[[^\]]*\]|\([^)]*\)|[♪♫*]+")
SENT_END = re.compile(r'[.!?…。！？]["\')»”]*\s*$')


def _mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(pa, pb))


def clean(text):
    return re.sub(r"\s+", " ", NOISE.sub(" ", text or "")).strip()


def _asset(name):
    from pathlib import Path
    for base in (getattr(sys, "_MEIPASS", None), os.path.dirname(os.path.abspath(sys.executable)),
                 str(Path(__file__).resolve().parent / "assets")):
        if base and os.path.exists(os.path.join(base, name)):
            return os.path.join(base, name)
    return None


def _hex3(c):
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def gradient(w, h, c1, c2, diagonal=False):
    """Плавный градиент (как фон половин на Android): по диагонали (баннер) или сверху вниз."""
    a, b = np.array(_hex3(c1), dtype=np.float32), np.array(_hex3(c2), dtype=np.float32)
    if diagonal:
        t = (np.linspace(0, 1, w)[None, :] + np.linspace(0, 1, h)[:, None]) / 2
    else:
        t = np.repeat(np.linspace(0, 1, h)[:, None], w, axis=1)
    arr = (a[None, None, :] + (b - a)[None, None, :] * t[:, :, None]).astype(np.uint8)
    return Image.fromarray(arr, "RGB")


class CText:
    """Подпись на холсте с интерфейсом Label.config(text=..., wraplength=...) — остальной код работает без изменений."""

    def __init__(self, canvas, item):
        self.c, self.item = canvas, item

    def config(self, **kw):
        o = {}
        if "text" in kw:
            o["text"] = kw["text"]
        if "wraplength" in kw:
            o["width"] = kw["wraplength"]
        self.c.itemconfigure(self.item, **o)

    def winfo_exists(self):
        return bool(self.c.winfo_exists())


class Mic:
    """Запись с микрофона по умолчанию; возвращает порции float32 mono (частота устройства)."""
    def __init__(self):
        import pyaudiowpatch as pa
        self.pa = pa
        self.p = pa.PyAudio()
        info = self.p.get_default_input_device_info()
        self.rate = int(info["defaultSampleRate"])
        self.ch = max(1, min(2, int(info["maxInputChannels"])))
        self.stream = self.p.open(format=pa.paInt16, channels=self.ch, rate=self.rate, input=True,
                                  input_device_index=info["index"], frames_per_buffer=1024)

    def read(self):
        raw = self.stream.read(1024, exception_on_overflow=False)
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        return x.reshape(-1, self.ch).mean(axis=1) if self.ch > 1 else x

    def close(self):
        try:
            self.stream.stop_stream(); self.stream.close()
        except Exception:
            pass
        try:
            self.p.terminate()
        except Exception:
            pass


class TalkWindow:
    current = None

    def __init__(self, root, api):
        self.root, self.api = root, api
        self.cfg = api.cfg.setdefault("talk", {})
        if not self.cfg.get("look_v2"):                                   # новое умолчание: зелёный стиль, светлый режим
            self.cfg["style"], self.cfg["dark"], self.cfg["look_v2"] = 0, False, True
            api.save()
        self.codes = list(api.langs.keys())
        self.src = self.cfg.get("src", "ru") if self.cfg.get("src") in api.langs else "ru"
        self.dst = self.cfg.get("dst", "en") if self.cfg.get("dst") in api.langs else "en"
        self.busy = False
        self.active = 0
        self.stop_evt = threading.Event()
        self.last = {"orig": "", "tr": "", "side": 0}
        self.lec = None
        self.win = tk.Toplevel(root)
        self.win.title("Talking Translator")
        self.win.geometry("1000x560+80+60")
        self.win.minsize(720, 460)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda e: self.close())
        self.build()

    # ------------------------------------------------------------ оформление
    @property
    def style(self):
        return STYLES[min(self.cfg.get("style", 0), len(STYLES) - 1)]

    @property
    def dark(self):
        return self.cfg.get("dark", False)

    def pal(self):
        _n, main, light, deep = self.style
        if self.dark:
            return dict(bg=_mix("#050a07", deep, 0.14), card=_mix("#0b140f", main, 0.12), text="#f1f7f3", sub="#9fb0a6",
                        main=main, light=light, deep=deep, panel=_mix(deep, "#000000", 0.35), neutral="#27342d", ink=light)
        return dict(bg="#ffffff", card=_mix("#ffffff", main, 0.08), text="#101614", sub="#5a6761",
                    main=main, light=light, deep=deep, panel=deep, neutral="#455a64", ink=_mix(deep, "#000000", 0.25))

    def keep(self, im):
        ph = ImageTk.PhotoImage(im, master=self.win)
        self._imgs.append(ph)
        return ph

    def btn(self, parent, text, color, cmd, **kw):
        """Глянцевая кнопка-«таблетка» (объёмная, как на Android); без Pillow — обычная плоская."""
        P = self.P
        col = {"main": P["main"], "deep": P["deep"], "neutral": P["neutral"], "red": "#c62828", "orange": "#ef6c00"}.get(color, color)
        font = kw.pop("font", ("Segoe UI", 10, "bold"))
        padx, pady = kw.pop("padx", 12), kw.pop("pady", 5)
        if gfx is None or not str(col).startswith("#"):
            return tk.Button(parent, text=text, command=cmd, bg=col, fg="#ffffff", activebackground=P["light"], activeforeground="#000000",
                             bd=0, padx=padx, pady=pady, font=font, cursor="hand2", relief="flat", **kw)
        f = tkfont.Font(family=font[0], size=font[1], weight="bold")
        w = max(f.measure(text) + 2 * padx + 24, kw.pop("minw", 0)); h = f.metrics("linespace") + 2 * pady + 10
        n, hv = self.keep(gfx.pill(w, h, col)), self.keep(gfx.pill(w, h, col, True))
        b = tk.Button(parent, text=text, image=n, compound="center", command=cmd, fg="#ffffff", activeforeground="#ffffff",
                      bg=parent.cget("bg"), activebackground=parent.cget("bg"), bd=0, highlightthickness=0, relief="flat",
                      font=font, cursor="hand2", **kw)
        b.bind("<Enter>", lambda e: b.config(image=hv)); b.bind("<Leave>", lambda e: b.config(image=n))
        return b

    def iph(self, name, h):
        """Значок из набора пользователя (sv/assets/ic) нужной высоты; None, если нет."""
        try:
            from sv import icons
            p = icons._path(name)
            if not p or Image is None:
                return None
            im = Image.open(p).convert("RGBA")
            return self.keep(im.resize((max(1, round(im.width * h / im.height)), h), Image.LANCZOS))
        except Exception:
            return None

    def icon_btn(self, parent, name, cmd, h=44, fallback=None):
        """Кнопка-значок из набора: при наведении чуть крупнее."""
        n, hv = self.iph(name, h), self.iph(name, h + 6)
        if n is None:
            return fallback() if fallback else tk.Button(parent, text="•", command=cmd)
        b = tk.Button(parent, image=n, command=cmd, bg=parent.cget("bg"), activebackground=parent.cget("bg"), bd=0, highlightthickness=0,
                      relief="flat", cursor="hand2")
        b.bind("<Enter>", lambda e: b.config(image=hv)); b.bind("<Leave>", lambda e: b.config(image=n))
        return b

    def text_icon_btn(self, parent, text, name, color, cmd):
        """Глянцевая кнопка с подписью и значком слева (значок вклеен в картинку кнопки)."""
        if gfx is None or Image is None:
            return self.btn(parent, text, color, cmd, pady=3)
        P = self.P
        col = {"main": P["main"], "deep": P["deep"], "neutral": P["neutral"]}.get(color, color)
        font = ("Segoe UI", 10, "bold")
        f = tkfont.Font(family=font[0], size=font[1], weight="bold")
        h = f.metrics("linespace") + 2 * 3 + 16
        w = f.measure(text) + 2 * 12 + 24 + h
        imgs = []
        for hover in (False, True):
            base = gfx.pill(w, h, col, hover)
            try:
                from sv import icons
                ic = Image.open(icons._path(name)).convert("RGBA")
                k = (h - 10) / ic.height
                ic = ic.resize((max(1, int(ic.width * k)), h - 10), Image.LANCZOS)
                base = base.convert("RGBA"); base.alpha_composite(ic, (14, 5))
            except Exception:
                pass
            imgs.append(self.keep(base))
        b = tk.Button(parent, text=text, image=imgs[0], compound="center", command=cmd, fg="#ffffff", activeforeground="#ffffff",
                      bg=parent.cget("bg"), activebackground=parent.cget("bg"), bd=0, highlightthickness=0, relief="flat",
                      font=font, cursor="hand2", padx=h // 2)
        b.bind("<Enter>", lambda e: b.config(image=imgs[1])); b.bind("<Leave>", lambda e: b.config(image=imgs[0]))
        return b

    def icon(self, parent, glyph, base, cmd, d=42):
        """Круглая глянцевая кнопка с цветным значком."""
        if gfx is None:
            return tk.Button(parent, text=glyph, command=cmd, bg=self.P["bg"], fg=self.P["main"], bd=0, font=("Segoe UI Emoji", 15),
                             cursor="hand2", activebackground=self.P["bg"])
        n, hv = self.keep(gfx.circle(d, base, glyph, ring=self.P["light"])), self.keep(gfx.circle(d, gfx.mix(base, "#ffffff", 0.2), glyph, ring="#ffffff", glow=self.P["main"]))
        b = tk.Button(parent, image=n, command=cmd, bg=parent.cget("bg"), activebackground=parent.cget("bg"), bd=0, highlightthickness=0,
                      relief="flat", cursor="hand2")
        b.bind("<Enter>", lambda e: b.config(image=hv)); b.bind("<Leave>", lambda e: b.config(image=n))
        return b

    # ------------------------------------------------------------ интерфейс
    def build(self):
        for w in self.win.winfo_children():
            w.destroy()
        self.P = P = self.pal()
        self._imgs = []
        self.win.configure(bg=P["bg"])
        st = ttk.Style(self.win)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("T.TCombobox", fieldbackground=P["card"], background=P["card"], foreground=P["text"], arrowcolor=P["text"])
        self.win.option_add("*TCombobox*Listbox.background", P["card"])
        self.win.option_add("*TCombobox*Listbox.foreground", P["text"])
        names = ["%s (%s)" % (self.api.langs[c][0], c) for c in self.codes]

        # шапка: торговая марка слева на чёрном, баннер Talking Translator справа (картинка растягивается по ширине окна)
        self._hdr = None
        try:
            hp = _asset("tt_header.png")
            if hp and Image is not None:
                self._hdr_src = Image.open(hp).convert("RGB")
                hf = tk.Frame(self.win, bg="#000000"); hf.pack(fill="x")
                self._hdr_lb = tk.Label(hf, bg="#000000", bd=0); self._hdr_lb.pack(anchor="w")
                self._hdr_w = 0

                def fit(e=None, hf=hf):
                    try:
                        ratio = self._hdr_src.width / self._hdr_src.height
                        w = min(max(300, hf.winfo_width()), int(110 * ratio)); h = int(w / ratio)
                        if abs(w - self._hdr_w) < 4:
                            return
                        self._hdr_w = w
                        self._hdr = ImageTk.PhotoImage(self._hdr_src.resize((w, h), Image.LANCZOS), master=self.win)
                        self._hdr_lb.config(image=self._hdr)
                    except Exception:
                        pass
                hf.bind("<Configure>", fit)
                self.win.after(60, fit)
        except Exception:
            pass

        # верхняя полоса: общие кнопки (значки из набора пользователя)
        tools = tk.Frame(self.win, bg=P["bg"]); tools.pack(fill="x", padx=8, pady=(6, 0))
        self.icon_btn(tools, "back", self.back, 40, lambda: self.btn(tools, "◀ Назад", "neutral", self.back, pady=3)).pack(side="left", padx=4)
        for name, cmd in (("history", self.history), ("cap", self.open_lecture), ("mic", self.open_dictaphone), ("broom", self.clear)):
            self.icon_btn(tools, name, cmd, 44).pack(side="left", padx=3)
        self.icon_btn(tools, "gear", self.menu, 44).pack(side="right", padx=4)

        # две половины экрана: слева и справа — собеседники сидят за одним экраном
        body = tk.Frame(self.win, bg=P["bg"]); body.pack(fill="both", expand=True, padx=8, pady=8)
        body.columnconfigure(0, weight=1, uniform="h"); body.columnconfigure(2, weight=1, uniform="h"); body.rowconfigure(0, weight=1)
        self.big, self.small, self.mic, self.cb, self.half = [None, None], [None, None], [None, None], [None, None], [None, None]
        self.level = 0.0
        for side, col in ((0, 0), (1, 2)):
            c = tk.Canvas(body, bg=P["panel"] if side == 0 else P["bg"], highlightthickness=0, bd=0)
            c.grid(row=0, column=col, sticky="nsew")
            self.half[side] = self.mic[side] = c
            cb = ttk.Combobox(c, values=names, state="readonly", style="T.TCombobox", width=22)
            cb.set(names[self.codes.index(self.src if side == 0 else self.dst)])
            cb.bind("<<ComboboxSelected>>", lambda e: self.lang_changed())
            self.cb[side] = cb
            c.create_image(0, 0, anchor="nw", tags="bg")
            c.create_window(0, 0, window=cb, tags="cb")
            self.small[side] = CText(c, c.create_text(0, 0, text="", anchor="n", justify="center", font=("Segoe UI", 12),
                                                      fill=_mix(P["panel"], "#ffffff", 0.7) if side == 0 else P["sub"], tags="small"))
            self.big[side] = CText(c, c.create_text(0, 0, text="", anchor="center", justify="center", font=("Segoe UI", 18, "bold"),
                                                    fill="#ffffff" if side == 0 else P["text"], tags="big"))
            c.create_text(0, 0, text="нажмите микрофон и говорите", anchor="s", font=("Segoe UI", 8), fill=P["sub"] if side else _mix(P["panel"], "#ffffff", 0.6), tags="cap")
            cph = self.iph("doc", 56)                                # копировать текст этой половины - справа от микрофона
            if cph is not None:
                c.create_image(0, 0, image=cph, tags="cpy")
            elif gfx is not None:
                c.create_image(0, 0, image=self.keep(gfx.circle(64, P["deep"], "⧉", ring=P["light"])), tags="cpy")
            else:
                c.create_text(0, 0, text="⧉", font=("Segoe UI", 26), fill=P["light"], tags="cpy")
            sph = self.iph("volume", 56)
            if sph is not None:                                       # динамик слева от микрофона: озвучить фразу этой половины
                c.create_image(0, 0, image=sph, tags="spk")
            elif gfx is not None:
                c.create_image(0, 0, image=self.keep(gfx.circle(64, P["deep"], "🔊", ring=P["light"])), tags="spk")
            else:
                c.create_text(0, 0, text="🔊", font=("Segoe UI Emoji", 26), fill=P["light"], tags="spk")
            c.tag_bind("spk", "<Button-1>", lambda e, s=side: self.say_side(s))
            c.tag_bind("spk", "<Enter>", lambda e, c=c: c.config(cursor="hand2"))
            c.tag_bind("spk", "<Leave>", lambda e, c=c: c.config(cursor=""))
            c.tag_bind("cpy", "<Button-1>", lambda e, s=side: self.copy_side(s))
            c.tag_bind("cpy", "<Enter>", lambda e, c=c: c.config(cursor="hand2"))
            c.tag_bind("cpy", "<Leave>", lambda e, c=c: c.config(cursor=""))
            for tg in ("big", "small"):                               # нажатие на текст - правка прямо на месте
                c.tag_bind(tg, "<Button-1>", lambda e, s=side, t=tg: self.inline_edit(s, t))
                c.tag_bind(tg, "<Enter>", lambda e, c=c: c.config(cursor="xterm"))
                c.tag_bind(tg, "<Leave>", lambda e, c=c: c.config(cursor=""))
            c.tag_bind("micimg", "<Button-1>", lambda e, s=side: self.listen(s))
            c.tag_bind("micimg", "<Enter>", lambda e, c=c: c.config(cursor="hand2"))
            c.tag_bind("micimg", "<Leave>", lambda e, c=c: c.config(cursor=""))
            c.bind("<Configure>", lambda e, s=side: self.layout(s, e.width, e.height))
        mid = tk.Frame(body, bg=P["bg"]); mid.grid(row=0, column=1, sticky="ns", padx=4)
        tk.Button(mid, text="⇄", command=self.swap, bg=P["bg"], fg=P["sub"], bd=0, font=("Segoe UI", 18, "bold"), cursor="hand2",
                  activebackground=P["bg"]).pack(expand=True)
        self.status = tk.Label(self.win, text="", bg=P["bg"], fg=P["sub"], font=("Segoe UI", 9), wraplength=900)
        self.status.pack(fill="x", pady=(0, 6))
        self.show_last()

    def layout(self, side, w, h):
        """Раскладка половины: градиентный фон, язык, тексты, микрофон, подсказка, кнопка правки."""
        if w < 50 or h < 50:
            return
        P, c = self.P, self.half[side]
        if gfx is not None and Image is not None:
            try:
                im = gradient(max(w, 2), max(h, 2), _mix(P["panel"], "#000000", 0.0), P["main"], True) if side == 0 else \
                    gradient(max(w, 2), max(h, 2), P["bg"], _mix(P["bg"], P["deep"], 0.35) if self.dark else _mix("#ffffff", P["main"], 0.10))
                self._bgph = getattr(self, "_bgph", {}); self._bgph[side] = ImageTk.PhotoImage(im, master=self.win)
                c.itemconfigure("bg", image=self._bgph[side])
            except Exception:
                pass
        c.coords("cb", w / 2, 26)
        wl = max(160, w - 44)
        c.coords("small", w / 2, 56); c.itemconfigure("small", width=wl)
        mic_cy = h - 92
        c.coords("big", w / 2, (96 + mic_cy - 62) / 2 + 10); c.itemconfigure("big", width=wl)
        c.coords("cap", w / 2, h - 8)
        c.coords("cpy", w / 2 + 112, mic_cy)
        c.coords("spk", w / 2 - 112, mic_cy)
        self.mic_c = (w / 2, mic_cy)
        self.draw_mic()

    def show_last(self):
        if not getattr(self, "big", None) or not self.big[0] or not self.big[0].winfo_exists():
            return
        sp, ls = self.last["side"], 1 - self.last["side"]
        self.close_inline()
        for s in (0, 1):
            self.big[s].config(text=""); self.small[s].config(text="")
        if self.last["tr"]:
            self.small[sp].config(text="🗣 " + self.last["orig"])
            self.big[ls].config(text=self.last["tr"])
        else:
            self.big[0].config(text="Говорите — перевод\nпоявится справа"); self.big[1].config(text="Говорите — перевод\nпоявится слева")

    def lang_changed(self):
        self.src = self.codes[self.cb[0].current()]
        self.dst = self.codes[self.cb[1].current()]
        self.cfg["src"], self.cfg["dst"] = self.src, self.dst
        self.api.save()

    def swap(self):
        self.src, self.dst = self.dst, self.src
        self.cb[0].set(self.cb[0]["values"][self.codes.index(self.src)])
        self.cb[1].set(self.cb[1]["values"][self.codes.index(self.dst)])
        self.lang_changed()

    def mic_img(self):
        """Круг с обводкой и объёмная картинка микрофона — тот же значок, что на Android (tt_mic.png)."""
        if getattr(self, "_mic_key", None) == (self.P["main"], self.dark, self.style[0]):
            return self._mic_ph
        P, d, ss = self.P, 104, 3
        S = d * ss
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
        dr.ellipse([6, 6, S - 6, S - 6], fill=_hex3(P["card"]) + (255,), outline=_hex3(P["main"]) + (255,), width=3 * ss)
        pth = _asset("tt_mic.png")
        if pth:
            mi = Image.open(pth).convert("RGBA"); k = S * 0.62 / mi.width
            mi = mi.resize((int(mi.width * k), int(mi.height * k)), Image.LANCZOS)
            im.alpha_composite(mi, ((S - mi.width) // 2, (S - mi.height) // 2))
        self._mic_ph = ImageTk.PhotoImage(im.resize((d, d), Image.LANCZOS), master=self.win)
        self._mic_key = (P["main"], self.dark, self.style[0])
        return self._mic_ph

    def draw_mic(self):
        P = self.P
        for side in (0, 1):
            try:
                c = self.half[side]
                if not c.winfo_exists():
                    return
            except Exception:
                return
            c.delete("mic")
            cx, cy = getattr(self, "mic_c", (0, 0))
            if not cx:
                continue
            act = self.busy and self.active == side
            if gfx is not None and Image is not None and _asset("tt_mic.png"):
                try:
                    c.create_image(cx, cy, image=self.mic_img(), tags=("mic", "micimg"))
                except Exception:
                    c.create_oval(cx - 48, cy - 48, cx + 48, cy + 48, fill=P["card"], outline=P["main"], width=3, tags=("mic", "micimg"))
            else:
                c.create_oval(cx - 48, cy - 48, cx + 48, cy + 48, fill=P["card"], outline=P["main"], width=3, tags=("mic", "micimg"))
                c.create_text(cx, cy, text="🎙", font=("Segoe UI Emoji", 30), fill=P["main"], tags=("mic", "micimg"))
            c.create_oval(cx - 56, cy - 56, cx + 56, cy + 56, outline=_mix(P["card"], P["main"], 0.35), width=4, tags="mic")     # дорожка кольца
            if act:                                                                           # дуга по громкости голоса
                c.create_arc(cx - 56, cy - 56, cx + 56, cy + 56, start=90, extent=-(40 + 300 * min(1.0, self.level * 6)), style="arc",
                             outline=P["main"], width=6, tags="mic")
                g = 56 + 6 * min(1.0, self.level * 8)
                c.create_oval(cx - g, cy - g, cx + g, cy + g, outline=_mix(P["card"], P["light"], 0.5), width=2, tags="mic")

    # ------------------------------------------------------------ распознавание и перевод
    def say(self, s):
        self.api.ui(lambda: self.status.config(text=s) if self.status.winfo_exists() else None)

    def set_result(self, orig, tr, side):
        self.last = {"orig": orig, "tr": tr, "side": side}
        try:
            from sv import history
            history.add("talk", self.src if side == 0 else self.dst, self.dst if side == 0 else self.src, orig, tr)
        except Exception:
            pass
        self.api.ui(lambda: self.win.winfo_exists() and self.show_last())

    def listen(self, side):
        if self.busy:
            self.stop_evt.set()                                  # повторное нажатие — закончить запись сейчас
            return
        self.busy = True
        self.active = side
        self.stop_evt.clear()
        self.draw_mic()
        threading.Thread(target=self._listen, args=(side,), daemon=True).start()

    def _finish(self):
        def f():
            self.busy = False
            if self.win.winfo_exists():
                self.draw_mic()
        self.api.ui(f)

    def _listen(self, side):
        src, dst = (self.src, self.dst) if side == 0 else (self.dst, self.src)
        try:
            self.api.com_init()
            self.say("Слушаю… говорите (нажмите ещё раз, чтобы закончить)")
            audio = self.record()
            if audio is None or len(audio) < 8000:
                self.say("Речь не услышана. Проверьте микрофон и нажмите ещё раз.")
                return
            self.say("Распознаю…")
            text, _lang = self.api.transcribe(audio, src)
            text = clean(text)
            if not text:
                self.say("Речь не распознана.")
                return
            self.say("Перевожу…")
            tr = self.api.translate(text, src, dst)
            self.set_result(text, tr, side)
            self.add_hist(text, tr, src, dst)
            self.say("Озвучиваю…")
            self.speak(tr, dst)
            self.say("Готово.")
        except Exception as e:
            self.api.log("Talking Translator: %s" % e)
            self.say("Ошибка: %s" % e)
        finally:
            self._finish()

    def record(self, max_s=30):
        mic = Mic()
        try:
            rate = mic.rate
            chunks, started, quiet_since, t0 = [], False, None, time.time()
            noise = []
            while not self.stop_evt.is_set() and time.time() - t0 < max_s:
                x = mic.read()
                rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
                self.level = rms
                self.api.ui(self.draw_mic)
                if len(noise) < 8:
                    noise.append(rms)
                    chunks.append(x)
                    continue
                thr = max(0.012, 3.0 * float(np.mean(noise)))
                if rms > thr:
                    started, quiet_since = True, None
                elif started and quiet_since is None:
                    quiet_since = time.time()
                chunks.append(x)
                if started and quiet_since and time.time() - quiet_since > 1.1:
                    break
                if not started and time.time() - t0 > 9:
                    return None
            if not started:
                return None
            return self.api.to16k(np.concatenate(chunks), rate).astype(np.float32)
        finally:
            mic.close()
            self.level = 0.0

    def speak(self, text, lang, pct=None):
        tts = self.api.new_tts()
        tts.speak(text, lang, threading.Event(), pct)

    # ------------------------------------------------------------ кнопки
    def say_last(self):
        t = self.last["tr"]
        if not t:
            return
        dst = self.dst if self.last["side"] == 0 else self.src
        threading.Thread(target=lambda: (self.api.com_init(), self.speak(t, dst)), daemon=True).start()

    def say_side(self, side):
        """Динамик у микрофона: озвучивает фразу своей половины экрана на языке этой половины."""
        if not self.last["tr"]:
            return
        text = self.last["orig"] if self.last["side"] == side else self.last["tr"]
        lang = self.src if side == 0 else self.dst
        if text:
            threading.Thread(target=lambda: (self.api.com_init(), self.speak(text, lang)), daemon=True).start()

    def side_text(self, side):
        """Текст, который показан на этой половине: свой оригинал (если говорил этот собеседник) или перевод."""
        if not self.last["tr"] and not self.last["orig"]:
            return ""
        return self.last["orig"] if self.last["side"] == side else self.last["tr"]

    def copy_side(self, side):
        t = self.side_text(side)
        if t:
            self.root.clipboard_clear(); self.root.clipboard_append(t)
            self.status.config(text="Скопировано.")

    def close_inline(self, commit=False):
        ed = getattr(self, "_ied", None)
        if not ed:
            return
        self._ied = None
        try:
            text = ed["w"].get("1.0", "end").strip() if commit else None
            ed["c"].delete(ed["win"])
            ed["w"].destroy()
        except Exception:
            text = None
        if commit and text is not None and text != ed["old"]:
            self.apply_inline(ed["which"], text, ed["old"])

    def inline_edit(self, side, tg):
        """Нажатие на текст: он становится редактируемым на том же месте. Enter - готово, Esc - отмена, Shift+Enter - новая строка."""
        if not self.last["tr"]:
            return
        self.close_inline(True)
        sp = self.last["side"]
        which = "orig" if (tg == "small" or side == sp) else "tr"
        old = self.last[which]
        c = self.half[side]
        item = (self.small if tg == "small" else self.big)[side].item
        bb = c.bbox(item)
        if not bb:
            return
        cw = max(40, c.winfo_width())
        w_ = min(cw - 24, max(bb[2] - bb[0] + 60, 300))
        h_ = max(bb[3] - bb[1] + 36, 84)
        font = c.itemcget(item, "font")
        fg = c.itemcget(item, "fill")
        t = tk.Text(c, wrap="word", font=font, bg=self.P["card"], fg=self.P["text"], insertbackground=self.P["text"], relief="flat",
                    highlightthickness=3, highlightbackground=self.P["main"], highlightcolor=self.P["light"], padx=8, pady=6, undo=True)
        t.insert("1.0", old)
        t.tag_configure("c", justify="center"); t.tag_add("c", "1.0", "end")
        cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
        win = c.create_window(cx, cy, window=t, width=w_, height=h_, tags="ied")
        self._ied = {"w": t, "c": c, "win": win, "which": which, "old": old}
        t.focus_set(); t.mark_set("insert", "end")
        t.bind("<Return>", lambda e: (self.close_inline(True), "break")[1])
        t.bind("<Escape>", lambda e: (self.close_inline(False), "break")[1])
        t.bind("<FocusOut>", lambda e: self.root.after(120, lambda: self.close_inline(True)))
        self.status.config(text="Правьте текст на месте. Enter — готово, Esc — отмена.")

    def apply_inline(self, which, text, old):
        """Сохраняет исправление; исправленный оригинал переводится заново и подставляется в перевод."""
        self.last[which] = text
        h = self.hist()
        if h:
            h[0]["o" if which == "orig" else "r"] = text
        self.api.save()
        self.show_last()
        if which != "orig" or not text:
            self.status.config(text="Исправлено.")
            return
        sp = self.last["side"]
        f, to = (self.src, self.dst) if sp == 0 else (self.dst, self.src)
        self.status.config(text="Перевожу исправленный текст…")

        def work():
            try:
                res = self.api.translate(text, f, to)
            except Exception as e:
                res, err = None, str(e)
            else:
                err = ""

            def done():
                if res is None:
                    self.status.config(text="Не получилось перевести: %s" % err)
                    return
                if self.last["orig"] != text:
                    return
                self.last["tr"] = res
                hh = self.hist()
                if hh:
                    hh[0]["r"] = res
                self.api.save()
                self.show_last()
                self.status.config(text="Исправлено и переведено заново.")
            self.api.ui(done)
        threading.Thread(target=work, daemon=True).start()

    def copy_last(self):
        t = self.last["tr"]
        if t:
            self.root.clipboard_clear(); self.root.clipboard_append(t)
            self.status.config(text="Скопировано.")

    def edit_dialog(self):
        """Ручное исправление оригинала и перевода; можно тут же перевести исправленный текст заново."""
        if not (self.last["orig"] or self.last["tr"]):
            self.status.config(text="Пока нечего исправлять — сначала скажите фразу.")
            return
        P, sp = self.P, self.last["side"]
        a_code, b_code = (self.src, self.dst) if sp == 0 else (self.dst, self.src)
        la, lb = self.api.langs[a_code][0], self.api.langs[b_code][0]
        w = tk.Toplevel(self.win); w.title("Исправить текст"); w.configure(bg=P["bg"]); w.transient(self.win)
        w.geometry("640x470+%d+%d" % (max(0, self.win.winfo_rootx() + 150), max(0, self.win.winfo_rooty() + 60)))

        def field(title, text, h):
            tk.Label(w, text=title, bg=P["bg"], fg=P["ink"], font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=16, pady=(12, 2))
            x = tk.Text(w, height=h, wrap="word", font=("Segoe UI", 13), bg=P["card"], fg=P["text"], insertbackground=P["text"],
                        relief="flat", highlightthickness=2, highlightbackground=P["deep"], highlightcolor=P["main"], padx=8, pady=6, undo=True)
            x.pack(fill="both", expand=True, padx=16)
            x.insert("1.0", text)
            return x
        eo = field("Оригинал (%s)" % la, self.last["orig"], 4)
        et = field("Перевод (%s)" % lb, self.last["tr"], 4)
        info = tk.Label(w, text="", bg=P["bg"], fg=P["sub"], font=("Segoe UI", 9)); info.pack(pady=(4, 0))

        def grab():
            return eo.get("1.0", "end").strip(), et.get("1.0", "end").strip()

        def store(o, r):
            self.last = {"orig": o, "tr": r, "side": sp}
            h = self.hist()
            if h:
                h[0]["o"], h[0]["r"] = o, r
            self.api.save()
            self.show_last()

        def save():
            o, r = grab()
            store(o, r)
            w.destroy()

        def redo(from_orig):
            o, r = grab()
            src_t, f, to = (o, a_code, b_code) if from_orig else (r, b_code, a_code)
            if not src_t:
                info.config(text="Нечего переводить — поле пустое.")
                return
            info.config(text="Перевожу…")
            for b_ in btns:
                b_.config(state="disabled")

            def work():
                try:
                    res = self.api.translate(src_t, f, to)
                except Exception as e:
                    res, err = None, str(e)
                else:
                    err = ""

                def done():
                    if not w.winfo_exists():
                        return
                    if res is None:
                        info.config(text="Не получилось перевести: %s" % err)
                        for b_ in btns:
                            b_.config(state="normal")
                        return
                    if from_orig:
                        store(o, res)
                    else:
                        store(res, r)
                    w.destroy()
                    threading.Thread(target=lambda: self.speak(res, to), daemon=True).start()
                self.api.ui(done)
            threading.Thread(target=work, daemon=True).start()
        row = tk.Frame(w, bg=P["bg"]); row.pack(pady=10)
        btns = [self.btn(row, "💾 Сохранить", "main", save, font=("Segoe UI", 11, "bold")),
                self.btn(row, "↻ Оригинал → перевести заново", "deep", lambda: redo(True), font=("Segoe UI", 11, "bold")),
                self.btn(row, "↻ Перевод → оригинал", "neutral", lambda: redo(False), font=("Segoe UI", 11, "bold"))]
        for b_ in btns:
            b_.pack(side="left", padx=4)
        w.bind("<Escape>", lambda e: w.destroy())
        w.after(100, lambda: (eo.focus_set() if eo.winfo_exists() else None))

    def clear(self):
        self.last = {"orig": "", "tr": "", "side": 0}
        self.show_last(); self.status.config(text="")

    def back(self):
        self.close()
        try:
            self.api.back()
        except Exception:
            pass

    def close(self):
        self.stop_evt.set()
        if self.lec:
            self.lec.stop()
        try:
            self.win.destroy()
        except Exception:
            pass
        TalkWindow.current = None

    # ------------------------------------------------------------ история и избранное
    def hist(self):
        return self.cfg.setdefault("hist", [])

    def add_hist(self, text, tr, src, dst):
        h = self.hist()
        h.insert(0, {"t": time.strftime("%d.%m %H:%M"), "o": text, "r": tr, "s": src, "d": dst, "f": False})
        del h[200:]
        self.api.save()

    def fav(self):
        h = self.hist()
        if not h:
            return
        h[0]["f"] = not h[0].get("f")
        self.api.save()
        self.status.config(text="★ В избранном" if h[0]["f"] else "Убрано из избранного")

    def history(self, only_fav=False):
        items = [x for x in self.hist() if not only_fav or x.get("f")]
        if not items:
            messagebox.showinfo("Talking Translator", "Пока пусто.", parent=self.win)
            return
        P = self.P
        w = tk.Toplevel(self.win); w.title("Избранное" if only_fav else "История"); w.configure(bg=P["bg"]); w.geometry("520x460")
        lb = tk.Listbox(w, bg=P["card"], fg=P["text"], selectbackground=P["main"], bd=0, font=("Segoe UI", 10), activestyle="none")
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for x in items:
            lb.insert("end", "%s%s  %s → %s" % ("★ " if x.get("f") else "", x["t"], x["o"], x["r"]))
        def pick(_e=None):
            sel = lb.curselection()
            if sel:
                x = items[sel[0]]
                self.src, self.dst = x["s"], x["d"]
                self.cb[0].set(self.cb[0]["values"][self.codes.index(self.src)]); self.cb[1].set(self.cb[1]["values"][self.codes.index(self.dst)])
                self.lang_changed(); self.set_result(x["o"], x["r"], 0); w.destroy()
        lb.bind("<Double-Button-1>", pick)
        self.btn(w, "Открыть выбранное", "main", pick).pack(pady=(0, 8))

    # ------------------------------------------------------------ меню ⋮
    COLS = ["#00b24a", "#1a73ff", "#ff7a00", "#8e3dff", "#e91e63", "#00a3cc"]

    def pill_window(self, title, entries, width=0):
        """Меню из крупных объёмных кнопок — в стиле меню Video Translation; окно подгоняется под самый длинный текст."""
        P = self.P
        w = tk.Toplevel(self.win); w.title(title); w.configure(bg=P["bg"]); w.transient(self.win)
        f = tkfont.Font(family="Segoe UI", size=12, weight="bold")
        bw = max([f.measure(e[0]) for e in entries] + [f.measure(title)]) + 90
        tk.Label(w, text=title, bg=P["deep"], fg="#ffffff", font=("Segoe UI", 15, "bold"), padx=16, pady=10).pack(fill="x", pady=(0, 8))
        for i, (label, cmd, color) in enumerate(entries):
            col = color or self.COLS[i % len(self.COLS)]
            b = self.btn(w, label, col, (lambda c=cmd: (w.destroy(), c())), font=("Segoe UI", 12, "bold"), pady=9, minw=bw)
            b.pack(pady=3)
        w.update_idletasks()
        W, H = max(width, bw + 60), w.winfo_reqheight() + 16
        w.geometry("%dx%d+%d+%d" % (W, H, max(0, self.win.winfo_rootx() + 60), max(0, self.win.winfo_rooty() + 40)))
        return w

    def menu(self):
        self.pill_window("⚙ Настройки Talking Translator", [
            ("◀ Назад в меню 4 программ", self.back, "#0d2fd6"),
            ("🎓 Непрерывный перевод (лекция)", self.open_lecture, None),
            ("🎙 Диктофон (речь → текст)", self.open_dictaphone, None),
                        ("🕘 История", self.history, None),
            ("🎨 Оформление (стиль, тёмный режим)", self.appearance, None),
            ("🔧 Модели, голос, онлайн/офлайн (общие настройки)", self.api.show_main, None),
            ("♻ Сбросить настройки по умолчанию", self.reset_all, "#e5002b")])

    def appearance(self):
        P = self.P
        w = tk.Toplevel(self.win); w.title("Оформление"); w.configure(bg=P["bg"]); w.geometry("360x330"); w.transient(self.win)
        tk.Label(w, text="Стиль цвета", bg=P["bg"], fg=P["text"], font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        v = tk.IntVar(value=self.cfg.get("style", 0))
        for i, s in enumerate(STYLES):
            tk.Radiobutton(w, text=s[0], variable=v, value=i, bg=P["bg"], fg=P["text"], selectcolor=P["card"], activebackground=P["bg"],
                           activeforeground=P["text"], command=lambda: self.apply_look(v.get(), None, w)).pack(anchor="w", padx=22)
        d = tk.BooleanVar(value=self.dark)
        tk.Checkbutton(w, text="Тёмный режим", variable=d, bg=P["bg"], fg=P["text"], selectcolor=P["card"], activebackground=P["bg"],
                       activeforeground=P["text"], command=lambda: self.apply_look(None, d.get(), w)).pack(anchor="w", padx=14, pady=8)
        self.btn(w, "Сбросить оформление по умолчанию", "neutral", lambda: self.apply_look(0, True, w, True)).pack(pady=6)

    def apply_look(self, style, dark, w=None, reset=False):
        if style is not None:
            self.cfg["style"] = style
        if dark is not None:
            self.cfg["dark"] = dark
        self.api.save()
        if w is not None:
            w.destroy()
        self.build()
        if w is not None:
            self.root.after(100, self.appearance)

    def reset_all(self):
        if messagebox.askyesno("Talking Translator", "Вернуть все настройки Talking Translator к исходным?\nИстория переводов останется.", parent=self.win):
            hist = self.cfg.get("hist", [])
            self.cfg.clear(); self.cfg["hist"] = hist
            self.src, self.dst = "ru", "en"
            self.api.save(); self.build()

    # ------------------------------------------------------------ режим «Лекция»
    def open_dictaphone(self):
        from sv import dictation
        if getattr(self, "dic", None) and self.dic.alive():
            self.dic.win.lift(); return
        self.dic = dictation.Dictaphone(self)

    def open_lecture(self):
        if self.lec and self.lec.alive():
            self.lec.win.lift(); return
        self.lec = Lecture(self)


class Lecture:
    """Непрерывный перевод: запись без остановок → фразы по паузе ≥1 с → распознавание → законченное предложение → перевод → озвучка."""
    def __init__(self, tw):
        self.tw, self.api, self.P = tw, tw.api, tw.P
        P = self.P
        self.src, self.dst = tw.src, tw.dst
        self.running = False
        self.stop_evt = threading.Event()
        self.q = []                                              # распознанные куски, ждущие перевода
        self.log_lines = []
        self.win = tk.Toplevel(tw.win)
        self.win.title("🎓 Непрерывный перевод"); self.win.configure(bg=P["bg"]); self.win.geometry("640x760")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        row = tk.Frame(self.win, bg=P["bg"]); row.pack(fill="x", padx=10, pady=8)
        names = ["%s (%s)" % (self.api.langs[c][0], c) for c in tw.codes]
        self.cb_s = ttk.Combobox(row, values=names, state="readonly", style="T.TCombobox", width=17)
        self.cb_d = ttk.Combobox(row, values=names, state="readonly", style="T.TCombobox", width=17)
        self.cb_s.set(names[tw.codes.index(self.src)]); self.cb_d.set(names[tw.codes.index(self.dst)])
        self.cb_s.pack(side="left"); tk.Label(row, text="→", bg=P["bg"], fg=P["sub"]).pack(side="left", padx=6); self.cb_d.pack(side="left")
        self.cb_s.bind("<<ComboboxSelected>>", lambda e: self.langs()); self.cb_d.bind("<<ComboboxSelected>>", lambda e: self.langs())
        sp = tk.Frame(self.win, bg=P["bg"]); sp.pack(fill="x", padx=10)
        tk.Label(sp, text="Скорость озвучки:", bg=P["bg"], fg=P["text"]).pack(side="left")
        self.speed = tk.DoubleVar(value=1.0)
        tk.Scale(sp, from_=0.7, to=2.2, resolution=0.1, orient="horizontal", variable=self.speed, bg=P["bg"], fg=P["text"],
                 troughcolor=P["card"], highlightthickness=0, length=260).pack(side="left", padx=8)
        self.phones = tk.BooleanVar(value=True)
        tk.Checkbutton(self.win, text="Наушники (микрофон не глушить во время озвучки)", variable=self.phones, bg=P["bg"], fg=P["text"],
                       selectcolor=P["card"], activebackground=P["bg"], activeforeground=P["text"]).pack(anchor="w", padx=10)
        self.state = tk.Label(self.win, text="Остановлено", bg=P["bg"], fg=P["ink"], font=("Segoe UI", 11, "bold"))
        self.state.pack(anchor="w", padx=10, pady=(6, 0))
        self.online = tk.BooleanVar(value=bool(tw.cfg.get("dict", {}).get("online", True)))
        tk.Checkbutton(self.win, text="Исправлять ошибки и знаки препинания (онлайн)", variable=self.online, bg=P["bg"], fg=P["text"],
                       selectcolor=P["card"], activebackground=P["bg"], activeforeground=P["text"]).pack(anchor="w", padx=10)
        kw = dict(bg=P["card"], fg=P["text"], insertbackground=P["text"], wrap="word", bd=0, padx=8, pady=6, undo=True,
                  highlightthickness=2, highlightbackground=P["deep"], highlightcolor=P["main"])
        tk.Label(self.win, text="Текст лекции (можно править)", bg=P["bg"], fg=P["ink"], font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=10)
        self.out = tk.Text(self.win, font=("Segoe UI", 12), height=9, **kw)
        self.out.pack(fill="both", expand=True, padx=10, pady=(2, 4))
        tk.Label(self.win, text="Перевод", bg=P["bg"], fg=P["ink"], font=("Segoe UI", 10, "bold"), anchor="w").pack(fill="x", padx=10)
        self.out_tr = tk.Text(self.win, font=("Segoe UI", 12, "bold"), height=6, **kw)
        self.out_tr.pack(fill="both", expand=True, padx=10, pady=(2, 6))
        bar = tk.Frame(self.win, bg=P["bg"]); bar.pack(pady=(0, 10))
        self.b_go = tw.btn(bar, "▶ Старт", "main", self.toggle); self.b_go.pack(side="left", padx=4)
        tw.btn(bar, "💾 Сохранить", "deep", self.save).pack(side="left", padx=4)
        tw.btn(bar, "📝 Текст", "neutral", self.open_text).pack(side="left", padx=4)
        tw.btn(bar, "📚 Лекции", "neutral", self.library).pack(side="left", padx=4)
        tw.btn(bar, "🆕 Новая", "neutral", self.new).pack(side="left", padx=4)
        tw.btn(bar, "Закрыть", "neutral", self.close).pack(side="left", padx=4)
        self.lec_id = None

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False

    def langs(self):
        self.src = self.tw.codes[self.cb_s.current()]; self.dst = self.tw.codes[self.cb_d.current()]   # языки меняются в любой момент

    def toggle(self):
        if self.running:
            self.stop(); self.state.config(text="Пауза")
        else:
            self.running = True; self.stop_evt.clear(); self.speaking = False
            self.b_go.config(text="⏸ Пауза"); self.state.config(text="Слушаю…")
            threading.Thread(target=self.capture, daemon=True).start()
            threading.Thread(target=self.process, daemon=True).start()

    def stop(self):
        self.running = False; self.stop_evt.set(); self.b_go.config(text="▶ Старт")

    def new(self):
        self.out.delete("1.0", "end"); self.out_tr.delete("1.0", "end"); self.log_lines.clear(); self.q.clear(); self.lec_id = None

    def close(self):
        self.stop()
        try:
            self.win.destroy()
        except Exception:
            pass

    def show(self, orig, tr):
        """Текст идёт сплошным абзацем, без нумерации фраз: оригинал сверху, перевод ниже."""
        def f():
            if self.alive():
                for box, s in ((self.out, orig), (self.out_tr, tr)):
                    cur = box.get("1.0", "end").rstrip("\n")
                    box.insert("end-1c", ("" if not cur else " ") + s); box.see("end")
        self.api.ui(f)
        self.log_lines.append((orig, tr))

    def capture(self):
        try:
            mic = Mic()
        except Exception as e:
            self.api.ui(lambda: self.state.config(text="Микрофон недоступен: %s" % e)); self.running = False; return
        try:
            buf, started, quiet_since, noise = [], False, None, []
            while self.running:
                x = mic.read()
                if getattr(self, "speaking", False) and not self.phones.get():
                    buf, started, quiet_since = [], False, None            # режим динамика: во время озвучки микрофон «глухой»
                    continue
                rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
                if len(noise) < 10 and not started:
                    noise.append(rms)
                thr = max(0.012, 3.0 * float(np.mean(noise or [0.004])))
                if rms > thr:
                    started, quiet_since = True, None
                elif started and quiet_since is None:
                    quiet_since = time.time()
                if started or len(buf) < 6:
                    buf.append(x)
                if not started and len(buf) > 6:
                    buf = buf[-6:]
                if started and (quiet_since and time.time() - quiet_since > 1.0 or sum(len(b) for b in buf) > mic.rate * 25):
                    seg = np.concatenate(buf)
                    buf, started, quiet_since = [], False, None
                    if len(seg) > mic.rate * 0.6:
                        self.q.append(self.api.to16k(seg, mic.rate).astype(np.float32))
            if started and buf:                                       # пауза: недосказанное не теряется
                seg = np.concatenate(buf)
                if len(seg) > mic.rate * 0.6:
                    self.q.append(self.api.to16k(seg, mic.rate).astype(np.float32))
        finally:
            mic.close()

    def process(self):
        self.api.com_init()
        tts = self.api.new_tts()
        pending, pend_src = "", None
        while self.running or self.q:
            if not self.q:
                time.sleep(0.1)
                if not self.running:
                    break
                continue
            audio = self.q.pop(0)
            src, dst = self.src, self.dst
            try:
                text, _l = self.api.transcribe(audio, src)
                text = clean(text)
                if not text:
                    continue
                pending = (pending + " " + text).strip()
                if SENT_END.search(pending) or len(pending) > 220 or not self.q and len(pending) > 90:
                    from sv import dictation
                    pending = dictation.fix_text(pending, src, bool(self.online.get()))     # знаки препинания и исправление ошибок
                    tr = self.api.translate(pending, src, dst)
                    self.show(pending, tr)
                    pct = int(100 * float(self.speed.get())) + (40 if len(self.q) > 2 else 0)     # при отставании ускоряется само
                    self.speaking = True
                    try:
                        tts.speak(tr, dst, threading.Event(), min(pct, 300))
                    finally:
                        self.speaking = False
                    pending = ""
            except Exception as e:
                self.api.log("Лекция: %s" % e)
                self.api.ui(lambda e=e: self.state.config(text="Ошибка: %s" % e))
        if pending:                                                  # пауза: дописать и перевести остаток фразы
            try:
                from sv import dictation
                src, dst = self.src, self.dst
                pending = dictation.fix_text(pending, src, bool(self.online.get()))
                self.show(pending, self.api.translate(pending, src, dst))
            except Exception as e:
                self.api.log("Лекция (остаток): %s" % e)

    def texts(self):
        return self.out.get("1.0", "end").strip(), self.out_tr.get("1.0", "end").strip()

    def lectures(self):
        return self.tw.cfg.setdefault("lect", [])

    def save(self):
        """Сохраняет лекцию (текст и перевод) в «Лекции» и открывает её текст: править, копировать, переводить, озвучивать, отправлять."""
        o, r = self.texts()
        if not o:
            self.state.config(text="Пока нечего сохранять: начните лекцию.")
            return
        if self.running:
            self.stop(); self.state.config(text="Пауза")
        L = self.lectures()
        if self.lec_id is not None and self.lec_id < len(L):
            L[self.lec_id].update(o=o, r=r, src=self.src, dst=self.dst)
        else:
            L.insert(0, {"t": time.strftime("%d.%m.%Y %H:%M"), "o": o, "r": r, "src": self.src, "dst": self.dst}); self.lec_id = 0
            del L[100:]
        self.api.save()
        self.state.config(text="Лекция сохранена в «📚 Лекции».")
        self.open_text()

    def open_text(self):
        o, r = self.texts()
        if not o:
            self.state.config(text="Пока нет текста лекции.")
            return
        from sv import dictation

        def on_save(t):
            self.out.delete("1.0", "end"); self.out.insert("1.0", t)
            L = self.lectures()
            if self.lec_id is not None and self.lec_id < len(L):
                L[self.lec_id]["o"] = t
            self.api.save()
        dictation.Dictaphone(self.tw, init_text=o, lang=self.src, to=self.dst, title="📝 Текст лекции", on_save=on_save)

    def library(self):
        L = self.lectures()
        if not L:
            self.state.config(text="Сохранённых лекций пока нет."); return
        w = tk.Toplevel(self.win); w.title("Лекции"); w.configure(bg=self.P["bg"]); w.geometry("520x380")
        lb = tk.Listbox(w, bg=self.P["card"], fg=self.P["text"], font=("Segoe UI", 11), activestyle="none", selectbackground=self.P["main"])
        lb.pack(fill="both", expand=True, padx=10, pady=10)
        for it in L:
            lb.insert("end", "%s — %s" % (it["t"], it["o"][:60].replace("\n", " ")))

        def pick(_=None):
            s = lb.curselection()
            if s:
                it = L[s[0]]
                self.out.delete("1.0", "end"); self.out.insert("1.0", it["o"])
                self.out_tr.delete("1.0", "end"); self.out_tr.insert("1.0", it.get("r", ""))
                self.lec_id = s[0]; w.destroy(); self.open_text()
        lb.bind("<Double-Button-1>", pick)
        self.tw.btn(w, "Открыть выбранную", "main", pick).pack(pady=(0, 10))


def active():
    """Талкинг Транслейтор «работает»: идёт запись/перевод или включена лекция (тогда F10 открывает именно это окно)."""
    cur = TalkWindow.current
    try:
        return bool(cur and cur.win.winfo_exists() and (cur.busy or (cur.lec and cur.lec.alive() and cur.lec.running) or (getattr(cur, "dic", None) and cur.dic.alive() and cur.dic.running)))
    except Exception:
        return False


def toggle(root, api):
    """F10: окно Talking Translator показать / спрятать (крестик закрывает окно совсем)."""
    cur = TalkWindow.current
    try:
        if cur is not None and cur.win.winfo_exists():
            if cur.win.state() == "normal" and cur.win.winfo_viewable():
                cur.win.withdraw()
            else:
                cur.win.deiconify(); cur.win.lift(); cur.win.focus_force()
            return
    except Exception:
        pass
    show(root, api)


def exists():
    cur = TalkWindow.current
    try:
        return bool(cur is not None and cur.win.winfo_exists())
    except Exception:
        return False


def show(root, api):
    cur = TalkWindow.current
    if cur is not None:
        try:
            cur.win.deiconify(); cur.win.lift(); cur.win.focus_force()
            return cur
        except Exception:
            TalkWindow.current = None
    TalkWindow.current = TalkWindow(root, api)
    return TalkWindow.current
