"""Меню Super Translation: четыре большие кнопки-баннера. Открывается по F10 (клавишу можно сменить)."""
import os
import sys
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFont, ImageTk

CARDS = [
    {"key": "talk", "title": "Talking translator", "sub": "Голосовой перевод", "img": "card_tt.jpg", "ready": True},
    {"key": "video", "title": "Video Translation", "sub": "Перевод видео", "img": "card_vt.jpg", "ready": True},
    {"key": "subs", "title": "Subtitle Voice", "sub": "Перевод субтитров", "img": "card_sv.jpg", "ready": True},
    {"key": "screen", "title": "ScreenTranslator", "sub": "Перевод экрана и фото", "img": "card_st.jpg", "ready": True},
]
HOTKEYS = ["F6", "F7", "F10", "F11", "F12"]          # F8 и F9 заняты ScreenTranslator
BG, FG, ACC = "#0b1530", "#eaf0ff", "#5aa0ff"


def _menu_names():
    """Названия программ на языке меню пользователя (язык из настроек Subtitle Voice; нет настройки — русский)."""
    try:
        from sv import appnames
        from sv.config import Config
        return appnames.names(Config.load().get("ui_lang") or "ru")
    except Exception:
        return None


def _geom_path():
    d = os.path.join(os.environ.get("LOCALAPPDATA", str(Path.home())), "Babelo")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "launcher_geom.txt")


def _asset(name):
    for base in (getattr(sys, "_MEIPASS", None), os.path.dirname(os.path.abspath(sys.executable)),
                 str(Path(__file__).resolve().parent / "assets")):
        if base and os.path.exists(os.path.join(base, name)):
            return os.path.join(base, name)
    return None


def _card_image(card, w, hover=False):
    p = _asset(card["img"])
    if p:
        im = Image.open(p).convert("RGB")
    else:
        im = Image.new("RGB", (840, 254), (30, 40, 80))
        ImageDraw.Draw(im).text((30, 100), card["title"], fill=(255, 255, 255))
    h = int(w * im.height / im.width)
    im = im.resize((w, h), Image.LANCZOS)
    if not card["ready"]:
        im = ImageEnhance.Brightness(im).enhance(0.55)
        d = ImageDraw.Draw(im, "RGBA")
        txt = "СКОРО"
        try:
            f = ImageFont.truetype("arialbd.ttf", max(14, w // 26))
        except Exception:
            f = ImageFont.load_default()
        tw = d.textlength(txt, font=f)
        d.rounded_rectangle((w - tw - 40, 12, w - 12, 12 + w // 17), 10, fill=(0, 0, 0, 170))
        d.text((w - 26 - tw / 2, 12 + w // 34), txt, font=f, fill=(255, 220, 90), anchor="mm")
    elif hover:
        im = ImageEnhance.Brightness(im).enhance(1.12)
    return im


_FONT_CACHE = {}


def _font(size, bold=True):
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    f = None
    for name in (("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf") if bold else ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf")):
        try:
            f = ImageFont.truetype(name, size)
            break
        except Exception:
            continue
    _FONT_CACHE[key] = f or ImageFont.load_default()
    return _FONT_CACHE[key]


def wide_button(card, name, w, h, hover=False):
    """Красивая кнопка на всю ширину: слева баннер направления, справа название (на языке меню), подпись и стрелка."""
    S = 2                                                          # рисуем вдвое крупнее и уменьшаем — гладкие края
    W, H = w * S, h * S
    top, bot = ((34, 62, 120), (14, 30, 66)) if not hover else ((52, 92, 170), (22, 48, 104))
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for y in range(H):                                             # вертикальный градиент
        t = y / max(1, H - 1)
        d.line([(0, y), (W, y)], fill=tuple(int(top[k] + (bot[k] - top[k]) * t) for k in range(3)))
    pad = 10 * S
    ph = H - 2 * pad
    p = _asset(card["img"])
    try:
        pic = Image.open(p).convert("RGB") if p else None
    except Exception:
        pic = None
    pw = 0
    if pic is not None:
        pw = int(ph * pic.width / pic.height)
        if pw > W * 0.5:
            pw = int(W * 0.5)
        pic = pic.resize((pw, ph), Image.LANCZOS)
        if not card["ready"]:
            pic = ImageEnhance.Brightness(pic).enhance(0.55)
        m = Image.new("L", (pw, ph), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, pw - 1, ph - 1), min(ph // 2, 30 * S), fill=255)
        bg.paste(pic, (pad, pad), m)
    tx = pad + pw + 22 * S
    title, sub = name
    d = ImageDraw.Draw(bg)
    avail = W - tx - pad - 70 * S                                  # место под текст: до стрелки
    fs = max(18, min(40, h // 4)) * S

    def wrap(txt, font):
        out, cur = [], ""
        for wd in txt.split():
            t = (cur + " " + wd).strip()
            if cur and d.textlength(t, font=font) > avail:
                out.append(cur); cur = wd
            else:
                cur = t
        out.append(cur)
        return out
    while True:                                                    # название целиком: в одну-две строки, шрифт уменьшается, пока всё не поместится
        ft = _font(fs)
        lines = wrap(title, ft)
        if len(lines) <= 2 and max(d.textlength(x, font=ft) for x in lines) <= avail or fs <= 12 * S:
            break
        fs -= S
    fsub = max(10 * S, int(fs * 0.5))
    while d.textlength(sub, font=_font(fsub, False)) > avail and fsub > 9 * S:
        fsub -= S
    lh = int(fs * 1.15)
    block = lh * len(lines) + int(fsub * 1.5)
    y = (H - block) // 2
    for ln in lines:
        d.text((tx, y), ln, font=ft, fill=(240, 246, 255), anchor="lt"); y += lh
    d.text((tx, y + int(fsub * 0.2)), sub, font=_font(fsub, False), fill=(150, 178, 232), anchor="lt")
    ax = W - pad - 34 * S                                          # стрелка справа
    ay = H // 2
    d.polygon([(ax, ay - 20 * S), (ax + 28 * S, ay), (ax, ay + 20 * S)], fill=(255, 216, 107) if card["ready"] else (120, 130, 150))
    if not card["ready"]:
        txt = "СКОРО"
        f = _font(16 * S)
        tw = d.textlength(txt, font=f)
        d.rounded_rectangle((W - tw - 90 * S, pad, W - 50 * S, pad + 30 * S), 10 * S, fill=(0, 0, 0))
        d.text((W - 70 * S - tw / 2, pad + 15 * S), txt, font=f, fill=(255, 220, 90), anchor="mm")
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, W - 1, H - 1), min(H // 2, 44 * S), fill=255)
    out = Image.new("RGB", (W, H), (11, 21, 48))
    out.paste(bg, (0, 0), m)
    ImageDraw.Draw(out).rounded_rectangle((1, 1, W - 2, H - 2), min(H // 2, 44 * S), outline=(90, 160, 255) if hover else (50, 80, 140), width=3 * S)
    return out.resize((w, h), Image.LANCZOS)


_PILL = {"navy": ((70, 95, 200), (18, 32, 110), "#ffffff", (10, 20, 75)), "green": ((90, 215, 70), (25, 135, 25), "#ffffff", (15, 95, 15)),
         "red": ((255, 100, 95), (190, 20, 30), "#ffffff", (125, 10, 20)), "blue": ((70, 140, 255), (10, 70, 190), "#ffffff", (8, 45, 130)),
         "gold": ((255, 238, 110), (245, 180, 0), "#4a2a00", (170, 110, 0)),
         "purple": ((190, 120, 255), (95, 40, 190), "#ffffff", (65, 25, 130)),
         "orange": ((255, 190, 90), (225, 105, 0), "#ffffff", (150, 70, 0)),
         "gray": ((190, 196, 206), (120, 126, 138), "#f2f3f6", (85, 90, 100))}
_PILL_CACHE = {}


def pill_image(kind, w, h, hover=False, press=False):
    """Скруглённая глянцевая кнопка — тот же вид, что у кнопок Super Planner Calendar и Video Translation (рисует sv.theme.pill_pil)."""
    key = (kind, w, h, hover, press)
    if key in _PILL_CACHE:
        return _PILL_CACHE[key]
    from sv import theme
    top, bot, _, edge = _PILL[kind]
    hx = lambda c: "#%02x%02x%02x" % c
    ph = ImageTk.PhotoImage(theme.pill_pil(hx(bot), hx(top), hx(edge), "pressed" if press else ("active" if hover else "normal"), w, h))
    _PILL_CACHE[key] = ph
    return ph


try:
    from sv import icons as _ic0
    _ic0.install()
except Exception:
    pass


class PillBtn(tk.Canvas):
    def __init__(self, parent, text, command, kind="navy", bg=BG, h=42, minw=70):
        import tkinter.font as tkf
        f = ("Segoe UI", 11, "bold")
        try:
            tw = tkf.Font(font=f).measure(text)
        except Exception:
            tw = 8 * len(text)
        try:
            from sv import icons
            self._icn, text = icons.split(text)
            self._ih = h - 14
            iw = icons.photo(self._icn, self._ih).width() + 6 if self._icn and icons.photo(self._icn, self._ih) else 0
            if not iw:
                self._icn = None
        except Exception:
            self._icn, iw = None, 0
        try:
            tw = tkf.Font(font=f).measure(text) + iw
        except Exception:
            pass
        w = max(minw, tw + 36)
        super().__init__(parent, width=w, height=h, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._a = (text, command, kind, w, h, f)
        self._hover = self._press = False
        self.bind("<Enter>", lambda e: self._set(True, False))
        self.bind("<Leave>", lambda e: self._set(False, False))
        self.bind("<ButtonPress-1>", lambda e: self._set(self._hover, True))
        self.bind("<ButtonRelease-1>", self._up)
        self._draw()

    def set_kind(self, kind):
        a = list(self._a); a[2] = kind; self._a = tuple(a)
        self._draw()

    def config(self, **kw):                                  # как у обычной кнопки: .config(text=...)
        if "text" in kw:
            self.set_text(kw.pop("text"))
        if "state" in kw:
            self.state(["disabled" if kw.pop("state") == "disabled" else "!disabled"])
        if kw:
            super().config(**kw)

    configure = config

    def set_text(self, text):
        try:
            from sv import icons
            self._icn, text = icons.split(text)
        except Exception:
            self._icn = None
        a = list(self._a); a[0] = text; self._a = tuple(a)
        self._draw()

    def _set(self, hv, pr):
        self._hover, self._press = hv, pr
        self._draw()

    def state(self, st=None):                                # как ttk: .state(["disabled"]) / .state(["!disabled"])
        if st:
            for x in st:
                if x == "disabled":
                    self._off = True
                elif x == "!disabled":
                    self._off = False
            self._draw()
        return ("disabled",) if getattr(self, "_off", False) else ()

    def _up(self, e):
        if getattr(self, "_off", False):
            return
        was = self._press
        self._set(self._hover, False)
        if was and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height():
            self._a[1]()

    def _draw(self):
        text, _, kind, w, h, f = self._a
        if getattr(self, "_off", False):
            kind = "gray"
        self.delete("all")
        try:
            self._img = pill_image(kind, w, h, self._hover, self._press)
            self.create_image(0, 0, image=self._img, anchor="nw")
        except Exception:
            self.create_rectangle(1, 1, w - 1, h - 1, fill="#27406e", outline="")
        dy = 1 if self._press else 0
        ph = None
        if getattr(self, "_icn", None):
            try:
                from sv import icons
                ph = icons.photo(self._icn, self._ih)
            except Exception:
                ph = None
        if ph is not None:
            import tkinter.font as tkf
            try:
                tw = tkf.Font(font=f).measure(text)
            except Exception:
                tw = 8 * len(text)
            x0 = (w - (ph.width() + 6 + tw)) // 2
            self._ph = ph
            self.create_image(x0, h // 2 + dy, image=ph, anchor="w")
            self.create_text(x0 + ph.width() + 6, h // 2 + dy, text=text, fill=_PILL[kind][2], font=f, anchor="w", tags="t")
        else:
            self.create_text(w // 2, h // 2 + dy, text=text, fill=_PILL[kind][2], font=f, tags="t")


class Launcher:
    """Одно окно меню; повторный вызов show() просто выводит его на передний план.
    Четыре направления — красивые кнопки на всю ширину окна, сверху вниз."""
    def __init__(self, root, actions, hotkey, on_hotkey):
        self.root, self.actions, self.on_hotkey = root, actions, on_hotkey
        self.win = tk.Toplevel(root)
        self.win.title("Super Translation Panacea")
        try:                                                       # у меню 4 программ — значок Super Translation Panacea
            from PIL import Image as _PI, ImageTk as _IT
            self._ico = _IT.PhotoImage(_PI.open(_asset("stp_icon.png")).convert("RGBA").resize((64, 64)))
            self.win.iconphoto(False, self._ico)
        except Exception:
            pass
        self.win.configure(bg=BG)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass
        self.hotkey = hotkey
        self.win.resizable(True, True)
        self.win.minsize(420, 520)
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        W0, H0 = max(480, sw // 2), max(560, sh - 110)            # по умолчанию — правая половина экрана
        x0, y0 = sw - W0, 0
        try:                                                      # размер и место, которые выбрал пользователь
            gw, gh, gx, gy = [int(v) for v in open(_geom_path()).read().split()]
            if 420 <= gw <= sw and 520 <= gh <= sh:
                W0, H0, x0, y0 = gw, gh, max(-50, min(gx, sw - 100)), max(0, min(gy, sh - 100))
        except Exception:
            pass
        self.win.geometry("%dx%d+%d+%d" % (W0, H0, x0, y0))
        self.win.update_idletasks()
        self._size = (0, 0)
        self._after = None
        self._build(W0, H0)
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Configure>", self._on_cfg)
        self.win.after(300, lambda: self.win.attributes("-topmost", False))
        self.win.focus_force()

    def _build(self, W, H):
        """Строит содержимое под текущий размер окна (вызывается и при изменении размера)."""
        for w_ in list(self.win.winfo_children()):
            w_.destroy()
        self._size = (W, H)
        actions, hotkey = self.actions, self.hotkey
        hh = int(max(70, min(150, H * 0.14)))                     # высота шапки с баннером
        mh_ = int(max(70, min(120, H * 0.10)))                    # высота картинок Онлайн/Офлайн
        foot_h = 54 + 50 + 66 + (mh_ + 75 if "mode" in actions else 0) + 24    # «Настройки», клавиша меню, «Обновить / Закрытие», режим
        ch = int(max(64, min(270, (H - hh - 14 - foot_h - 4 * 10) / 4)))      # кнопки направлений — как можно крупнее
        bw = W - 40
        self.imgs = {}
        self.banner_img = None
        head = tk.Frame(self.win, bg=BG)
        head.pack(fill="x", padx=20, pady=(10, 4))
        try:
            bp = _asset("banner_main.png")                         # та же шапка, что на Android: марка слева + баннер
            if bp:
                bim = Image.open(bp).convert("RGB")
                nw = min(W - 40 - 56, int(hh * 1.0 * bim.width / bim.height))
                self.banner_img = ImageTk.PhotoImage(bim.resize((nw, int(nw * bim.height / bim.width)), Image.LANCZOS))
        except Exception:
            self.banner_img = None
        if self.banner_img is not None:
            tk.Label(head, image=self.banner_img, bg=BG, bd=0).pack(side="left")
        else:
            tk.Label(head, text="SUPER TRANSLATION PANACEA", bg=BG, fg=FG, font=("Segoe UI", 17, "bold")).pack(side="left")
        x = tk.Label(head, text="✕", bg=BG, fg="#ffffff", font=("Segoe UI", 24), cursor="hand2")
        x.pack(side="right", padx=(8, 4))
        x.bind("<Button-1>", lambda e: self.close())
        if "common" in actions:                                    # как на Android: большая фиолетовая кнопка «Настройки»
            PillBtn(self.win, "⚙ Настройки", lambda: self.run_action("common"), "purple", h=46, minw=bw).pack(pady=(2, 6))
        self.btns = {}
        nm = _menu_names()
        keys = {"talk": 0, "video": 1, "subs": 2, "screen": 3}
        for c in CARDS:
            if nm:
                name = (nm[keys[c["key"]]] + ("" if c["ready"] else " · " + nm[4]), c["title"])
            else:
                name = (c["title"], c["sub"] if c["ready"] else c["sub"] + " (в разработке)")
            self.imgs[c["key"]] = (ImageTk.PhotoImage(wide_button(c, name, bw, ch)),
                                   ImageTk.PhotoImage(wide_button(c, name, bw, ch, True)))
            b = tk.Label(self.win, image=self.imgs[c["key"]][0], bg=BG, bd=0, cursor="hand2")
            b.pack(pady=5)
            b.bind("<Enter>", lambda e, k=c["key"], w=b: w.config(image=self.imgs[k][1]))
            b.bind("<Leave>", lambda e, k=c["key"], w=b: w.config(image=self.imgs[k][0]))
            b.bind("<Button-1>", lambda e, k=c["key"]: self.pick(k))
            self.btns[c["key"]] = b
        if "mode" in actions:                                      # Онлайн / Офлайн — картинки, как в меню на Android
            mbox = tk.Frame(self.win, bg=BG)
            mbox.pack(pady=(4, 2))
            tk.Label(mbox, text="Режим перевода (для всех направлений)", bg=BG, fg="#ffd86b", font=("Segoe UI", 11, "bold")).pack()
            mrow = tk.Frame(mbox, bg=BG)
            mrow.pack(pady=4)
            mh = mh_
            self.mode_imgs, self.mode_frames = {}, {}
            for off, fname, cap in ((False, "btn_online.png", "Онлайн — ничего скачивать не нужно"), (True, "btn_offline.png", "Офлайн — работает без интернета")):
                fr = tk.Frame(mrow, bg=BG, padx=4, pady=4, cursor="hand2")
                fr.pack(side="left", padx=10)
                try:
                    im = Image.open(_asset(fname)).convert("RGB")
                    im = im.resize((int(mh * im.width / im.height), mh), Image.LANCZOS)
                    mk = Image.new("L", (im.width * 3, im.height * 3), 0)
                    ImageDraw.Draw(mk).rounded_rectangle((0, 0, im.width * 3 - 1, im.height * 3 - 1), min(im.height, 40) * 3, fill=255)
                    mk = mk.resize(im.size, Image.LANCZOS)
                    im2 = Image.new("RGB", im.size, (11, 21, 48)); im2.paste(im, (0, 0), mk); im = im2
                    act = im.copy()                                # выбранный режим: зелёное скруглённое кольцо
                    ImageDraw.Draw(act).rounded_rectangle((1, 1, im.width - 2, im.height - 2), min(im.height, 40), outline=(46, 204, 113), width=5)
                    self.mode_imgs[off] = (ImageTk.PhotoImage(im), ImageTk.PhotoImage(act))
                    lb = tk.Label(fr, image=self.mode_imgs[off][0], bg=BG, bd=0)
                    fr.lbl = lb
                except Exception:
                    lb = tk.Label(fr, text=cap, bg="#1b2d57", fg=FG, padx=14, pady=24)
                lb.pack()
                cp = tk.Label(fr, text=cap, bg=BG, fg=FG, font=("Segoe UI", 9))
                cp.pack()
                for w_ in (fr, lb, cp):
                    w_.bind("<Button-1>", lambda e, o=off: self.set_mode(o))
                self.mode_frames[off] = fr
            self.paint_mode()
        foot = tk.Frame(self.win, bg=BG)
        foot.pack(pady=(6, 4))
        tk.Label(foot, text="Клавиша вызова меню:", bg=BG, fg=FG, font=("Segoe UI", 10)).pack(side="left", padx=(0, 6))
        self.hk = tk.StringVar(value=hotkey)
        hkm = tk.Menu(self.win, tearoff=0, bg="#1b2d57", fg=FG)
        hb = PillBtn(foot, hotkey + " ▾", lambda: hkm.tk_popup(self.win.winfo_pointerx(), self.win.winfo_pointery()), "blue")
        for k_ in HOTKEYS:
            hkm.add_command(label=k_, command=lambda k=k_: (self.hk.set(k), hb.set_text(k + " ▾"), self._hk_changed(k)))
        hb.pack(side="left")
        self.note = tk.Label(foot, text="", bg=BG, fg="#ffd86b", font=("Segoe UI", 10))
        self.note.pack(side="left", padx=10)
        bot = tk.Frame(self.win, bg=BG)                            # внизу, как на Android: «Обновить» зелёная, «Полное закрытие» красная
        bot.pack(pady=(4, 10))
        half = max(160, (bw - 20) // 2)
        if "update" in actions:
            PillBtn(bot, "⟳ Обновить программу", lambda: self.run_action("update"), "green", h=50, minw=half).pack(side="left", padx=6)
        if "quit" in actions:
            PillBtn(bot, "✖ Полное закрытие", lambda: self.run_action("quit"), "red", h=50, minw=half).pack(side="left", padx=6)

    def _on_cfg(self, e):
        if e.widget is not self.win:
            return
        if self._after:
            try:
                self.win.after_cancel(self._after)
            except Exception:
                pass
        self._after = self.win.after(350, self._settle)

    def _settle(self):
        """После изменения размера/места: перестроить кнопки под новый размер и запомнить окно."""
        self._after = None
        try:
            W, H = self.win.winfo_width(), self.win.winfo_height()
            if abs(W - self._size[0]) > 8 or abs(H - self._size[1]) > 8:
                self._build(W, H)
            self._save_geom()
        except Exception:
            pass

    def _save_geom(self):
        try:
            with open(_geom_path(), "w") as f:
                f.write("%d %d %d %d" % (self.win.winfo_width(), self.win.winfo_height(), self.win.winfo_x(), self.win.winfo_y()))
        except Exception:
            pass

    def paint_mode(self):
        """Выбранный режим обведён зелёной рамкой и помечен «●»."""
        try:
            off = bool(self.actions["is_offline"]())
        except Exception:
            off = False
        for o, fr in self.mode_frames.items():
            try:
                fr.lbl.config(image=self.mode_imgs[o][1 if o == off else 0])
            except Exception:
                fr.config(bg="#2ecc71" if o == off else BG)

    def set_mode(self, off):
        try:
            self.actions["mode"](off)
        finally:
            self.win.after(200, self.paint_mode)

    def _hk_changed(self, name):
        try:
            self.on_hotkey(name)
            self.note.config(text="Клавиша меню: %s" % name)
        except Exception as e:
            self.note.config(text="Не удалось: %s" % e)

    def pick(self, key):
        card = next(c for c in CARDS if c["key"] == key)
        if not card["ready"]:
            self.note.config(text="«%s» — в разработке, появится в одном из следующих обновлений" % card["title"])
            return
        self.close()
        try:
            self.actions[key]()
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("Super Translation", "Не удалось открыть «%s»: %s" % (card["title"], e))

    LAST = [None]                                            # последняя программа, открытая из меню: «Назад» возвращает в неё

    def back(self):
        """«Назад»: вернуться в программу, из которой открыли меню (если её ещё не было — просто закрыть меню)."""
        key = Launcher.LAST[0]
        if key and key in self.actions:
            self.run_action(key)
        else:
            self.close()

    def run_action(self, key):
        if key in ("video", "subs", "talk", "screen"):
            Launcher.LAST[0] = key
        if key in ("diag", "gloss"):                              # меню остаётся открытым, внизу короткое подтверждение
            try:
                self.actions[key]()
                self.note.config(text="Отчёт скопирован — вставьте его в чат (Ctrl+V)" if key == "diag" else "Словарь открыт в блокноте")
            except Exception as e:
                self.note.config(text="Не удалось: %s" % e)
            return
        self.close()
        try:
            self.actions[key]()
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("Super Translation", str(e))

    def is_front(self):
        """Меню сейчас поверх всех окон и в фокусе (иначе F10 должно его показать, а не спрятать)."""
        try:
            import ctypes
            u = ctypes.windll.user32
            root = u.GetAncestor(self.win.winfo_id(), 2)
            return self.win.state() == "normal" and u.GetForegroundWindow() == root
        except Exception:
            return True

    def bring_front(self):
        try:
            self.win.deiconify(); self.win.attributes("-topmost", True); self.win.lift(); self.win.focus_force()
            self.win.after(300, lambda: self.win.attributes("-topmost", False))
        except Exception:
            pass

    def close(self):
        self._save_geom()
        try:
            self.win.destroy()
        except Exception:
            pass
        Launcher.current = None

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False


Launcher.current = None


def show(root, actions, hotkey, on_hotkey):
    cur = Launcher.current
    if cur is not None and cur.alive():
        try:
            cur.bring_front()
            return cur
        except Exception:
            pass
    Launcher.current = Launcher(root, actions, hotkey, on_hotkey)
    return Launcher.current
