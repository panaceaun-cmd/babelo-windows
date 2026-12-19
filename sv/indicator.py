"""Маленький индикатор в углу экрана: показывает, что озвучка включена."""
import ctypes
import tkinter as tk

GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020   # клики проходят сквозь окно
WS_EX_NOACTIVATE = 0x08000000    # окно не забирает фокус у игры
WS_EX_TOOLWINDOW = 0x00000080    # не показывать на панели задач
WS_EX_LAYERED = 0x00080000

CORNERS = {
    "top-left": "Вверху слева",
    "top-right": "Вверху справа",
    "bottom-left": "Внизу слева",
    "bottom-right": "Внизу справа",
}


def _noactivate(w, clickable):
    """Окно поверх игры: не забирает фокус, на панели задач не видно; clickable=False - клики проходят сквозь него."""
    try:
        hwnd = ctypes.windll.user32.GetParent(w.winfo_id()) or w.winfo_id()
        style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        style |= WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW
        if not clickable:
            style |= WS_EX_TRANSPARENT | WS_EX_LAYERED
        ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)   # невидимо для распознавания: меню не будет озвучено
    except Exception:
        pass


class Indicator:
    """Значок в углу экрана: «Озвучка включена», «Перевод включён → язык» и меню режимов озвучки (кликается мышкой)."""
    SIZE_W, MARGIN = 360, 14
    BG, FG, GOLD = "#14281c", "#50c878", "#ffd24a"

    def __init__(self, master):
        self.master = master
        self.win = None
        self.popup = None
        self.modes = []            # [(key, полный текст, короткий текст)]
        self.get_state = lambda: ("", "orig", False)     # -> (строка о переводе, ключ режима, показывать ли меню)
        self.on_pick = lambda key: None
        self.corner = "top-left"
        self._auto = None

    def _create(self):
        w = tk.Toplevel(self.master)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.92)
        w.configure(bg=self.BG, highlightbackground=self.FG, highlightthickness=1)
        self.l1 = tk.Label(w, text="● Озвучка включена", fg=self.FG, bg=self.BG, font=("Segoe UI", 9, "bold"), anchor="w")
        self.l1.pack(fill="x", padx=8, pady=(3, 0))
        self.l2 = tk.Label(w, text="", fg="white", bg=self.BG, font=("Segoe UI", 9), anchor="w")
        self.l2.pack(fill="x", padx=8)
        self.l3 = tk.Label(w, text="", fg=self.GOLD, bg="#1d3a28", font=("Segoe UI", 9, "bold"), anchor="w", cursor="hand2", padx=6, pady=2)
        self.l3.pack(fill="x", padx=6, pady=(2, 4))
        self.l3.bind("<Button-1>", lambda e: self.toggle_menu())
        self.win = w
        w.update_idletasks()
        _noactivate(w, clickable=True)

    def refresh(self):
        if self.win is None:
            return
        trans, key, menu = self.get_state()
        self.l2.config(text=trans)
        if menu:
            short = next((sh for k, _t, sh in self.modes if k == key), "")
            self.l3.config(text="Режимы озвучки ▾  " + short)
            if not self.l3.winfo_ismapped():
                self.l3.pack(fill="x", padx=6, pady=(2, 4))
        else:
            self.l3.pack_forget()
            self.close_menu()
        self.win.update_idletasks()

    def _geometry(self):
        self.win.update_idletasks()
        h = self.win.winfo_reqheight()
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        x = self.MARGIN if "left" in self.corner else sw - self.SIZE_W - self.MARGIN
        y = self.MARGIN if "top" in self.corner else sh - h - self.MARGIN - 40
        self.win.geometry(f"{self.SIZE_W}x{h}+{x}+{y}")
        return x, y, h

    def show(self, corner="top-left"):
        if self.win is None:
            self._create()
        self.corner = corner
        self.refresh()
        self._geometry()
        self.win.deiconify()
        self.win.attributes("-topmost", True)

    # ---- предложение «озвучка не успевает» ----
    def show_offer(self, text, actions):
        if self.win is None:
            return
        self.hide_offer(resize=False)
        f = tk.Frame(self.win, bg="#4a2a14")
        f.pack(fill="x", padx=6, pady=(0, 4))
        tk.Label(f, text=text, fg="#ffb35a", bg="#4a2a14", font=("Segoe UI", 9, "bold"), anchor="w",
                 wraplength=self.SIZE_W - 40, justify="left").pack(fill="x", padx=4, pady=(2, 2))
        for label, cb in actions:
            b = tk.Label(f, text=label, fg=self.GOLD, bg="#7a3f1a", font=("Segoe UI", 9, "bold"), anchor="w",
                         cursor="hand2", padx=6, pady=3)
            b.pack(fill="x", padx=4, pady=1)
            b.bind("<Button-1>", lambda e, cb=cb: cb())
        self.offer = f
        self._geometry()

    def hide_offer(self, resize=True):
        f = getattr(self, "offer", None)
        if f is not None:
            try:
                f.destroy()
            except Exception:
                pass
            self.offer = None
            if resize and self.win is not None:
                self._geometry()

    # ---- меню режимов ----
    def toggle_menu(self):
        if self.popup is not None:
            self.close_menu()
        else:
            self.open_menu()

    def open_menu(self):
        if not self.modes or self.win is None:
            return
        _t, cur, _m = self.get_state()
        x, y, h = self._geometry()
        p = tk.Toplevel(self.master)
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.configure(bg=self.FG, padx=1, pady=1)
        inner = tk.Frame(p, bg=self.BG)
        inner.pack(fill="both", expand=True)
        for k, text, _s in self.modes:
            mark = "✔ " if k == cur else "    "
            lb = tk.Label(inner, text=mark + text, fg=self.GOLD if k == cur else "white", bg=self.BG,
                          font=("Segoe UI", 10, "bold" if k == cur else "normal"), anchor="w", padx=8, pady=4, cursor="hand2")
            lb.pack(fill="x")
            lb.bind("<Enter>", lambda e, w=lb: w.config(bg="#2f6b45"))
            lb.bind("<Leave>", lambda e, w=lb: w.config(bg=self.BG))
            lb.bind("<Button-1>", lambda e, key=k: self._pick(key))
        p.update_idletasks()
        ph = p.winfo_reqheight()
        pw = max(p.winfo_reqwidth(), self.SIZE_W)
        sh = p.winfo_screenheight()
        py = y + h + 2 if "top" in self.corner else y - ph - 2
        py = max(0, min(py, sh - ph))
        px = max(0, min(x, p.winfo_screenwidth() - pw))
        p.geometry(f"{pw}x{ph}+{px}+{py}")
        self.popup = p
        _noactivate(p, clickable=True)
        self._auto = self.master.after(10000, self.close_menu)       # само закрывается через 10 секунд

    def _pick(self, key):
        self.close_menu()
        self.on_pick(key)

    def close_menu(self):
        if self._auto is not None:
            try:
                self.master.after_cancel(self._auto)
            except Exception:
                pass
            self._auto = None
        if self.popup is not None:
            try:
                self.popup.destroy()
            except Exception:
                pass
            self.popup = None

    def hide(self):
        self.close_menu()
        self.hide_offer(resize=False)
        if self.win is not None:
            self.win.withdraw()

    def destroy(self):
        self.close_menu()
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None
