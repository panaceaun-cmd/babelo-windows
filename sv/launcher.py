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
        ImageDraw.Draw(m).rounded_rectangle((0, 0, pw - 1, ph - 1), 14 * S, fill=255)
        bg.paste(pic, (pad, pad), m)
    tx = pad + pw + 22 * S
    title, sub = name
    d = ImageDraw.Draw(bg)
    fs = max(18, min(34, h // 4)) * S
    d.text((tx, H // 2 - int(fs * 0.55)), title, font=_font(fs), fill=(240, 246, 255), anchor="ls")
    d.text((tx, H // 2 + int(fs * 0.15)), sub, font=_font(max(11, fs // 2 // S) * S, False), fill=(150, 178, 232), anchor="lt")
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
    ImageDraw.Draw(m).rounded_rectangle((0, 0, W - 1, H - 1), 22 * S, fill=255)
    out = Image.new("RGB", (W, H), (11, 21, 48))
    out.paste(bg, (0, 0), m)
    ImageDraw.Draw(out).rounded_rectangle((1, 1, W - 2, H - 2), 22 * S, outline=(90, 160, 255) if hover else (50, 80, 140), width=3 * S)
    return out.resize((w, h), Image.LANCZOS)


class Launcher:
    """Одно окно меню; повторный вызов show() просто выводит его на передний план.
    Четыре направления — красивые кнопки на всю ширину окна, сверху вниз."""
    def __init__(self, root, actions, hotkey, on_hotkey):
        self.root, self.actions, self.on_hotkey = root, actions, on_hotkey
        self.win = tk.Toplevel(root)
        self.win.title("Super Translation Panacea")
        self.win.configure(bg=BG)
        self.win.resizable(False, False)
        try:
            self.win.attributes("-topmost", True)
        except Exception:
            pass
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        W = max(480, min(sw - 40, 1700))                          # окно почти на всю ширину экрана
        H = max(560, sh - 110)                                    # и на всю высоту без панели задач
        hh = int(max(70, min(150, H * 0.14)))                     # высота шапки с баннером
        foot_h = 120 + (150 if "mode" in actions else 0)
        ch = int(max(84, min(230, (H - hh - foot_h - 5 * 10) / 4)))
        bw = W - 40
        self.imgs = {}
        self.banner_img = None
        try:
            bp = _asset("banner_main.png")
            if bp:
                bim = Image.open(bp).convert("RGB")
                nw = min(bw, int(hh * bim.width / bim.height))
                bim = bim.resize((nw, int(nw * bim.height / bim.width)), Image.LANCZOS)
                self.banner_img = ImageTk.PhotoImage(bim)
        except Exception:
            self.banner_img = None
        if self.banner_img is not None:
            tk.Label(self.win, image=self.banner_img, bg=BG, bd=0).pack(pady=(8, 2))
        else:
            tk.Label(self.win, text="SUPER TRANSLATION PANACEA", bg=BG, fg=FG, font=("Segoe UI", 17, "bold")).pack(pady=(12, 4))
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
            mh = int(max(80, min(130, H * 0.12)))
            self.mode_imgs, self.mode_frames = {}, {}
            for off, fname, cap in ((False, "btn_online.png", "Онлайн — ничего скачивать не нужно"), (True, "btn_offline.png", "Офлайн — работает без интернета")):
                fr = tk.Frame(mrow, bg=BG, padx=4, pady=4, cursor="hand2")
                fr.pack(side="left", padx=10)
                try:
                    im = Image.open(_asset(fname)).convert("RGB")
                    im = im.resize((int(mh * im.width / im.height), mh), Image.LANCZOS)
                    self.mode_imgs[off] = ImageTk.PhotoImage(im)
                    lb = tk.Label(fr, image=self.mode_imgs[off], bg=BG, bd=0)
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
        om = tk.OptionMenu(foot, self.hk, *HOTKEYS, command=self._hk_changed)
        om.config(bg="#1b2d57", fg=FG, activebackground="#27406e", activeforeground=FG, highlightthickness=0, bd=0, width=4)
        om["menu"].config(bg="#1b2d57", fg=FG)
        om.pack(side="left")
        self.note = tk.Label(foot, text="", bg=BG, fg="#ffd86b", font=("Segoe UI", 10))
        self.note.pack(side="left", padx=10)
        tk.Button(foot, text="Закрыть (Esc)", command=self.close, bg="#27406e", fg=FG, bd=0, padx=12, pady=4,
                  activebackground="#3a5a96", activeforeground=FG).pack(side="left", padx=10)
        acts = tk.Frame(self.win, bg=BG)
        acts.pack(pady=(0, 10))
        for key, text, col in (("settings", "Настройки", "#27406e"), ("update", "⟳ Обновить программу", "#1f6b3a"), ("restart", "Перезапустить программу", "#7a5a12"),
                               ("quit", "Полное закрытие программы", "#7a1f1f")):
            if key in self.actions:
                tk.Button(acts, text=text, command=lambda k=key: self.run_action(k), bg=col, fg=FG, bd=0, padx=14, pady=6,
                          font=("Segoe UI", 10, "bold"), activebackground="#555", activeforeground=FG).pack(side="left", padx=6)
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.update_idletasks()
        w, h = max(self.win.winfo_reqwidth(), W), self.win.winfo_reqheight()
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (sh - h) // 3)))
        self.win.after(300, lambda: self.win.attributes("-topmost", False))
        self.win.focus_force()

    def paint_mode(self):
        """Выбранный режим обведён зелёной рамкой и помечен «●»."""
        try:
            off = bool(self.actions["is_offline"]())
        except Exception:
            off = False
        for o, fr in self.mode_frames.items():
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

    def run_action(self, key):
        self.close()
        try:
            self.actions[key]()
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("Super Translation", str(e))

    def close(self):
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
            cur.win.deiconify(); cur.win.lift(); cur.win.focus_force()
            return cur
        except Exception:
            pass
    Launcher.current = Launcher(root, actions, hotkey, on_hotkey)
    return Launcher.current
