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
    {"key": "screen", "title": "ScreenTranslator", "sub": "Перевод экрана и фото", "img": "card_st.jpg", "ready": False},
]
HOTKEYS = ["F6", "F7", "F8", "F9", "F10", "F11", "F12"]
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


class Launcher:
    """Одно окно меню; повторный вызов show() просто выводит его на передний план."""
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
        sw = self.win.winfo_screenwidth()
        cw = max(300, min(520, (sw - 140) // 2))
        self.imgs = {}
        self.banner_img = None
        try:
            bp = _asset("banner_main.png")
            if bp:
                bw = 2 * cw + 20
                bim = Image.open(bp).convert("RGB")
                bim = bim.resize((bw, int(bw * bim.height / bim.width)), Image.LANCZOS)
                self.banner_img = ImageTk.PhotoImage(bim)
        except Exception:
            self.banner_img = None
        if self.banner_img is not None:
            tk.Label(self.win, image=self.banner_img, bg=BG, bd=0).grid(row=0, column=0, columnspan=2, pady=(10, 0))
        else:
            tk.Label(self.win, text="SUPER TRANSLATION PANACEA", bg=BG, fg=FG, font=("Segoe UI", 17, "bold")).grid(
                row=0, column=0, columnspan=2, pady=(12, 0))
        tk.Label(self.win, text="Выберите направление перевода — все четыре работают на одной общей базе языков, моделей и голосов",
                 bg=BG, fg="#9fb4e6", font=("Segoe UI", 10), wraplength=2 * cw).grid(row=1, column=0, columnspan=2, pady=(0, 8))
        self.btns = {}
        nm = _menu_names()
        keys = {"talk": 0, "video": 1, "subs": 2, "screen": 3}
        for i, c in enumerate(CARDS):
            n, h = _card_image(c, cw), _card_image(c, cw, True)
            self.imgs[c["key"]] = (ImageTk.PhotoImage(n), ImageTk.PhotoImage(h))
            fr = tk.Frame(self.win, bg=BG)
            fr.grid(row=2 + i // 2, column=i % 2, padx=10, pady=6)
            b = tk.Label(fr, image=self.imgs[c["key"]][0], bg=BG, bd=3, relief="flat", cursor="hand2",
                         highlightthickness=2, highlightbackground="#27406e")
            b.pack()
            if nm:
                cap_text = nm[keys[c["key"]]] + ("" if c["ready"] else " · " + nm[4])
            else:
                cap_text = "%s — %s" % (c["title"], c["sub"] if c["ready"] else c["sub"] + " (в разработке)")
            cap = tk.Label(fr, text=cap_text,
                           bg=BG, fg=FG, font=("Segoe UI", 10, "bold"))
            cap.pack(pady=(3, 0))
            b.bind("<Enter>", lambda e, k=c["key"], w=b: (w.config(image=self.imgs[k][1], highlightbackground=ACC)))
            b.bind("<Leave>", lambda e, k=c["key"], w=b: (w.config(image=self.imgs[k][0], highlightbackground="#27406e")))
            b.bind("<Button-1>", lambda e, k=c["key"]: self.pick(k))
            cap.bind("<Button-1>", lambda e, k=c["key"]: self.pick(k))
            self.btns[c["key"]] = b
        foot = tk.Frame(self.win, bg=BG)
        foot.grid(row=4, column=0, columnspan=2, pady=(6, 12))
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
        acts.grid(row=5, column=0, columnspan=2, pady=(0, 12))
        for key, text, col in (("settings", "Настройки", "#27406e"), ("update", "⟳ Обновить программу", "#1f6b3a"), ("restart", "Перезапустить программу", "#7a5a12"),
                               ("quit", "Полное закрытие программы", "#7a1f1f")):
            if key in self.actions:
                tk.Button(acts, text=text, command=lambda k=key: self.run_action(k), bg=col, fg=FG, bd=0, padx=14, pady=6,
                          font=("Segoe UI", 10, "bold"), activebackground="#555", activeforeground=FG).pack(side="left", padx=6)
        self.win.bind("<Escape>", lambda e: self.close())
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, (self.win.winfo_screenheight() - h) // 3)))
        self.win.after(300, lambda: self.win.attributes("-topmost", False))
        self.win.focus_force()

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
