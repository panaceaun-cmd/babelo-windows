        self.entry = ttk.Entry(f)
        self.entry.pack(side="left", fill="x", expand=True, padx=4)
        enable_clipboard(self.entry, root)
        go_addr = lambda: self._safe(lambda: br.go(normalize_url(self.entry.get(), CFG.get("br_search", "google"))))
        self.entry.bind("<Return>", lambda e: go_addr())
        btn("Enter ↵", go_addr, 8)                                   # кнопка справа от адресной строки
        self.star = btn("☆", self.toggle_star)
        menu = tk.Menu(w, tearoff=0, postcommand=lambda: self._fill_menu(menu))
        mb = ttk.Menubutton(f, text="Закладки ▾", menu=menu)
        mb.pack(side="left", padx=1)
        btn("＋", guard(lambda: br.new_tab(CFG.get("br_home", "https://www.google.com"))))
        w.protocol("WM_DELETE_WINDOW", self.dismiss)
        threading.Thread(target=self._poll, daemon=True).start()

    def _safe(self, fn):
        try:
            fn()
        except Exception as e:
            self.app.set_status("Браузер: %s" % e)

    def dismiss(self):
        self.dismissed = True
        if self.win is not None:
            self.win.withdraw()

    def hide(self):
        if self.win is not None:
            self.win.withdraw()

    def toggle_star(self):
        if self.url:
            BOOKMARKS.toggle(self.url, self.win.title().replace("Video Translation — ", ""))
            self._mark()

    def _mark(self):
        try:
            self.star.config(text="★" if BOOKMARKS.has(self.url) else "☆")
        except Exception:
            pass

    def _fill_menu(self, menu):
        menu.delete(0, "end")
        here = self.url
        menu.add_command(label=("Убрать эту страницу из закладок" if BOOKMARKS.has(here) else "Добавить эту страницу в закладки"),
                         command=self.toggle_star)
        menu.add_separator()
        if not BOOKMARKS.items:
            menu.add_command(label="(закладок пока нет)", state="disabled")
        for it in list(BOOKMARKS.items)[:40]:
            menu.add_command(label=it["title"][:60], command=lambda u=it["url"]: self._safe(lambda: self.app.browser.go(u)))

    def update(self, url, title):
        self.url = url
        try:
            self.win.title("Video Translation — %s" % (title or url)[:60])
            if self.win.focus_get() is not self.entry and self.entry.get() != url:
                self.entry.delete(0, "end")
                self.entry.insert(0, url)
            self._mark()
        except Exception:
            pass

    def _poll(self):
        while not self.stop_evt.is_set():
            time.sleep(0.8)
            try:
                if not self.app.browser.alive:
                    continue
                a = self.app.browser.active()
                if a is not None:
                    self.app.ui(self.update, a[1], a[2])
            except Exception as e:
                log("панель браузера: %s" % e)

# ---------------------------------------------------------------- обновление из файлов, скачанных из чата (без GitHub и сборки)
def downloads_dir():
    return os.path.join(os.path.expanduser("~"), "Downloads")

def _version_in(src):
    m = re.search(r'^APP_VERSION = "([^"]+)"', src, re.M)
    return m.group(1) if m else None

_VERSION_CACHE = {}

def read_update_version(path):
    """Версия кода в файле обновления (babelo.py или архив babelo-windows.zip) или None."""
    import zipfile
    try:
        st = os.stat(path)
        key = (path, st.st_mtime, st.st_size)
        if key in _VERSION_CACHE:
            return _VERSION_CACHE[key]
        v = _read_update_version(path)
        _VERSION_CACHE[key] = v
        return v
    except Exception:
        return None

def _read_update_version(path):
    import zipfile
    try:
        if path.lower().endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                name = next((n for n in z.namelist() if n == "babelo.py" or n.endswith("/babelo.py")), None)
                return _version_in(z.read(name).decode("utf-8", "replace")) if name else None
        with open(path, encoding="utf-8", errors="replace") as f:
            return _version_in(f.read())
    except Exception:
        return None

def find_local_update(folder=None):
    """Самый новый файл Video Translation в «Загрузках», версия которого новее запущенной: (версия, путь) или None."""
    import glob
    d = folder or downloads_dir()
    best = None
    for f in glob.glob(os.path.join(d, "babelo-windows*.zip")) + glob.glob(os.path.join(d, "babelo*.py")):
        ver = read_update_version(f)
        if ver and ver > APP_VERSION and (best is None or ver > best[0]):
            best = (ver, f)
    return best

def install_local_update(path):
    """Кладёт код (и расширение) в %LOCALAPPDATA%\\Babelo\\code: при следующем запуске программа стартует уже с ним."""
    import zipfile, shutil
    code = os.path.join(DATA, "code")
    tmp = os.path.join(code, "_new")
    os.makedirs(code, exist_ok=True)
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    root = os.path.realpath(tmp)
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                parts = n.split("/")
                rel = "/".join(parts[1:]) if len(parts) > 1 else n
                if not (rel == "babelo.py" or rel.startswith("extension/")) or n.endswith("/"):
                    continue
                target = os.path.realpath(os.path.join(tmp, *rel.split("/")))
                if not target.startswith(root):
                    raise RuntimeError("небезопасный архив обновления")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(n) as src, open(target, "wb") as dst:
                    dst.write(src.read())
    else:
        shutil.copyfile(path, os.path.join(tmp, "babelo.py"))
    newpy = os.path.join(tmp, "babelo.py")
    with open(newpy, encoding="utf-8") as f:
        src = f.read()
    compile(src, newpy, "exec")                                    # файл должен быть исправным
    ver = _version_in(src)
    if not ver:
        raise RuntimeError("в файле нет версии кода — это не обновление Video Translation")
    if os.path.isdir(os.path.join(tmp, "extension")):
        shutil.rmtree(os.path.join(code, "extension"), ignore_errors=True)
        shutil.copytree(os.path.join(tmp, "extension"), os.path.join(code, "extension"))
    os.replace(newpy, os.path.join(code, "babelo.py"))             # последним: подмена одним действием
    for name in ("starting.flag", "babelo.py.bad"):
        try:
            os.remove(os.path.join(code, name))
        except OSError:
            pass
    shutil.rmtree(tmp, ignore_errors=True)
    return ver

import io, base64
# ---------------------------------------------------------------- оформление: золотая надпись, знак PANACEA UNIVERSAL, кнопки-«таблетки»
BANNER_PNG_B64 = (
    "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"
    "p+5NQHfi1HfKI+P6J0YZ1ef6Lybb0NeH1YYs89w/1cRxX3JrfY2U6ykYLGkL67n6tudP92vVo3K5YwmS8B3JGPuFWGbc1f7VM9i1"
    "Cmnfi478sPmlDChxt4/ovL+NsL2mSSC1s91MoHutrv7qWo/R12sONgp2cak9sJQ++vSX0i4K5vyz5qXVOsmEesqQfMqqLJ+LM5+G"
    "IffelDDGjkvOBPRl2yOrPV7N77g8iptKfvVW/H6Km21zH/q+uKPz3WR/fr0PHpJ5h73Kq7Dvahz2pNMn8WKs5CJvn6rv7PaOI++9"
    "QFY6Jm2MthKtDyc/aksD+/WUdEHbStWU6NSjxVPjj+/U+ElY/m1fqmsm8sj5p91Lj/Eysf8A2bfEoNGBy8P1UBv8znbOrirTEUHx"
    "uMf/ABVenoc7ZOGdNQh53OP/AIqnuCRzA91V6zPdT4/EOtP5Qj2Xs8D6qB6Oh1tiGP8AQFvH/wDs2P8AFW230PdrieKrJbyf/wDJ"
    "M/vqcKnMdoqnXeVH7+1jtWjx/RLbTEaW8D6qGUfoj7U0IwuzW723Fn99DnRF2qLJxY7eQe64s/vqZhePZR1y8c6W3bqqtbd8/wBE"
    "roHdXgfVQtPRB2sJ+bp6Ifzbgx/iq5PRG2r8CdNtn82ayf71TO61zPOgOujkSKBtpOfy+f6J0RvHBvgf/ZQ3b6Jm09A9fS6yfB9o"
    "/wB6sw6LO0VHztKyh5FB+41MRMmSOThHtq75QuKP5NST5uFNDtrpDqD4j0TgdIPyt8/VRCa6Leuc5XpyYnzQD+NbH+bZq2ICp2wz"
    "MAf0JqU0/V+qLahSmtN3KcgfShvoX8M5+FM+47eNQWwqbc07PiKH/XFqR+H40tmPPn+Ev/6T9QpcIqX/AAQsP+r9So2XPY1f4Wd6"
    "yTEkf1Cv3U2ZGlb5alZMKQjHe2R+FSRn9JPV26Qy0w2PzN74mmhdOkXrp3O7IY/SjNq+8VaU0tZLk0Fw6wB/5lSOjcM3sa3scf8A"
    "1XGFXy9wGi2FOJx38Kbt01VenEqBW5766ldtuWr5ClF8WxzPMLtzB/u0y7ntUu8reD9tsawe+2M/gmtBQYRVSP3ugb/u/RR552AW"
    "L7efouSXS43OStW+V03nmJDisq3q6bN1eHlkrsVl49ohpT91Ib99juE5s1tT+azj8a9Gw3CpWgXit3rOVRY43379yZHo7o+ia03Y"
    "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"
    "7v6QBp02LahsAduse47qLFckhSUPP2nqineGDlcdW6Rg9qa6PAcav+qbHqbQ+t0OtW8rEqJanutRPZXx3XEbwUkgjgSk8+yptJiD"
    "WneYQ5w6/rl53TFV0g914LW24jimxs41Wq0XSBIabAbZdTvEqKiUH1VfAmljpUQrk1oyxaptsx+OqLKdtklxj1SW3E9a16w4gbyH"
    "Bz7aya4FoVcIUdy1yLFMuO+2i9W+LlhLwxhEloDA3gchY3TwPOlDaPbbjqrox36ySZrEuaLSia07FXvpdeikO7yD9pCXB3+tXcde"
    "2ZratjbOF7j0Pj6KPhzRHUMaTk7L771B6dcA68pcqUt5f1nVlZ95zSa5dY6eAUVeApJdaUXCQVKHYTQmI8o+qg153LiFRI7+Gxbx"
    "lLG0e8VuOXYk+o37611XCQrgFBIrI3apS/oEVvMadkOKxuk0llPiE5sAUoyU8epCR1Pur5uKPlVAlauSSaeMXRzy8EtmlyLodZxl"
    "v4VbU+yddPm5Q5capYuK5siK+vkg+6tpqzyHPomuuRNDJABU3SzG0ew2Blse6tFS/h892cpVRPtXCz4VxljTchePUUfZSpG0c+5j"
    "LSvdXZo+nI7WPyY91bybW0gYCAPZWkpdh6KP4zdU0+1zzkxcjjaFJAK0/ClNvRzDSOKOPlXTEWxbit1ppSz3JGaUW9IXBxIW96HD"
    "QfpzJTbI9yjn4VanBsJom+/ujtIUJuN1dSfcuexckOmmkngj4VciwpTyR8K7A3pTTLS/9La3trXeiDHelq94SlPxreab2O27jKVq"
    "y8LHY2hmGg/FSqpqqroIzaCGR5/wxPt3OcGs/wCpTo3VLx772t7Xt+QJPkuNJs+6n5mKG7Qt50NsNqdWeSWxvH3Cu3M692ZWvPyV"
    "sphurHJ66y1ySfYeFbKukVebfH6iw6esVnSOXojAb/sgVQVOJ4uf6phLrc3yws8mukKnwwUp/pqxv+lrz57oC5hbNj+v70gOW/Rl"
    "6cbPHrFxi0j9ZzdHxpzQejvrAqHykbHbQeYlXJC1D9FoLNZbpt/15NKlLuUVBPaI4WR7V5pqTNsGvpGUr1dOQD2M7rY/ZArPVQ2r"
    "n0ZBEO1zj4gW8laQfslmr3v7gB5m66hb+jYypIXN1kwO9Fvtbzx9illIpxRdgegoDe/cpepp2OfrxoSfjvEVGuZrzVEoq6/U91cz"
    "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"
)

class Btn(tk.Canvas):
    """Скруглённая кнопка с градиентом и бликом (замена ttk.Button): те же command=, text=, config(text=...), pack/grid."""
    KINDS = {                       # верх, низ, текст, контур
        "blue":   ((70, 140, 255), (10, 70, 190), "#ffffff", (8, 45, 130)),
        "green":  ((90, 215, 70), (25, 135, 25), "#ffffff", (15, 95, 15)),
        "orange": ((255, 190, 60), (230, 100, 0), "#ffffff", (160, 70, 0)),
        "purple": ((175, 110, 255), (95, 40, 190), "#ffffff", (65, 25, 130)),
        "red":    ((255, 100, 95), (190, 20, 30), "#ffffff", (125, 10, 20)),
        "navy":   ((70, 95, 200), (18, 32, 110), "#ffffff", (10, 20, 75)),
        "gold":   ((255, 238, 110), (245, 180, 0), "#4a2a00", (170, 110, 0)),
        "white":  ((255, 255, 255), (214, 230, 248), "#10244a", (140, 180, 230)),
    }
    _cache = {}
    H = 34

    def __init__(self, parent, text="", command=None, kind="white", width=None, **kw):
        try:
            bg = parent.cget("background")
        except Exception:
            try:
                bg = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
            except Exception:
                bg = "#f0f0f0"
        super().__init__(parent, height=self.H, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._text, self._cmd, self._kind, self._minw = text, command, (kind if kind in self.KINDS else "white"), width
        self._state, self._hover, self._press = "normal", False, False
        self._font = ("Segoe UI", 10, "bold")
        self._img = None
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._down)
        self.bind("<ButtonRelease-1>", self._up)
        self._draw()

    def _measure(self):
        try:
            import tkinter.font as tkf
            w = tkf.Font(font=self._font).measure(self._text)
        except Exception:
            w = 8 * len(self._text)
        w += 34
        if self._minw:
            w = max(w, int(self._minw) * 9)
        return max(w, 60)

    @classmethod
    def _pill(cls, kind, state, w, h, hover, press):
        key = (kind, state, w, h, hover, press)
        im = cls._cache.get(key)
        if im is not None:
            return im
        from PIL import Image, ImageDraw, ImageChops, ImageTk
        S = 3
        top, bot, _, edge = cls.KINDS[kind]
        if state == "disabled":
            top, bot, edge = (225, 225, 225), (190, 190, 190), (150, 150, 150)
        if hover and state != "disabled":
            top = tuple(min(255, c + 28) for c in top); bot = tuple(min(255, c + 22) for c in bot)
        if press:
            top, bot = bot, tuple(max(0, c - 25) for c in bot)
        W, Hh = w * S, h * S
        g = Image.new("RGB", (1, Hh))
        for y in range(Hh):
            t = y / (Hh - 1)
            g.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
        g = g.resize((W, Hh))
        mask = Image.new("L", (W, Hh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, Hh - 1], radius=Hh // 2, fill=255)
        img = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
        img.paste(g, (0, 0), mask)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, W - 1, Hh - 1], radius=Hh // 2, outline=edge + (255,), width=S + 1)
        gloss = Image.new("L", (W, Hh), 0)
        ImageDraw.Draw(gloss).rounded_rectangle([S * 3, S * 2, W - S * 3, int(Hh * 0.48)], radius=Hh // 3, fill=70)
        gloss = ImageChops.multiply(gloss, mask)
        white = Image.new("RGBA", (W, Hh), (255, 255, 255, 0)); white.putalpha(gloss)
        img.alpha_composite(white)
        ph = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
        cls._cache[key] = ph
        return ph

    def _draw(self):
        w, h = self._measure(), self.H
        tk.Canvas.configure(self, width=w, height=h)
        self.delete("all")
        try:
            self._img = self._pill(self._kind, self._state, w, h, self._hover, self._press)
            self.create_image(0, 0, image=self._img, anchor="nw")
            col = self.KINDS[self._kind][2] if self._state != "disabled" else "#7a7a7a"
        except Exception:                                       # нет Pillow — простая плоская кнопка
            self.create_rectangle(1, 1, w - 1, h - 1, fill="#e8e8e8", outline="#999")
            col = "#000000"
        self.create_text(w // 2, h // 2 + (1 if self._press else 0), text=self._text, fill=col, font=self._font)

    def _set_hover(self, v):
        self._hover = v
        if not v:
            self._press = False
        self._draw()

    def _down(self, e):
        if self._state != "disabled":
            self._press = True
            self._draw()

    def _up(self, e):
        was = self._press
        self._press = False
        self._draw()
        if was and self._state != "disabled" and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self._cmd:
            self._cmd()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        redraw = False
        if "text" in kw:
            self._text = kw.pop("text"); redraw = True
        if "command" in kw:
            self._cmd = kw.pop("command")
        if "state" in kw:
            self._state = "disabled" if str(kw.pop("state")) == "disabled" else "normal"; redraw = True
        if "kind" in kw:
            k = kw.pop("kind"); self._kind = k if k in self.KINDS else self._kind; redraw = True
        kw.pop("width", None)
        if kw:
            super().configure(**kw)
        if redraw:
            self._draw()
    config = configure

    def cget(self, key):
        return {"text": self._text, "state": self._state}.get(key) or super().cget(key)

    def state(self, spec=None):
        if spec:
            self.configure(state="disabled" if "disabled" in spec else "normal")
        return ()


class BannerBar(tk.Label):
    """Золотая надпись «Video Translation» на красном баннере со знаком PANACEA UNIVERSAL: подгоняется под ширину окна."""
    def __init__(self, parent):
        super().__init__(parent, bd=0, bg="#050515")
        self._src, self._bw, self._job, self._ph = None, 0, None, None
        try:
            from PIL import Image
            self._src = Image.open(io.BytesIO(base64.b64decode("".join(BANNER_PNG_B64)))).convert("RGB")
        except Exception as e:
            log("баннер: %s" % e)
        self.bind("<Configure>", self._on_size)

    def _on_size(self, e):
        if self._src is None or abs(e.width - self._bw) < 3 or e.width < 100:
            return
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(120, lambda: self._render(e.width))

    def _render(self, width):
        try:
            from PIL import Image, ImageTk
            self._bw = width
            h = max(40, int(self._src.height * width / self._src.width))
            im = self._src.resize((width, h), Image.LANCZOS)
            cap = 100                                              # баннер не выше 100 пикселей: остальное место — кнопкам и настройкам
            if h > cap:
                nw = int(self._src.width * cap / self._src.height)
                small = self._src.resize((nw, cap), Image.LANCZOS)
                im = Image.new("RGB", (width, cap))
                pl = (width - nw) // 2
                if pl > 0:                                         # по краям — продолжение крайних столбцов, плавно уходящее в тёмный фон
                    import numpy as _np
                    dark = _np.array([5, 5, 21], dtype=_np.float32)

                    def pad(col, w_, left):
                        a = _np.asarray(small.crop(col).resize((w_, cap)), dtype=_np.float32)
                        k = _np.linspace(0.0, 0.92, w_, dtype=_np.float32)         # 0 у картинки … почти фон у края окна
                        k = (k[::-1] if left else k)[None, :, None] * (-1) + 1.0
                        return Image.fromarray((a * k + dark * (1.0 - k)).clip(0, 255).astype("uint8"))
                    im.paste(pad((0, 0, 1, cap), pl, True), (0, 0))
                    im.paste(pad((nw - 1, 0, nw, cap), width - nw - pl, False), (pl + nw, 0))
                im.paste(small, (max(pl, 0), 0))
            self._ph = ImageTk.PhotoImage(im)
            self.config(image=self._ph)
        except Exception as e:
            log("баннер: %s" % e)


# ---------------------------------------------------------------- цвета и стили окна (по оттенкам баннера)
THEMES = {   # ключ: (название, тёмный: фон, панель, поле, акцент; светлый: фон, панель, поле, акцент)
    "ocean":    ("Океан (как баннер)", ("#0a1236", "#121c52", "#1c2a78", "#ffd400"), ("#e9efff", "#d6e1ff", "#ffffff", "#1f4fd8")),
    "violet":   ("Фиолетовый",         ("#180c36", "#25134f", "#34207a", "#ffd400"), ("#f1eaff", "#e0d4ff", "#ffffff", "#6a2fd0")),
    "emerald":  ("Изумрудный",         ("#07241a", "#0d3626", "#15513a", "#ffd400"), ("#e8f8ef", "#cfeedc", "#ffffff", "#117a46")),
    "crimson":  ("Красный (PANACEA)",  ("#2a0a10", "#3c1018", "#5a1822", "#ffd400"), ("#fdeceb", "#f6d3d0", "#ffffff", "#b3121f")),
    "sunset":   ("Закат",              ("#2b1707", "#3d2209", "#5a3510", "#ffd400"), ("#fff3e4", "#fbe0bb", "#ffffff", "#c25a00")),
    "graphite": ("Графит",             ("#16181d", "#21242b", "#2e323b", "#ffd400"), ("#f0f1f3", "#dfe1e5", "#ffffff", "#2b57c9")),
}
THEME_LIST = [(k, v[0]) for k, v in THEMES.items()]

def theme_palette():
    dark = bool(CFG.get("dark", True))
    t = THEMES.get(CFG.get("theme", "ocean"), THEMES["ocean"])
    bg, panel, field, accent = t[1] if dark else t[2]
    return {"dark": dark, "bg": bg, "panel": panel, "field": field, "accent": accent,
            "warn": "#ffc83d" if dark else "#9a4a00", "fg": "#f4f7ff" if dark else "#101828", "dim": "#b9c6ee" if dark else "#3a4660"}

def _theme_walk(w, pal):
    for c in w.winfo_children():
        try:
            cls = c.winfo_class()
            if cls == "Toplevel":
                continue                                            # субтитры, подсказки, плашка — свои цвета
            if isinstance(c, BannerBar):
                continue
            if isinstance(c, Btn):
                c.config(bg=pal["bg"])
            elif cls in ("Frame", "Canvas"):
                c.config(bg=pal["bg"])
            elif cls == "Label":
                c.config(bg=pal["bg"], fg=pal["warn"] if getattr(c, "_warn", False) else pal["fg"])
            elif cls == "Scale":
                c.config(bg=pal["bg"], fg=pal["fg"], troughcolor=pal["panel"], activebackground=pal["accent"], highlightthickness=0)
            elif cls in ("Checkbutton", "Radiobutton"):
                c.config(bg=pal["bg"], fg=pal["fg"], selectcolor=pal["field"], activebackground=pal["bg"], activeforeground=pal["fg"])
        except Exception:
            pass
        _theme_walk(c, pal)

def apply_theme(root):
    """Цвета всего окна: фон, текст, поля, списки, ползунки. Вызывается при запуске и при любом изменении оформления."""
    pal = theme_palette()
    bg, panel, field, accent, fg = pal["bg"], pal["panel"], pal["field"], pal["accent"], pal["fg"]

    def S(fn, *args, **kw):                                     # одна неудачная настройка не ломает остальные
        try:
            fn(*args, **kw)
        except Exception as e:
            log("оформление: %s" % e)
    st = ttk.Style(root)
    S(st.theme_use, "clam")
    S(st.configure, ".", background=bg, foreground=fg, bordercolor=panel, lightcolor=panel, darkcolor=panel, focuscolor=bg)
    S(st.configure, "TFrame", background=bg)
    S(st.configure, "TLabel", background=bg, foreground=fg)
    S(st.configure, "TCheckbutton", background=bg, foreground=fg, indicatorbackground=field, indicatorforeground=accent)
    S(st.map, "TCheckbutton", background=[("active", bg)], foreground=[("active", fg)],
      indicatorbackground=[("selected", accent), ("!selected", field)])
    S(st.configure, "TEntry", fieldbackground=field, foreground=fg, insertcolor=fg)
    S(st.configure, "TCombobox", fieldbackground=field, background=panel, foreground=fg, arrowcolor=fg,
      selectbackground=field, selectforeground=fg, insertcolor=fg)
    S(st.map, "TCombobox", fieldbackground=[("readonly", field)], foreground=[("readonly", fg)],
      selectbackground=[("readonly", field)], selectforeground=[("readonly", fg)])
    S(st.configure, "TScrollbar", background=panel, troughcolor=bg, arrowcolor=fg, bordercolor=bg)
    S(st.configure, "TScale", background=bg, troughcolor=panel)
    S(st.configure, "TProgressbar", background=accent, troughcolor=panel, bordercolor=panel)
    S(st.configure, "TButton", background=panel, foreground=fg)
    for opt, val in (("*TCombobox*Listbox.background", field), ("*TCombobox*Listbox.foreground", fg),
                     ("*TCombobox*Listbox.selectBackground", accent), ("*TCombobox*Listbox.selectForeground", "#000000"),
                     ("*Frame.background", bg), ("*Label.background", bg), ("*Label.foreground", fg)):
        S(root.option_add, opt, val)
    S(root.configure, bg=bg)
    S(_theme_walk, root, pal)


class Flow(ttk.Frame):
    """Ряд кнопок, который переносится на следующую строку, если окно стало уже: кнопки всегда видны целиком."""
    def __init__(self, parent):
        super().__init__(parent)
        self._fw = -1
        self.bind("<Configure>", self._on_cfg)

    def _on_cfg(self, e):
        if e.width != self._fw:
            self._fw = e.width
            self.after_idle(self.reflow)

    def reflow(self):
        """Расставляет кнопки по строкам через place(): у grid ширина столбца общая для всех строк, и кнопки уезжали за край."""
        try:
            width = self.winfo_width()
            if width <= 20:
                return                                              # окно ещё не показано: расставим, когда получит размер
            kids = self.winfo_children()
            for k in kids:
                k.pack_forget()
                k.grid_forget()
            x = y = row_h = 0
            for k in kids:
                rw, rh = k.winfo_reqwidth() + 4, k.winfo_reqheight() + 4
                if x > 0 and x + rw > width:
                    y += row_h
                    x = row_h = 0
                k.place(x=x + 2, y=y + 2)
                x += rw
                row_h = max(row_h, rh)
            self.configure(height=y + row_h)
        except tk.TclError:
            pass


# ---------------------------------------------------------------- программа
class App:
    def __init__(self):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        global APP_REF
        APP_REF = self
        self.autostart_launch = "--autostart" in sys.argv                    # запуск вместе с Windows: сразу в трей
        self.root = tk.Tk()
        for cls in ("TCombobox", "TSpinbox", "TScale", "Scale", "Spinbox"):   # колесо мыши при прокрутке меню меняло выпадающие списки
            try:
                self.root.unbind_class(cls, "<MouseWheel>")
            except Exception:
                pass
        self.root.title("Video Translation — сборка %d" % APP_BUILD)
        if self.autostart_launch:
            self.root.withdraw()
        sh = self.root.winfo_screenheight()
        restore_geom("main", self.root, "780x%d" % min(980, sh - 90))        # там же и того же размера, как было закрыто
        track_geom("main", self.root)
        self.events = queue.Queue()
        self.engine = None
        self.last_f10 = 0.0
        self.release_job = None
        self.muter = Muter()
        self.muter.recover()
        self.master = MasterMute()
        self.master.recover()
        self.media = MediaCtl()
        self.subs = Subtitles(self.root)
        self.banner = Banner(self.root)
        self.menu = Menu(self)
        self.hk_tid = None
        self.filesess = None
        self.starting = False
        self.views = []
        self.voice_thread = None
        self.voice_cancel = threading.Event()
        self._switch_seen = None
        self._auto_key = None
        self._speed_win = None
        self.pending_local = None
        self._ext_busy = False
        self._ext_wait = None
        self._force_pin = None
        self._model_win = None
        self._model_hint = 0.0
        self.browser = BuiltinBrowser(self)
        try:
            st = ttk.Style(self.root)
            st.configure("D.TLabel", background=BG, foreground="white")
            st.configure("D.TFrame", background=BG)
            st.configure("D.TCheckbutton", background=BG, foreground="white")
        except Exception:
            pass
        try:
            install_extension_files()
        except Exception as e:
            log("расширение: %s" % e)
        self.server = LocalServer()
        self.server.start()
        self.hidden_note = False
        self.log_shown = 0
        self.dl_cancel = threading.Event()
        self.dl_thread = None
        self.pending_update = None
        self.refresh_controls = lambda: None
        apply_theme(self.root)
        self._build_main()
        apply_theme(self.root)
        self.refresh_models_state()
        self.root.after(1000, self._tick)
        self.root.after(4000, lambda: self.check_updates(True))
        self.root.after(6 * 3600 * 1000, self._auto_update_tick)      # тихая проверка обновлений при запуске
        self.root.after(1500, self._bridge_watch)
        self.root.after(6000, self._local_scan)
        if os.environ.get("BABELO_OVERLAY") == "1":
            self.root.after(20000, self._overlay_ok)
        self.bar = BrowserBar(self)
        self.root.after(700, self._bar_watch)
        try:                                                                  # значок окна и автозапуск
            import io, base64
            png = io.BytesIO()
            icon_image(64).save(png, "PNG")
            self.root.iconphoto(True, tk.PhotoImage(data=base64.b64encode(png.getvalue())))
        except Exception as e:
            log("значок окна: %s" % e)
        self.tray = start_tray(self)
        try:
            set_autostart(bool(CFG.get("autostart", True)))
        except Exception as e:
            log("автозапуск: %s" % e)
        if not CFG.get("shortcuts_done") and getattr(sys, "frozen", False):
            self.root.after(5000, self.make_shortcuts)
        if self.autostart_launch:
            self.hidden_note = True
        if CFG.get("br_adblock", True):
            threading.Thread(target=ADBLOCK.load, daemon=True).start()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_main)
        threading.Thread(target=self._hotkey, daemon=True).start()
        self.root.after(50, self._poll)

    # --- безопасный вызов из любых потоков
    def ui(self, fn, *args):
        self.events.put((fn,) + args)

    def _poll(self):
        try:
            while True:
                item = self.events.get_nowait()
                try:
                    item[0](*item[1:])
                except Exception:
                    log(traceback.format_exc())
        except queue.Empty:
            pass
        with _log_lock:
            new = LOG_TOTAL[0] - self.log_shown
            fresh = LOG_LINES[-new:] if new > 0 else []
            self.log_shown = LOG_TOTAL[0]
        if fresh:
            self.logbox.config(state="normal")
            for line in fresh:
                self.logbox.insert("end", line + "\n")
            self.logbox.see("end")
            self.logbox.config(state="disabled")
        self.root.after(50, self._poll)

    # --- F10
    def _hotkey(self):
        u = ctypes.windll.user32
        msg = wintypes.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)          # создаёт очередь сообщений потока
        self.hk_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        if not u.RegisterHotKey(None, 1, 0x4000, 0x79):          # MOD_NOREPEAT, VK_F10
            self.ui(self.set_status, "Клавиша F10 занята другой программой. Закройте её и запустите Video Translation заново.")
            return
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:                             # WM_HOTKEY
                self.ui(self.on_f10 if msg.wParam == 1 else self.on_esc)
            elif msg.message == 0x8001:                           # включить Esc (пока идёт перевод)
                u.RegisterHotKey(None, 2, 0x4000, 0x1B)
            elif msg.message == 0x8002:                           # вернуть Esc другим программам
                u.UnregisterHotKey(None, 2)

    def esc_hotkey(self, on):
        if self.hk_tid:
            ctypes.windll.user32.PostThreadMessageW(self.hk_tid, 0x8001 if on else 0x8002, 0, 0)

    def on_esc(self):
        if self.engine is not None or self.filesess is not None:
            self.stop()

    def banner_idle(self):
        self.banner.status(None)                                  # подсказка остаётся, строка состояния очищается

    def on_f10(self):
        now = time.time()
        quick = now - self.last_f10 < 0.45
        self.last_f10 = now
        if quick:                                                 # двойное F10: полный перезапуск программы
            self.restart_program()
        elif foreground_external_browser(self.browser.profile, self.browser.proc.pid if self.browser.proc else None):
            threading.Thread(target=self.external_flow, daemon=True).start()          # F10 в обычном браузере: перевести это видео
        elif self.engine is None and self.filesess is None and not self.starting:
            self.start()
        else:
            self.menu.toggle()

    def pause_external(self):
        """Видео в обычном браузере на паузу: через расширение (точно) и через Windows (без расширения)."""
        for tid in BRIDGE.external_tabs():
            BRIDGE.send("pause", None, {"tab": tid})
        try:
            self.media.pause_system()
        except Exception as e:
            log("пауза: %s" % e)

    def external_flow(self):
        """1) пауза, 2) ссылка на видео, 3) открыть во встроенном окне и включить перевод в выбранном режиме."""
        if self._ext_busy:
            return
        self._ext_busy = True
        try:
            self.ui(self.set_status, "Беру видео из браузера: ставлю на паузу и копирую ссылку…")
            self.pause_external()
            url = ""
            for tid in BRIDGE.external_tabs():                          # расширение знает адрес страницы точно
                url = BRIDGE.tab_state(tid).get("url") or ""
                if url:
                    break
            if not url:
                url = copy_browser_url()
            self.pause_external()                                       # пауза должна удержаться
            if url and not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) and " " not in url and "." in url:
                url = "https://" + url
            if not re.match(r"^https?://", url or ""):
                self.ui(self.set_status, "Не удалось получить ссылку на видео. Откройте страницу с видео в браузере и нажмите F10 снова.")
                return
            self.ui(self.open_external_video, url)
        except Exception as e:
            log(traceback.format_exc())
            self.ui(self.set_status, "Перевод видео из браузера: %s" % e)
        finally:
            self._ext_busy = False

    def open_external_video(self, url):
        log("F10 в браузере: открываю во встроенном окне %s" % url)
        self.stop()                                                     # прежний перевод и прежнее видео — прекратить
        for tid in BRIDGE.builtin_tabs():
            BRIDGE.send("pause", None, {"tab": tid})
        self.set_status("Открываю видео во встроенном окне Video Translation…")
        self._ext_wait = {"until": time.time() + 90, "key": video_key(url), "t0": time.time(),
                          "old": {t: BRIDGE.tab_state(t).get("vkey") for t in BRIDGE.builtin_tabs()}}
        try:
            if self.browser.alive and self.browser._page() is not None:
                self.browser.go(url)                                    # та же вкладка: старые видео не копятся
            else:
                self.browser.open(url)
            if self.browser.proc is not None:
                self.root.after(1500, lambda: focus_window_of(self.browser.proc.pid))
        except Exception as e:
            self._ext_wait = None
            self.set_status("Встроенный браузер: %s" % e)
            log(traceback.format_exc())

    def _ext_wait_tick(self):
        """Ждём, пока видео загрузится во встроенном окне, и сразу включаем перевод (видео на паузе)."""
        w = self._ext_wait
        if not w:
            return
        if time.time() > w["until"]:
            self._ext_wait = None
            self.set_status("Видео не загрузилось во встроенном окне. Нажмите F10 в браузере ещё раз.")
            return
        for tid in BRIDGE.builtin_tabs():
            vk = BRIDGE.tab_state(tid).get("vkey")
            if vk == w["key"] or (vk and vk != w["old"].get(tid) and time.time() - w["t0"] > 4):
                BRIDGE.send("pause", None, {"tab": tid})               # видео ждёт, пока подготовится перевод
                self._ext_wait = None
                self._force_pin = tid
                self.stop()
                self.start()                                            # в режиме, выбранном в меню
                return

    def remember_all_geometry(self):
        """Перед закрытием, перезапуском и обновлением: положение всех окон программы."""
        try:
            remember_geom("main", self.root)
            if self.filesess is not None and hasattr(self.filesess, "win"):
                remember_geom("player", self.filesess.win)
            if getattr(self, "bar", None) is not None and self.bar.win is not None:
                remember_geom("bar", self.bar.win)
            self.browser.remember_window()
        except Exception as e:
            log("положение окон: %s" % e)

    def show_speed_help(self, auto=False):
        """Окно «Не успевает озвучивать»: ускорить озвучку ползунком или приостанавливать видео."""
        if self._speed_win is not None:
            try:
                self._speed_win.lift()
                self._speed_win.focus_force()
                return
            except Exception:
                self._speed_win = None
        w = tk.Toplevel(self.root)
        self._speed_win = w
        w.title("Не успевает озвучивать")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        head = "Голос не успевает договаривать фразы." if auto else "Если голос не успевает договаривать фразы:"
        ttk.Label(w, text=head + "\nФразы не обрываются: следующая ждёт, пока предыдущая договорит. Чтобы не отставать, выберите:\n"
                          "•  ускорьте озвучку ползунком ниже, или\n•  поставьте галочку «Приостанавливать видео»: видео будет ждать голос.",
                  wraplength=440, justify="left").pack(padx=14, pady=(12, 4))
        add_slider(w, False, "Скорость озвучки, %", 60, 220, "speed")
        v1 = tk.BooleanVar(value=bool(CFG.get("pause_speech")))
        v2 = tk.BooleanVar(value=bool(CFG.get("speed_hint", True)))

        def apply():
            CFG["pause_speech"] = bool(v1.get())
            CFG["speed_hint"] = bool(v2.get())
            save_settings()
            self.sync_ui()

        def close():
            self._speed_win = None
            try:
                w.destroy()
            except Exception:
                pass
        ttk.Checkbutton(w, text="Приостанавливать видео, пока фраза не договорит", variable=v1, command=apply).pack(anchor="w", padx=14, pady=(8, 0))
        ttk.Checkbutton(w, text="Показывать это окно, когда голос не успевает", variable=v2, command=apply).pack(anchor="w", padx=14)
        Btn(w, kind="green", text="Готово", command=close).pack(pady=10)
        w.protocol("WM_DELETE_WINDOW", close)
        try:
            w.update_idletasks()
            w.geometry("+%d+%d" % (w.winfo_screenwidth() - w.winfo_width() - 40, w.winfo_screenheight() - w.winfo_height() - 100))
        except Exception:
            pass

    def show_model_help(self, auto=False):
        """Окно «Не успевает распознавать»: выбрать другую модель распознавания (само ничего не меняется)."""
        now = time.time()
        if auto and now - self._model_hint < 300:
            return
        self._model_hint = now
        if self._model_win is not None:
            try:
                self._model_win.lift()
                return
            except Exception:
                self._model_win = None
        w = tk.Toplevel(self.root)
        self._model_win = w
        w.title("Не успевает распознавать")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        ttk.Label(w, text=("Выбранная модель распознавания не успевает за речью.\n" if auto else "Если распознавание не успевает за речью:\n") +
                          "Перевод ничего не пропускает: видео ждёт, пока отрезок будет готов. Чтобы шло быстрее, выберите модель полегче\n"
                          "(tiny — самая быстрая, small — хороший баланс, medium, large-v3-turbo и large-v3 точнее, но медленнее). Настройки сами не меняются.",
                  wraplength=460, justify="left").pack(padx=14, pady=(12, 6))
        hints = {"tiny": "tiny — самая быстрая, неточная", "base": "base — быстрая", "small": "small — хороший баланс",
                 "medium": "medium — точнее, медленнее", "large-v3-turbo": "large-v3-turbo — почти как large-v3, но заметно быстрее", "large-v3": "large-v3 — самая точная, очень медленная на процессоре"}
        cb = ttk.Combobox(w, state="readonly", values=[hints[x] for x in WHISPER_SIZES], width=52)
        cb.set(hints.get(CFG["whisper"], CFG["whisper"]))
        cb.pack(padx=14, pady=4)

        def apply():
            size = WHISPER_SIZES[[hints[x] for x in WHISPER_SIZES].index(cb.get())]
            if size != CFG["whisper"]:
                CFG["whisper"] = size
                save_settings()
                for v in list(self.views):
                    try:
                        v.v_whisper.set(size)
                    except Exception:
                        pass
                self.refresh_models_state()
                if not HUB.whisper_ready(size):
                    self.download(whisper=True)
                self.set_status("Модель распознавания: %s. Перезапустите перевод (двойное F10 или Esc и F10)." % size)
            close()

        def close():
            self._model_win = None
            try:
                w.destroy()
            except Exception:
                pass
        row = ttk.Frame(w)
        row.pack(pady=10)
        Btn(row, kind="green", text="Выбрать эту модель", command=apply).pack(side="left", padx=4)
        Btn(row, text="Оставить как есть", command=close).pack(side="left", padx=4)
        w.protocol("WM_DELETE_WINDOW", close)
        try:
            w.update_idletasks()
            w.geometry("+%d+%d" % (w.winfo_screenwidth() - w.winfo_width() - 40, w.winfo_screenheight() - w.winfo_height() - 100))
        except Exception:
            pass

    def toggle_translation(self):
        if self.engine is not None or self.filesess is not None or self.starting:
            self.stop()
        else:
            self.start()

    def toggle_autostart(self):
        CFG["autostart"] = not CFG.get("autostart", True)
        save_settings()
        try:
            set_autostart(bool(CFG["autostart"]))
            self.set_status("Автозапуск с Windows %s." % ("включён" if CFG["autostart"] else "выключен"))
        except Exception as e:
            self.set_status("Автозапуск: %s" % e)
        self.sync_ui()

    def make_shortcuts(self):
        def run():
            try:
                ok = create_shortcuts()
                CFG["shortcuts_done"] = True
                save_settings()
                self.ui(self.set_status, "Ярлыки Video Translation созданы: рабочий стол и меню «Пуск». Чтобы закрепить на панели задач: "
                                         "правая кнопка на значке Video Translation внизу экрана → «Закрепить на панели задач»." if ok else
                                         "Ярлыки создаются только в собранной программе (Babelo.exe).")
            except Exception as e:
                self.ui(self.set_status, "Ярлыки не созданы: %s" % e)
                log(traceback.format_exc())
        threading.Thread(target=run, daemon=True).start()

    def _bar_watch(self):
        try:
            want = bool(CFG.get("br_bar2", False)) and self.browser.alive
            if want and not self.bar.dismissed:
                self.bar.show()
            elif not want:
                self.bar.hide()
                if not self.browser.alive:
                    self.bar.dismissed = False
        except Exception as e:
            log("панель браузера: %s" % e)
        self.root.after(700, self._bar_watch)

    def restart_program(self):
        """Принудительно закрывает программу целиком (перевод, голос, звук, фоновые процессы) и запускает её заново."""
        log("двойное F10: полный перезапуск программы")
        self.remember_all_geometry()
        save_settings()
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            self.stop()
            self.muter.restore()
            self.master.set(False)
            self.subs.hide()
            self.browser.close()
            NEURAL.close()
        except Exception as e:
            log("перезапуск: %s" % e)
        try:
            q = lambda x: x.replace("'", "''")
            if getattr(sys, "frozen", False):
                cmd = "Start-Process -FilePath '%s' -WorkingDirectory '%s'" % (q(sys.executable), q(os.path.dirname(sys.executable)))
            else:
                cmd = "Start-Process -FilePath '%s' -ArgumentList '\"%s\"'" % (q(sys.executable), q(os.path.abspath(__file__)))
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                              "Start-Sleep -Milliseconds 2500; " + cmd], creationflags=0x08000000, close_fds=True)
        except Exception as e:
            log("не удалось запустить заново: %s" % e)
        self.root.after(300, lambda: os._exit(0))

    def restart_session(self, why):
        """Открыто другое видео или другая вкладка: перевод полностью перезапускается для нового видео."""
        log("перезапуск перевода: %s" % why)
        self.stop()
        self.set_status("%s — перевод запускается заново…" % why)
        self.root.after(900, self.start)

    def _bridge_watch(self):
        try:
            self._ext_wait_tick()
            active = (self.engine is not None or isinstance(self.filesess, CaptionSession)) and not self.starting
            if (CFG.get("br_auto") and self.browser.alive and self.engine is None and self.filesess is None
                    and not self.starting):
                key = BRIDGE.playing_tab("bi-")                       # во встроенном браузере заиграло видео
                if key and key != self._auto_key:
                    self._auto_key = key
                    log("встроенный браузер: видео заиграло — включаю перевод")
                    self.start()
            cand = BRIDGE.switch_candidate() if active else None
            now = time.time()
            if cand is None:
                self._switch_seen = None
            elif self._switch_seen is None or self._switch_seen[0] != cand:
                self._switch_seen = (cand, now)
            elif now - self._switch_seen[1] >= 1.2:               # устойчиво, не мигание
                self._switch_seen = None
                self.restart_session("Открыто другое видео" if cand[0] == "tab" else "Переключено видео в этой вкладке")
        except Exception as e:
            log("наблюдение за вкладками: %s" % e)
        self.root.after(500, self._bridge_watch)

    def on_mode_changed(self):
        if CFG["mode"] != "live" and not self.media.available():
            self.subs.flash("Для этого режима нужен плеер Windows с управлением (YouTube в Chrome или Edge). "
                            "Сейчас такой плеер не найден — включите видео.", 6000)

    def sync_ui(self):
        for v in list(self.views):
            try:
                v.refresh_controls()
            except Exception:
                pass

    def start(self):
        if self.engine is not None or self.filesess is not None:
            return
        if CFG.get("mode_fallback_from"):                         # прошлый раз режим временно откатился — пробуем выбранный снова
            CFG["mode"] = CFG.pop("mode_fallback_from")
            self.sync_ui()
        self.ensure_voice_async()
        BRIDGE.pin_best(self._force_pin)                          # переводим то видео, которое играет сейчас
        self._force_pin = None
        if not self.models_ok(CFG.get("text_src", "auto") != "sound" and BRIDGE.fresh()):
            return
        self.hide_main_quiet()                                    # F10 №1: идёт перевод, окно убрано; F10 №2 — покажет, №3 — уберёт
        if self.release_job:
            self.root.after_cancel(self.release_job)
            self.release_job = None
        if self.starting:
            return
        want = CFG.get("text_src", "auto")
        if want != "sound" and BRIDGE.fresh():                    # браузер подключён: сначала ищем субтитры видео
            self.starting = True
            self.banner.on(HINT)
            self.banner.status("Ищу субтитры видео…")
            if CFG.get("esc_stops"):
                self.esc_hotkey(True)
            self.set_status("Ищу субтитры видео в браузере…")
            threading.Thread(target=self._find_captions, args=(want,), daemon=True).start()
            return
        if want == "captions":
            self.set_status("Для перевода по субтитрам работает во встроенном окне Video Translation: откройте видео в нём (F10 на странице видео в обычном браузере откроет его там).")
            return
        self.start_engine()

    def _find_captions(self, want):
        lang = None if CFG["source"] == "auto" else CFG["source"]
        vkey = BRIDGE.pinned_vkey
        got = self.browser.captured(vkey, lang) if self.browser.alive else None
        res = None
        if got is None:
            res = BRIDGE.request("captions", {"lang": lang}, 15.0)
            if not (isinstance(res, dict) and res.get("cues")) and self.browser.alive:
                for _ in range(20):                                # плеер сам загрузил субтитры — берём их из сети
                    got = self.browser.captured(vkey, lang)
                    if got:
                        break
                    time.sleep(0.25)
        if got is not None and not (isinstance(res, dict) and res.get("cues")):
            res = {"ok": True, "lang": got["lang"], "cues": got["cues"], "kind": got["kind"]}
        self.ui(self._captions_ready, want, res)

    def _captions_ready(self, want, res):
        self.starting = False
        if self.engine is not None or self.filesess is not None:
            return
        cues = res.get("cues") if isinstance(res, dict) else None
        why = (res.get("error") if isinstance(res, dict) else None) or "расширение не ответило"
        if cues:
            try:
                self.filesess = CaptionSession(self, cues, res.get("lang") or "en")
                eta = self.filesess.eta_text(None)
                self.set_status("Идёт перевод — это займёт %s. Готовность в процентах — вверху экрана." % eta)
                self.subs.flash("Идёт перевод. Это займёт %s. Видео начнётся, когда будет готов первый отрезок." % eta, 9000)
                return
            except Exception as e:
                why = str(e)
                log(traceback.format_exc())
        if want == "captions":
            self.banner.hide()
            self.esc_hotkey(False)
            self.set_status("Субтитры не найдены: %s" % why)
            return
        self.set_status("Субтитров нет (%s) — перевожу по звуку." % why)
        if not self.models_ok(False):                                # для звука нужна модель распознавания
            return
        self.start_engine()

    def models_ok(self, captions_only):
        """Нужные модели на месте? Если нет — скачиваем ВЫБРАННЫЕ (настройки не меняем) и включаем перевод после загрузки.
        Для перевода по субтитрам модель распознавания не нужна."""
        need_w = not captions_only and not HUB.whisper_ready(CFG["whisper"])
        need_t = not HUB.translator_ready()
        if not (need_w or need_t):
            return True
        if self.dl_thread is not None and self.dl_thread.is_alive():
            self.set_status("Модели ещё загружаются — перевод включится сам.")
            return False
        what = " и ".join(x for x in (("модель распознавания «%s»" % CFG["whisper"]) if need_w else "",
                                      "модель перевода" if need_t else "") if x)
        self.set_status("Нужно скачать: %s. Скачиваю сама, потом перевод включится." % what)
        self.subs.flash("Скачиваю: %s. Прогресс — в окне Video Translation (F10)" % what, 8000)
        self.download(whisper=need_w, then_start=True)
        return False

    def start_engine(self):
        self.engine = Engine(self)
        self.engine.start()
        self.set_status("Перевод включён. F10 — показать/убрать окно, Esc — выключить, F10 два раза подряд — перезапуск программы.")
        self.banner.on(HINT)                                      # видна всё время, пока идёт перевод
        if CFG.get("esc_stops"):
            self.esc_hotkey(True)
        self.on_mode_changed()

    def install_extension(self):
        """Расширение нельзя поставить в Chrome/Edge без участия пользователя: готовим папку и ведём по шагам."""
        install_extension_files()
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(EXT_DIR)
            self.root.update()
        except Exception:
            pass
        chrome = messagebox.askyesno("Расширение для браузера",
                                     "Папка расширения скопирована в буфер обмена:\n%s\n\nОткрыть страницу расширений в Google Chrome?\n"
                                     "(Нет — открыть в Microsoft Edge)" % EXT_DIR)
        url, exe = ("chrome://extensions", "chrome") if chrome else ("edge://extensions", "msedge")
        try:
            subprocess.Popen(["cmd", "/c", "start", "", exe, url], creationflags=0x08000000)
        except Exception as e:
            self.set_status("Не удалось открыть браузер: %s. Откройте %s вручную." % (e, url))
        messagebox.showinfo("Установка расширения (один раз)",
                            "1. Включите «Режим разработчика» (Chrome: справа вверху, Edge: слева внизу).\n"
                            "2. Нажмите «Загрузить распакованное расширение».\n"
                            "3. В окне выбора папки нажмите Ctrl+V (путь уже в буфере обмена), потом Enter и «Выбор папки».\n"
                            "4. Обновите вкладку с видео (F5).\n\n"
                            "Дальше расширение обновляется само вместе с программой.")

    def _maybe_prompt_ext(self):
        if self.autostart_launch or BRIDGE.fresh() or CFG.get("ext_prompted") or self.root.state() == "withdrawn":
            return
        CFG["ext_prompted"] = True
        save_settings()
        if messagebox.askyesno("Video Translation", "Установить расширение для браузера?\nОно нужно, чтобы переводить видео онлайн по субтитрам "
                                         "(без повторов) и перематывать его. Сделать это сейчас?"):
            self.install_extension()

    def stop(self):
        self.starting = False
        self._auto_key = BRIDGE.playing_tab("bi-") or self._auto_key      # видео играет дальше — само не включать
        BRIDGE.unpin()
        had_engine = self.engine is not None
        if self.engine is not None:
            self.engine.stop()
            self.engine = None
        fs, self.filesess = self.filesess, None
        if fs is not None:
            fs.close()
        self.muter.restore()
        self.master.set(False)
        self.esc_hotkey(False)
        self.menu.hide()
        self.subs.hide()
        self.banner.hide()
        try:
            if had_engine:
                self.media.play()                                 # не оставляем видео на паузе
        except Exception:
            pass
        self.set_status("Перевод выключен. F10 — включить.")
        self.release_job = self.root.after(180000, HUB.release)    # освободить память через 3 минуты

    def fail(self, where, exc):
        log("ОШИБКА (%s): %s" % (where, exc))
        log(traceback.format_exc())
        self.ui(self._fail_ui, where, exc)

    def _fail_ui(self, where, exc):
        self.stop()
        self.set_status("Остановлено: %s — %s" % (where, exc))
        self.subs.flash("Video Translation остановлен: %s" % str(exc)[:90], 6000)

    def full_close(self):
        try:
            self.stop()
            self.muter.restore()
            self.master.set(False)
            self.subs.hide()
            self.remember_all_geometry()
            self.browser.close()
            NEURAL.close()
            save_settings()
            try:
                self.tray.stop()
            except Exception:
                pass
            self.root.destroy()
        finally:
            os._exit(0)

    # --- главное окно
    def hide_main(self):
        remember_geom("main", self.root)
        self.root.withdraw()
        if not self.hidden_note:
            self.hidden_note = True
            messagebox.showinfo("Video Translation", "Video Translation продолжает работать в фоне: значок возле часов (если не виден — стрелка ^ рядом с часами).\n"
                                          "Левая кнопка по значку — открыть окно, правая — меню. F10 — включить перевод.\n"
                                          "Полностью закрыть: кнопка «Полное закрытие программы» (в окне или в меню).")

    def hide_main_quiet(self):
        """Убрать главное окно без вопросов (запомнив место и размер); перевод продолжается."""
        try:
            remember_geom("main", self.root)
            self.root.withdraw()
        except Exception:
            pass

    def main_visible(self):
        try:
            return self.root.state() == "normal" and bool(self.root.winfo_viewable())
        except Exception:
            return False

    def toggle_main(self):
        """F10 при идущем переводе: окно настроек показать (там, где и каким было закрыто) или убрать."""
        if self.main_visible():
            self.hide_main_quiet()
        else:
            self.show_main_front()

    def show_main(self):
        self.sync_ui()
        self.root.deiconify()
        self.root.lift()

    def show_main_front(self):
        """F10 (второе нажатие): главное окно со всеми настройками — поверх браузера и видео."""
        try:
            if not self.main_visible():
                restore_geom("main", self.root)                    # то же место, размер и параметры, что были при закрытии
        except Exception:
            pass
        self.show_main()
        try:
            if self.root.state() == "iconic":
                self.root.state("normal")
            self.root.attributes("-topmost", True)
            self.root.after(400, lambda: self.root.attributes("-topmost", False))
            self.root.focus_force()
        except Exception:
            pass

    def set_status(self, text):
        self.status.config(text=text)
        log(text)

    def _build_main(self):
        r = self.root
        r.minsize(600, 500)                                        # ниже этого размера кнопки не уместились бы — окно дальше не сужается
        self.banner_bar = BannerBar(r)                             # золотая надпись + знак PANACEA UNIVERSAL
        self.banner_bar.pack(side="top", fill="x")
        top = tk.Frame(r)
        top.pack(side="top", fill="x", padx=10, pady=6)
        self.status = tk.Label(top, text="Нажмите F10, когда модели скачаны.", anchor="w", justify="left",
                               wraplength=520, font=("Segoe UI", 10, "bold"))
        Btn(top, kind="navy", text="Полное закрытие программы", command=self.full_close).pack(side="right", padx=4)
        self.status.pack(side="left", fill="x", expand=True)
        top.bind("<Configure>", lambda e: self.status.config(wraplength=max(120, e.width - 260)))
        self.head_btns = tk.Frame(r)                               # главные кнопки — всегда на виду, не уходят в прокрутку
        self.head_btns.pack(side="top", fill="x")
        ttk.Label(r, text="F10: включить · ещё раз: показать/убрать окно · Esc: выключить · два раза подряд: перезапуск программы").pack(side="bottom", pady=3)
        self.logbox = tk.Text(r, height=4, state="disabled", bg="#111", fg="#ddd", font=("Consolas", 9))
        self.logbox.pack(side="bottom", fill="x", padx=10, pady=4)
        outer, inner, canvas = make_scroll(r)
        outer.pack(side="top", fill="both", expand=True)
        self.main_view = self.build_settings(inner, False, header=self.head_btns)

    def build_settings(self, parent, dark=False, header=None):
        """ВСЕ настройки программы. Одно и то же строится в главном окне и в меню по F10 — меню единое."""
        V = SettingsView()
        fb = Flow(header or parent)
        fb.pack(fill="x", padx=10, pady=(4, 2))
        Btn(fb, kind="green", text="Открыть видео/аудио файл (проигрыватель с непрерывным переводом)", command=self.pick_file).pack(side="left", padx=2)
        Btn(fb, kind="blue", text="Открыть ссылку…", command=self.pick_url).pack(side="left", padx=2)
        Btn(fb, kind="navy", text="⚙ Настройки", command=lambda: self.open_gear(parent.master.master)).pack(side="left", padx=2)
        fb2 = Flow(header or parent)
        fb2.pack(fill="x", padx=10, pady=(2, 2))
        Btn(fb2, kind="red", text="Выключить перевод (Esc)", command=self.stop).pack(side="left", padx=2)
        Btn(fb2, kind="orange", text="Перезапустить программу (двойное F10)", command=self.restart_program).pack(side="left", padx=2)

        # --- запуск и ярлыки
        ttk.Label(parent, text="Запуск и значок", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        V.v_autostart = tk.BooleanVar(value=bool(CFG.get("autostart", True)))

        def os_opts():
            if bool(V.v_autostart.get()) != bool(CFG.get("autostart", True)):
                self.toggle_autostart()
            save_settings()
        ttk.Checkbutton(parent, text="Запускать вместе с Windows (сразу в значок возле часов)", variable=V.v_autostart,
                        command=os_opts).pack(anchor="w", padx=12)
        Btn(parent, text="Создать ярлыки (рабочий стол, меню «Пуск»)", command=self.make_shortcuts).pack(anchor="w", padx=12, pady=2)

        # --- встроенный браузер: окно Chrome/Edge со своим профилем Video Translation, под управлением программы
        ttk.Label(parent, text="Встроенный браузер Video Translation", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        ttk.Label(parent, text="Адрес сайта, ссылка на видео или слова для поиска в Google:",
                  wraplength=480, justify="left").pack(anchor="w", padx=12)
        rowe = ttk.Frame(parent)
        rowe.pack(fill="x", padx=12, pady=2)
        V.br_entry = ttk.Entry(rowe)
        V.br_entry.pack(side="left", fill="x", expand=True)
        V.br_entry.bind("<Return>", lambda e: self.browser_open(V.br_entry.get()))
        Btn(rowe, kind="green", text="Enter ↵", width=8, command=lambda: self.browser_open(V.br_entry.get())).pack(side="left", padx=(4, 0))
        fb3 = Flow(parent)
        fb3.pack(fill="x", padx=10, pady=2)
        def br_paste():
            try:
                text = " ".join(self.root.clipboard_get().split())
            except Exception:
                text = ""
            V.br_entry.delete(0, "end")
            V.br_entry.insert(0, text)
        Btn(fb3, text="Вставить", command=br_paste).pack(side="left", padx=2)
        Btn(fb3, kind="blue", text="Открыть / Найти в Google", command=lambda: self.browser_open(V.br_entry.get())).pack(side="left", padx=2)
        Btn(fb3, kind="red", text="Найти на YouTube", command=lambda: self.browser_open(V.br_entry.get(), "youtube")).pack(side="left", padx=2)
        Btn(fb3, text="Закрыть браузер", command=self.browser.close).pack(side="left", padx=2)

        def br_combo(title, pairs, key):
            ttk.Label(parent, text=title).pack(anchor="w", padx=12)
            cb = ttk.Combobox(parent, state="readonly", values=[t for _, t in pairs])
            cb.set(label_of(pairs, CFG.get(key)))
            cb.pack(fill="x", padx=12, pady=(0, 3))

            def pick(_=None):
                CFG[key] = key_of(pairs, cb.get())
                save_settings()
            cb.bind("<<ComboboxSelected>>", pick)
        br_combo("Окно браузера (применяется при следующем открытии):", BR_MODES, "br_mode")
        br_combo("Какой браузер использовать:", BR_WHICH, "br_which")
        ttk.Label(parent, text="Папка для скачанных файлов по умолчанию (пусто — «Загрузки»):").pack(anchor="w", padx=12)
        rowd = ttk.Frame(parent)
        rowd.pack(fill="x", padx=12, pady=(0, 3))
        V.br_dir = ttk.Entry(rowd)
        V.br_dir.insert(0, CFG.get("br_dl_dir", ""))
        V.br_dir.pack(side="left", fill="x", expand=True)

        def br_dir_save(_e=None):
            CFG["br_dl_dir"] = V.br_dir.get().strip()
            save_settings()

        def br_dir_pick():
            d = filedialog.askdirectory(parent=self.root, title="Папка для скачанных файлов")
            if d:
                V.br_dir.delete(0, "end")
                V.br_dir.insert(0, d)
                br_dir_save()
        V.br_dir.bind("<FocusOut>", br_dir_save)
        V.br_dir.bind("<Return>", br_dir_save)
        Btn(rowd, text="Выбрать…", command=br_dir_pick).pack(side="left", padx=(4, 0))
        ttk.Label(parent, text="Стартовая страница браузера:").pack(anchor="w", padx=12)
        V.br_home = ttk.Entry(parent)
        V.br_home.insert(0, CFG.get("br_home", "https://www.google.com"))
        V.br_home.pack(fill="x", padx=12, pady=(0, 4))

        def br_home_save(_e=None):
            CFG["br_home"] = V.br_home.get().strip() or "https://www.google.com"
            save_settings()
        V.br_home.bind("<FocusOut>", br_home_save)
        V.br_home.bind("<Return>", br_home_save)
        f = ttk.Frame(parent)
        f.pack(fill="x", padx=10, pady=4)
        names = [LANGS[c][0] for c in LANGS]
        codes = list(LANGS)
        V.v_src = tk.StringVar(value="Авто" if CFG["source"] == "auto" else LANGS.get(CFG["source"], ("Авто",))[0])
        V.v_dst = tk.StringVar(value=LANGS[CFG["target"]][0])
        V.v_whisper = tk.StringVar(value=CFG["whisper"])
        V.v_engine = tk.StringVar(value=label_of(ENGINES, CFG["engine"]))
        V.v_voice = tk.StringVar(value=CFG.get("voice", ""))

        def row(i, text, widget):
            ttk.Label(f, text=text).grid(row=i, column=0, sticky="w", pady=3)
            widget.grid(row=i, column=1, sticky="ew", padx=8, pady=3)
        f.columnconfigure(1, weight=1)
        cs = ttk.Combobox(f, textvariable=V.v_src, values=["Авто"] + names, state="readonly")
        cd = ttk.Combobox(f, textvariable=V.v_dst, values=names, state="readonly")
        cw = ttk.Combobox(f, textvariable=V.v_whisper, values=WHISPER_SIZES, state="readonly")
        ce = ttk.Combobox(f, textvariable=V.v_engine, state="readonly", values=[t for _, t in ENGINES])
        V.cv = ttk.Combobox(f, textvariable=V.v_voice, state="readonly")
        row(0, "Язык оригинала", cs)
        row(1, "Перевод на", cd)
        row(2, "Распознавание (tiny быстро … large-v3-turbo / large-v3 точно)", cw)
        row(3, "Озвучка", ce)
        row(4, "Голос", V.cv)

        def pick_src(_=None):
            n = V.v_src.get()
            CFG["source"] = "auto" if n == "Авто" else codes[names.index(n)]
            save_settings()

        def fill_voices(_=None, reset=False):
            lang = CFG["target"]
            if CFG["engine"] == "edge":
                vals = LANGS[lang][3]
            elif CFG["engine"] == "neural":
                vals = [lab for lab, _ in neural_list(lang)]
                if not vals:
                    self.set_status("Для этого языка нет нейросетевого голоса — будет говорить голос Windows.")
            else:
                vals = list_sapi_voices(lang)
            V.cv.config(values=vals)
            key = "%s:%s" % (CFG["engine"], lang)
            if reset and vals and CFG.get("voice") not in vals:         # язык или тип озвучки сменил пользователь
                remembered = (CFG.get("voice_by") or {}).get(key)
                CFG["voice"] = remembered if remembered in vals else vals[0]
