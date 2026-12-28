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
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAQDAwMDAgQDAwMEBAQFBgoGBgUFBgwICQcKDgwPDg4MDQ0PERYTDxAVEQ0NExoTFRcY"
    "GRkZDxIbHRsYHRYYGRj/2wBDAQQEBAYFBgsGBgsYEA0QGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgY"
    "GBgYGBgYGBj/wAARCADIBXgDASIAAhEBAxEB/8QAHwAAAQUBAQEBAQEAAAAAAAAAAAECAwQFBgcICQoL/8QAtRAAAgEDAwIEAwUF"
    "BAQAAAF9AQIDAAQRBRIhMUEGE1FhByJxFDKBkaEII0KxwRVS0fAkM2JyggkKFhcYGRolJicoKSo0NTY3ODk6Q0RFRkdISUpTVFVW"
    "V1hZWmNkZWZnaGlqc3R1dnd4eXqDhIWGh4iJipKTlJWWl5iZmqKjpKWmp6ipqrKztLW2t7i5usLDxMXGx8jJytLT1NXW19jZ2uHi"
    "4+Tl5ufo6erx8vP09fb3+Pn6/8QAHwEAAwEBAQEBAQEBAQAAAAAAAAECAwQFBgcICQoL/8QAtREAAgECBAQDBAcFBAQAAQJ3AAEC"
    "AxEEBSExBhJBUQdhcRMiMoEIFEKRobHBCSMzUvAVYnLRChYkNOEl8RcYGRomJygpKjU2Nzg5OkNERUZHSElKU1RVVldYWVpjZGVm"
    "Z2hpanN0dXZ3eHl6goOEhYaHiImKkpOUlZaXmJmaoqOkpaanqKmqsrO0tba3uLm6wsPExcbHyMnK0tPU1dbX2Nna4uPk5ebn6Onq"
    "8vP09fb3+Pn6/9oADAMBAAIRAxEAPwD4HooorqJCiiigAooooAKKKKACiiigAooooAKKKKACiiigAooooAKKKMGnYAopcUYoC4lF"
    "LgUuBTFcbRinUUBcTFGKWigLhTadTaBBSiloxV2E2FFLilxTsK4mOaSn4oxTSFcbjikxT9vFGKOULjMUmKkxSbaOQdyPFIRUmKQr"
    "S9mO4zFNNSbTmk2mj2Vx3GYpMVJto21SoNhzEeKMVJt9qTb7VX1dj5hmKMZp+32pQpprDti5iPFGKl2Gl8s+lWsKw5iLFGKm8s+l"
    "L5R9K0WEZPOQ4oxU3le1KIj6VawbDnRBijFWDEfSjyTiq+psXOivjijFWhbk9qd9mbPSmsG+wnVRTxRirn2Vv7tBtTj7pp/U5B7W"
    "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"
    "N0hJ4IH3VAPAFYcL42vkeUVswpU3KdSXLHRuyju3956OLwjrxjRiv7z9Nl/7cfNlx8P/ANo/4PXP2i20rV7qzj6XuiO11ER/10hy"
    "cezrXceC/wBpb4wHU4NKufButa9MzBPJk0yR5WPoGRQc/UV9d2s6nE1hcpz0e3lB/VTVl77UtpWW/u9h675WA/nWOJ43wOPhbMMD"
    "GU+6dv8AgmcaWIp2ip3XaSv+eokdxdmzt2u7cWty8KSTWzOGaB2UEoSOMg8GnpOyuH3bdp3bgemOc1zOt+MfCfhu2afWvEGnWoHO"
    "wyhnP0Vckmvmb42/tR2zaLceHPA7TWonUpJeyjZNIp7Iv8Cnux59K+Xyrh3G5xiVDCUmot7u9kvXrY6Z0lTp89XSPfb7u5037POh"
    "6ZdftSfEzxrpcKrYaWXgtcDCiW4bLbfyP519Jm5foG4+teA/sqJZaB+zcmo6nqlhHf8AiHUpb+RZbhVfyk/dpkE55KkivaBregnn"
    "+29N/wDApP8AGvT40qTqZg6MG5KmlG/nFKL++1/mZ4Wl7ROqoNKTutOj1/U8v/ai8XS+G/2dNSjhkK3GpyrZJg8kHlv5iul+APhL"
    "S/AP7O2gWenRx/bNVhGo6jc4+eeRuFUn+6oGAO1fN/7avimG7vvC3h/T7uOa3WCS8Z4nDIzE7eo9MY/CvSv2fPjNpGqfC7TtD1y6"
    "EbWS+TFd/eVBnPlygcqQc4PQgivbnlmMw/CdOph0/wB5NuVt7bL8np5jVKNfEOjFXlFJ29bt6f8AgP3H0Z9sbkjn6GvkH9o74g/G"
    "6z+KN34e0PTPENnoUap9kmsbeQxXalQS/mRgluTjGRjHSvquC90+6jEtrf2kyHkNHMp/rRceILPR7dpbnxBBYRDli12Ix+hr5Ph3"
    "NIZZi/bYih7XS1n0fdeZdTD1bWovll6a/wDAPjb4Q/Cz4z+O/Gunal41ttS0bwnFMs17d6mZbd50Xny4kdt7s2MZAwATk19qzXZl"
    "uJJFQRozfKi9FHYD6DFecR/GzwVqnxIsPC1jqovXn8x7nUpX2wQRohY/O3LEkADHHNdN/wAJZ4UIyPE2kf8AgUterxXmWMzOdPnw"
    "3so2ukk9u7/4b9DSjhK6/ityfzdv6sUfid4pHhT4N+JfEBm2Pa2EhjOersNqj8zX5haPaNqfiiztJGLtNOoc+vOWP86+3P2rvFem"
    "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"
    "rxVOW2z2rJZvXnLmcz1qbptWsZuh/FLx/wCD0WF9up2693O1iPcfdb8gfeuw/wCGk9EfTZH1XSri3u1X5YY4mG8+3UfrXKS2Ibqo"
    "P1rKvNCtpny1urfhX2+Scc4zCtU5SuvPU8HM+FMrxj9pKFpd1oclqvibxF478VnW9WZ440JFvbjhYl/xq1Jnbyea1ZNOitEOVWJf"
    "Vjt/nWZPLAM+VmY/7PT8/wDCvrMDicRmuI54RcpPsrmiw9LDUlSoq0UUJV6noKw9SvY7aBpjyifdH99uw/z2q3rWp2unri/nCuRl"
    "baLlz+Hb6nH0ribu/l1G48yQBEHCRjoo/qfev3vhDhepSccRitGtl/mfI5tmVOnenB3l+RHl5ZWkkOWY7ifU1MF4pI04qTHFfql1"
    "FHzEY9WNAowKOKMj0rP2iC4YFGBRn2oz7Ue0C4YFGBRn2ozR7QLi4FFJmjNHtEAtFJmjNHOAtNbpS5prHik56CImFQOBUzNULnmu"
    "GrMzkQsKgepmaoGNebVmYSIWFQP1qdzUDGvLqyMJELVA9TOahY15tWRjIgaoH61O55qFjXl1ZGEiBqgfvUzGoXPFeZVZjIhPJpMU"
    "N1pK4W9TIXFGKSilcQuKKSii4GXRRRXzp54UUUU0AopaaOtOpgFaMV9EnhS50wq/my3kVwG/hCokikfXLj9azqUVM4Kas/6sROCk"
    "rMWiiitBhSikopoB1KOlJRTJHU6m0oNNEjhS02lBpiHg0U2jNUIdTqYDTgaaExwNKKbSg0xD6UGmA06qJY/NGaaDS1RI8GpEqEGp"
    "EqokstIasIaqoanQ10wOaZbjNWUNU0NWEauqByzRoQnirsZxiqEBzWhEMivSw7PPrOxs6bqptVEM6mSA9u659P8ACt2GK1n04BGW"
    "7hBO3PJUdlz1Brkdh206C4ubScS28rxuO6nr9fWvTjDqjgnHmWjOsOhxpteGfyyxwI7ghefTd/jXcQeYfCk9tKMSC05AOeVwf/Za"
    "8/s/FVrPbi01vT1mjJ+/DwQfXb6/Qiu20O+0a7iS30zU4d6rtRJH2SLxgcNjOKuc5cq5ujucNSE4tNnA6yoklYoQRntXMTREE8V7"
    "lD4e8QXF3FFr+k6Te2rAhrtYwjrwcE42nrj86z9a8F+FLaJJ7mHULdXbZm1fzApxnkMD/Ou/6xTrNRWr8tf6+4qliVRfLI8l0SVb"
    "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"
    "zyZIw0UUVgxBRRRRcLhRRRRcLn//2Q=="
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
            cap = 170                                              # баннер не выше 170 пикселей: остальное место — кнопкам и настройкам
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
    try:
        from sv import icons as _ic
        _ic.install()                                         # объёмные значки вместо эмодзи на кнопках
    except Exception:
        pass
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
        self.root.title("Super Translation Panacea — сборка %d" % APP_BUILD)
        if self.autostart_launch:
            self.root.withdraw()
        sh = self.root.winfo_screenheight()
        if not CFG.get("geom_main_v3"):                            # размер окна по умолчанию обновлён: один раз забываем старый
            (CFG.setdefault("geom", {})).pop("main", None)
            CFG["geom_main_v3"] = True
            save_settings()
        dw, dh = 930, min(972, sh - 70)                           # размер по умолчанию: высокое окно справа, как на образце
        restore_geom("main", self.root, "%dx%d+%d+5" % (dw, dh, max(0, self.root.winfo_screenwidth() - dw - 24)))        # там же и того же размера, как было закрыто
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
        self.banner.on_mode = self.cycle_mode
        self.banner.on_start = self.banner_start
        self.banner.on_stop = self.banner_stop
        self.menu = Menu(self)
        self.cur_dir = None                                       # выбранное в меню 4 программ направление (None — ещё не выбрано)
        self.video_closed = False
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
        self._ext_hwnd, self._ext_seen = 0, 0.0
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
            from PIL import Image as _PI
            from sv.launcher import _asset
            _PI.open(_asset("tray_vt.png")).convert("RGBA").resize((64, 64), _PI.LANCZOS).save(png, "PNG")      # окно Video Translation — своя иконка
            self.root.iconphoto(True, tk.PhotoImage(data=base64.b64encode(png.getvalue())))
        except Exception as e:
            log("значок окна: %s" % e)
        self.tray = start_tray(self)
        self.progtray = None
        try:
            from sv.progtray import ProgTray
            self.progtray = ProgTray(self, self.prog_alive, lambda k: self.ui(self.prog_open, k), log)
            self._progtray_tick()
        except Exception as e:
            log("значки программ у часов: %s" % e)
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
        if not self.autostart_launch:                              # обычный запуск: сразу главное меню 4 программ, а не окно Video Translation
            try:
                self.root.withdraw()
            except Exception:
                pass
            self.root.after(300, self.show_launcher)
        self.root.after(50, self._poll)
        if CFG.get("screen_background", True) and getattr(sys, "frozen", False) and not any(a.startswith("--") and "test" in a for a in sys.argv):
            self.root.after(2500, self.start_screen_background)     # ScreenTranslator стартует вместе с программой: F8/F9 сразу активны, значка у часов нет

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
        vks = {"F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B}
        key = CFG.get("menu_key", "F10")
        u.RegisterHotKey(None, 3, 0x4003, 0x54)                   # Ctrl+Alt+T: быстрый перевод выделенного текста
        ok = False
        for _try in range(12):                                    # сразу после обновления/перезапуска прежний экземпляр ещё закрывается и держит клавишу: ждём до ~18 с
            if u.RegisterHotKey(None, 1, 0x4000, vks.get(key, 0x79)):          # MOD_NOREPEAT; клавиша вызова меню (по умолчанию F10)
                ok = True
                break
            time.sleep(1.5)
        if not ok:
            self.ui(self.set_status, "Клавиша %s занята другой программой. Закройте её или выберите другую клавишу в меню Super Translation." % key)
            return
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:                             # WM_HOTKEY
                self.ui({1: self.on_f10, 3: self.quick_translate}.get(msg.wParam, self.on_esc))
            elif msg.message == 0x8001:                           # включить Esc (пока идёт перевод)
                u.RegisterHotKey(None, 2, 0x4000, 0x1B)
            elif msg.message == 0x8002:                           # вернуть Esc другим программам
                u.UnregisterHotKey(None, 2)
            elif msg.message == 0x8003:                           # сменили клавишу вызова меню
                u.UnregisterHotKey(None, 1)
                if not u.RegisterHotKey(None, 1, 0x4000, vks.get(CFG.get("menu_key", "F10"), 0x79)):
                    self.ui(self.set_status, "Клавиша %s занята другой программой." % CFG.get("menu_key", "F10"))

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
        first = not getattr(self, "f10_seen", False)               # самое первое нажатие за сеанс: всегда показать меню 4 программ (не прятать его)
        self.f10_seen = True
        if quick:                                                 # двойное F10: полный перезапуск программы
            self.restart_program()
        elif self.cur_dir == "video" and foreground_external_browser(self.browser.profile, self.browser.proc.pid if self.browser.proc else None):
            threading.Thread(target=self.external_flow, daemon=True).start()          # Video Translation выбрана, F10 в обычном браузере: перевести это видео
        else:
            from sv import launcher
            cur = launcher.Launcher.current
            if cur is not None and cur.alive():
                if cur.is_front() and not first:
                    cur.close()                                   # меню 4 программ перед глазами: F10 прячет его
                else:
                    cur.bring_front()                             # меню закрыто другим окном: F10 выводит его на передний план
            elif self.cur_dir and self.dir_alive(self.cur_dir):
                self.dir_toggle(self.cur_dir)                     # 2-е F10: выбранная программа, 3-е F10: спрятать, 4-е: снова показать
            else:
                self.cur_dir = None
                self.show_launcher()                              # первое F10 / программа закрыта крестиком: меню 4 программ

    def diag_report(self):
        import platform
        rows = ["Super Translation Panacea — отчёт", "Версия: %s" % APP_VERSION, "Время: %s" % time.strftime("%d.%m.%Y %H:%M:%S"),
                "Система: %s, Python %s, %s" % (platform.platform(), platform.python_version(), "exe" if getattr(sys, "frozen", False) else "исходники"),
                "Папка данных: %s" % DATA, "Режим: %s" % ("офлайн" if CFG.get("offline") else "онлайн"),
                "Модель речи: %s (готова: %s)" % (CFG.get("whisper"), self._safe(lambda: HUB.whisper_ready(CFG["whisper"]))),
                "Перевод NLLB скачан: %s" % self._safe(HUB.translator_local),
                "Выбрано в меню: %s; Subtitle Voice pid: %s; окна sv/st: %s/%s" % (self.cur_dir, self.sv_pid(), self.win_state("sv"), self.win_state("st")),
                "Клавиша меню: %s" % CFG.get("menu_key"), "", "— последние строки журнала —"]
        try:
            with open(LOG_FILE, encoding="utf-8", errors="replace") as f:
                rows += f.read().splitlines()[-120:]
        except Exception as e:
            rows.append("журнал недоступен: %s" % e)
        for name in ("st_journal.txt", "sv_log.txt"):
            p = os.path.join(DATA, name)
            if os.path.exists(p):
                rows += ["", "— %s —" % name]
                with open(p, encoding="utf-8", errors="replace") as f:
                    rows += f.read().splitlines()[-60:]
        return "\n".join(rows)

    def _safe(self, fn):
        try:
            return fn()
        except Exception as e:
            return "ошибка: %s" % e

    def copy_diagnostics(self):
        """Один клик: отчёт о версии, настройках и журнал — в буфер обмена и в файл; его можно вставить в чат."""
        text = self.diag_report()
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except Exception:
            pass
        p = os.path.join(DATA, "diagnostics.txt")
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass
        self.set_status("Отчёт скопирован в буфер обмена: вставьте его в чат (Ctrl+V). Файл: %s" % p)

    COMMON_LOOKS = [  # название, тема Video Translation, стиль Subtitle Voice / ScreenTranslator (индекс = стиль Talking Translator)
        ("Зелёный неон (как на баннере)", "emerald", "forest"), ("Синий", "ocean", "ocean"), ("Фиолетовый", "violet", "violet"),
        ("Оранжевый / закат", "sunset", "sunset"), ("Графит (классика)", "graphite", "banner")]

    def apply_common_look(self, idx, dark):
        """Один выбор оформления для всех программ: Video Translation, Talking Translator, Subtitle Voice, ScreenTranslator."""
        _name, theme, svstyle = self.COMMON_LOOKS[idx]
        CFG["style"], CFG["theme"], CFG["dark"] = idx, theme, bool(dark)
        save_settings()
        try:
            apply_theme(self.root)
        except Exception as e:
            log("apply_theme: %r" % e)
        try:
            from sv import config as svcfg
            c = svcfg.Config.load()
            c["ui_style"], c["ui_dark"] = svstyle, bool(dark)
            c.save()
        except Exception as e:
            log("sv look: %r" % e)
        try:
            from sv import talk
            cur = talk.TalkWindow.current
            if cur is not None and cur.win.winfo_exists():
                cur.apply_look(idx, bool(dark))
        except Exception as e:
            log("talk look: %r" % e)

    def common_settings(self):
        """Один экран настроек для всех четырёх программ."""
        if getattr(self, "_common", None):
            try:
                if self._common.winfo_exists():
                    self._common.lift()
                    return
            except Exception:
                pass
        win = self._common = tk.Toplevel(self.root)
        win.title("Общие настройки — для всех программ")
        win.geometry("+%d+%d" % (self.root.winfo_screenwidth() // 2 - 260, 90))
        win.attributes("-topmost", True)
        pad = {"padx": 14, "pady": 4}
        names = [LANGS[k][0] for k in LANGS]
        keys = list(LANGS)
        tk.Label(win, text="Языки (для всех программ)", font=("Segoe UI", 11, "bold")).pack(anchor="w", **pad)
        row = tk.Frame(win)
        row.pack(anchor="w", **pad)
        tk.Label(row, text="Язык оригинала:").grid(row=0, column=0, sticky="w")
        sv_src = tk.StringVar(value="Определять автоматически" if CFG["source"] == "auto" else LANGS[CFG["source"]][0])
        cb1 = ttk.Combobox(row, textvariable=sv_src, values=["Определять автоматически"] + names, state="readonly", width=28)
        cb1.grid(row=0, column=1, padx=8, pady=2)
        tk.Label(row, text="Язык перевода:").grid(row=1, column=0, sticky="w")
        sv_tgt = tk.StringVar(value=LANGS[CFG["target"]][0])
        cb2 = ttk.Combobox(row, textvariable=sv_tgt, values=names, state="readonly", width=28)
        cb2.grid(row=1, column=1, padx=8, pady=2)

        def langs_changed(_e=None):
            CFG["source"] = "auto" if cb1.current() == 0 else keys[cb1.current() - 1]
            CFG["target"] = keys[cb2.current()]
            save_settings()
        cb1.bind("<<ComboboxSelected>>", langs_changed)
        cb2.bind("<<ComboboxSelected>>", langs_changed)

        tk.Label(win, text="Режим перевода", font=("Segoe UI", 11, "bold")).pack(anchor="w", **pad)
        off = tk.BooleanVar(value=bool(CFG.get("offline")))
        r = tk.Frame(win)
        r.pack(anchor="w", **pad)
        for val, txt in ((False, "Онлайн (интернет, ничего скачивать не нужно)"), (True, "Офлайн (без интернета, нужны модели)")):
            tk.Radiobutton(r, text=txt, variable=off, value=val, command=lambda: self.launcher_mode(bool(off.get()))).pack(anchor="w")

        tk.Label(win, text="Оформление", font=("Segoe UI", 11, "bold")).pack(anchor="w", **pad)
        style = tk.IntVar(value=min(int(CFG.get("style", 0) or 0), len(self.COMMON_LOOKS) - 1))
        dark = tk.BooleanVar(value=bool(CFG.get("dark", True)))
        s = tk.Frame(win)
        s.pack(anchor="w", **pad)
        for i, (name, _t, _s) in enumerate(self.COMMON_LOOKS):
            tk.Radiobutton(s, text=name, variable=style, value=i, command=lambda: self.apply_common_look(style.get(), dark.get())).pack(anchor="w")
        tk.Checkbutton(win, text="Тёмный режим", variable=dark, command=lambda: self.apply_common_look(style.get(), dark.get())).pack(anchor="w", **pad)

        tk.Label(win, text="Клавиша вызова меню", font=("Segoe UI", 11, "bold")).pack(anchor="w", **pad)
        hk = tk.StringVar(value=CFG.get("menu_key", "F10"))
        ttk.Combobox(win, textvariable=hk, values=["F6", "F7", "F10", "F11", "F12"], state="readonly", width=8).pack(anchor="w", **pad)
        win.children[list(win.children)[-1]].bind("<<ComboboxSelected>>", lambda e: self.set_menu_key(hk.get()))

        tk.Label(win, text="Оформление применяется сразу в открытых окнах; ScreenTranslator и Subtitle Voice, если уже запущены, "
                 "возьмут его при следующем открытии.", wraplength=470, justify="left", fg="#666").pack(anchor="w", **pad)
        ttk.Button(win, text="Готово", command=win.destroy).pack(pady=10)

    def open_licenses(self):
        """Лицензии и источники: открывает NOTICES (кратко) и кладёт рядом полный THIRD_PARTY_LICENSES.txt."""
        import shutil
        from sv import launcher
        d = os.path.join(DATA, "licenses")
        os.makedirs(d, exist_ok=True)
        first = None
        for src, dst in (("NOTICES.md", "NOTICES.txt"), ("THIRD_PARTY_LICENSES.txt", "THIRD_PARTY_LICENSES.txt")):
            try:
                shutil.copyfile(launcher._asset(src), os.path.join(d, dst))
                first = first or os.path.join(d, dst)
            except Exception as e:
                log("licenses %s: %s" % (src, e))
        if first:
            os.startfile(first)
        else:
            raise RuntimeError("файлы лицензий не найдены в этой сборке")

    def open_history(self):
        from sv import history
        try:
            if getattr(self, "_hist", None) and self._hist.win.winfo_exists():
                self._hist.reload()
                self._hist.win.lift()
                return
        except Exception:
            pass
        def speak(text, lang):
            com_init()
            Tts().speak(text, lang if lang in LANGS else CFG["target"], threading.Event(), None)
        self._hist = history.HistoryWindow(tk, self.root, speak)

    def quick_translate(self):
        """Ctrl+Alt+T: выделенный в любой программе текст копируется, переводится и показывается рядом с курсором."""
        u = ctypes.windll.user32
        for vk in (0x12, 0x54, 0x11):                             # отпустить Alt, T, Ctrl — клавиши ещё могут быть нажаты
            u.keybd_event(vk, 0, 2, 0)
        try:
            self.root.clipboard_clear()
        except Exception:
            pass
        time.sleep(0.05)
        u.keybd_event(0x11, 0, 0, 0); u.keybd_event(0x43, 0, 0, 0); u.keybd_event(0x43, 0, 2, 0); u.keybd_event(0x11, 0, 2, 0)   # Ctrl+C
        self.root.after(260, lambda: self.quick_translate_clip(from_hotkey=True))

    def quick_translate_clip(self, from_hotkey=False):
        try:
            text = self.root.clipboard_get()
        except Exception:
            text = ""
        text = (text or "").strip()
        px, py = self.root.winfo_pointerx(), self.root.winfo_pointery()
        if not text:
            self.set_status("Быстрый перевод: выделите текст и нажмите Ctrl+Alt+T (или скопируйте текст и нажмите кнопку в меню)")
            return
        text = text[:3000]
        tgt = CFG["target"]
        src = CFG["source"]
        if src == "auto" or src not in LANGS:
            from sv import doctrans
            src = doctrans.guess_language(text, LANGS) or "en"
        win = tk.Toplevel(self.root)
        win.title("Быстрый перевод")
        win.attributes("-topmost", True)
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry("+%d+%d" % (max(0, min(px + 12, sw - 520)), max(0, min(py + 18, sh - 300))))
        pal = theme_palette()
        win.configure(bg=pal["bg"])
        head = tk.Label(win, text="%s → %s" % (LANGS[src][0], LANGS[tgt][0]), bg=pal["bg"], fg=pal["dim"], font=("Segoe UI", 9))
        head.pack(anchor="w", padx=10, pady=(8, 0))
        orig = tk.Label(win, text=text[:300] + ("…" if len(text) > 300 else ""), bg=pal["bg"], fg=pal["dim"], wraplength=480, justify="left", font=("Segoe UI", 9))
        orig.pack(anchor="w", padx=10)
        box = tk.Text(win, width=60, height=6, wrap="word", font=("Segoe UI", 12), bg=pal["field"], fg=pal["fg"], relief="flat", padx=8, pady=6)
        box.pack(padx=10, pady=6)
        box.insert("1.0", "Перевожу…")
        bar = tk.Frame(win, bg=pal["bg"])
        bar.pack(pady=(0, 8))
        result = {"t": ""}

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(box.get("1.0", "end-1c"))

        def say():
            t = box.get("1.0", "end-1c")
            threading.Thread(target=lambda: (com_init(), Tts().speak(t, tgt, threading.Event(), None)), daemon=True).start()

        def paste():
            copy()
            win.destroy()
            time.sleep(0.15)
            u = ctypes.windll.user32
            u.keybd_event(0x11, 0, 0, 0); u.keybd_event(0x56, 0, 0, 0); u.keybd_event(0x56, 0, 2, 0); u.keybd_event(0x11, 0, 2, 0)   # Ctrl+V

        for txt, cmd in (("Копировать", copy), ("🔊 Озвучить", say), ("Вставить вместо оригинала", paste), ("✕", win.destroy)):
            ttk.Button(bar, text=txt, command=cmd).pack(side="left", padx=3)
        win.bind("<Escape>", lambda e: win.destroy())
        win.focus_force()

        def work():
            try:
                out = HUB.translate_plain(text, src, tgt) if src != tgt else text
            except Exception as ex:
                out = "Не удалось перевести: %s" % ex
            else:
                try:
                    from sv import history
                    history.add("quick", src, tgt, text, out)
                except Exception:
                    pass

            def show():
                try:
                    box.delete("1.0", "end")
                    box.insert("1.0", out)
                except Exception:
                    pass
            self.root.after(0, show)
        threading.Thread(target=work, daemon=True).start()

    def translate_file_dialog(self):
        """Перевод документа целиком (Word, PowerPoint, Excel, PDF, субтитры, текст) с сохранением оформления."""
        from tkinter import filedialog, messagebox, ttk
        from sv import doctrans
        path = filedialog.askopenfilename(parent=self.root, title="Какой файл перевести?", filetypes=[
            ("Документы", " ".join("*" + e for e in doctrans.EXTS)), ("Все файлы", "*.*")])
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        if ext not in doctrans.EXTS:
            messagebox.showwarning("Перевод файла", "Этот формат не поддерживается.\nПоддерживаются: " + ", ".join(doctrans.EXTS))
            return
        tgt = CFG["target"]
        src = CFG["source"]
        if src == "auto" or src not in LANGS:
            src = doctrans.guess_language(doctrans.sample_text(path), LANGS) or "en"
        if src == tgt:
            messagebox.showinfo("Перевод файла", "Язык файла совпадает с языком перевода (%s). Выберите другой язык перевода." % LANGS[tgt][0])
            return
        base, e2 = os.path.splitext(path)
        out = "%s.%s%s" % (base, tgt, e2)
        total = doctrans.count_units(path)

        def chunked(text):
            parts, buf = [], ""
            for sent in re.split(r"(?<=[.!?…])\s+", text):
                if len(buf) + len(sent) > 2500 and buf:
                    parts.append(buf)
                    buf = ""
                buf += (" " if buf else "") + sent
            parts.append(buf)
            return " ".join(HUB.translate_plain(p, src, tgt).strip() for p in parts if p.strip())

        win = tk.Toplevel(self.root)
        win.title("Перевод файла")
        win.geometry("460x150+%d+%d" % (self.root.winfo_screenwidth() // 2 - 230, self.root.winfo_screenheight() // 3))
        lbl = tk.Label(win, text="%s → %s\n%s" % (LANGS[src][0], LANGS[tgt][0], os.path.basename(path)), justify="left")
        lbl.pack(anchor="w", padx=14, pady=(14, 6))
        bar = ttk.Progressbar(win, maximum=total, length=430)
        bar.pack(padx=14)
        state = {"stop": False}
        tr = doctrans.Translator(chunked, progress=lambda n: self.root.after(0, lambda: bar.config(value=min(n, total))))

        def cancel():
            state["stop"] = True
            tr.stop = True
            win.destroy()
        ttk.Button(win, text="Отмена", command=cancel).pack(pady=10)
        win.protocol("WM_DELETE_WINDOW", cancel)

        def work():
            try:
                res = doctrans.translate_file(path, out, tr)
                err = None
            except InterruptedError:
                return
            except Exception as ex:
                res, err = None, ex
                log("translate_file: %r" % ex)

            def done():
                if state["stop"]:
                    return
                try:
                    win.destroy()
                except Exception:
                    pass
                if err:
                    messagebox.showerror("Перевод файла", "Не удалось: %s" % err)
                else:
                    self.set_status("Файл переведён: %s" % res)
                    if messagebox.askyesno("Перевод файла", "Готово:\n%s\n\nПоказать файл в папке?" % res):
                        subprocess.Popen(["explorer", "/select,", os.path.normpath(res)])
            self.root.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def open_glossary(self):
        """Общий словарь: «не переводить» и свои замены — обычный текстовый файл в блокноте."""
        from sv import glossary
        try:
            os.startfile(glossary.ensure())
        except Exception:
            subprocess.Popen(["notepad", glossary.ensure()])

    def pick_dir(self, name, fn):
        """Выбор программы в меню 4 программ: теперь F10 управляет именно ею."""
        self.cur_dir = name
        if name == "video":
            self.video_closed = False
        fn()

    def win_state(self, name):
        try:
            with open(os.path.join(DATA, "win_%s.txt" % name)) as f:
                return f.read().strip()
        except Exception:
            return ""

    def proc_alive(self, pid):
        try:
            import psutil
            return psutil.pid_exists(int(pid))
        except Exception:
            return False

    def sv_pid(self):
        try:
            with open(os.path.join(DATA, "sv_state.txt")) as f:
                pid = int(f.read().split()[0])
            return pid if self.proc_alive(pid) else 0
        except Exception:
            return 0

    def dir_alive(self, d):
        """Направление «в работе»: его окно открыто или спрятано по F10, либо оно что-то делает; закрыто крестиком и не работает — нет."""
        if d == "video":
            return (self.engine is not None or self.filesess is not None or self.starting) or not self.video_closed
        if d == "talk":
            return self.talk_active() or self.talk_exists()
        if d == "subs":
            return bool(self.sv_pid()) and (self.sv_active() or self.win_state("sv") != "closed")
        if d == "screen":
            return self.screen_active() and self.win_state("st") != "closed"
        return False

    def prog_alive(self, d):
        """Нужен ли значок программы возле часов: она запущена и работает (не закрыта крестиком)."""
        if d == "video":
            return self.engine is not None or self.filesess is not None or self.starting
        return self.dir_alive(d)

    def prog_open(self, d):
        """Щелчок по значку программы возле часов: меню именно этой программы."""
        if d == "video":
            self.menu.show()
        elif d == "talk":
            self.open_talk()
        elif d == "subs":
            self.open_subtitle_voice()
        elif d == "screen":
            self.open_screen()
        else:
            self.show_launcher_front()

    def _progtray_tick(self):
        try:
            if self.progtray is not None:
                threading.Thread(target=self.progtray.tick, daemon=True).start()     # создание значков не должно тормозить окно
        except Exception:
            pass
        try:
            self.root.after(2500, self._progtray_tick)
        except Exception:
            pass

    def talk_exists(self):
        try:
            from sv import talk
            return talk.exists()
        except Exception:
            return False

    def dir_toggle(self, d):
        if d == "video":
            self.menu.toggle()
        elif d == "talk":
            from sv import talk
            talk.toggle(self.root, self.talk_api())
        elif d == "subs":
            self.flag_file("sv_show.flag", "toggle")
        elif d == "screen":
            self.flag_file("st_toggle.flag", "toggle")

    def flag_file(self, name, text):
        try:
            with open(os.path.join(DATA, name), "w") as f:
                f.write(text)
        except Exception as e:
            log("%s: %s" % (name, e))

    # --- Super Translation: меню направлений и запуск Subtitle Voice
    def sv_active(self):
        """Subtitle Voice сейчас озвучивает (процесс жив и в состоянии «озвучка включена»)."""
        try:
            with open(os.path.join(DATA, "sv_state.txt")) as f:
                pid, reading = f.read().split()
            import psutil
            return reading == "1" and psutil.pid_exists(int(pid))
        except Exception:
            return False

    def sv_show(self):
        try:
            with open(os.path.join(DATA, "sv_show.flag"), "w") as f:
                f.write("1")
        except Exception as e:
            log("Subtitle Voice: %s" % e)

    def show_launcher_front(self):
        """Нажали ярлык, а программа уже работает (например, в трее): показать меню 4 программ поверх всех окон."""
        from sv import launcher
        cur = launcher.Launcher.current
        if cur is not None and cur.alive():
            cur.bring_front()
        else:
            self.show_launcher()
            cur = launcher.Launcher.current
            if cur is not None and cur.alive():
                cur.bring_front()

    def show_launcher(self):
        from sv import launcher
        cur = launcher.Launcher.current
        if cur is not None and cur.alive():
            if cur.is_front():
                cur.close()                                       # повторное нажатие клавиши закрывает меню
            else:
                cur.bring_front()
            return
        self.cur_dir = None
        launcher.show(self.root, {"video": lambda: self.pick_dir("video", self.launcher_video),
                       "subs": lambda: self.pick_dir("subs", self.open_subtitle_voice), "settings": self.menu.toggle,
                       "restart": self.restart_program, "quit": self.full_close, "update": self.update_program,
                       "talk": lambda: self.pick_dir("talk", self.open_talk), "screen": lambda: self.pick_dir("screen", self.open_screen),
                       "diag": self.copy_diagnostics, "gloss": self.open_glossary, "file": self.translate_file_dialog, "common": self.common_settings, "history": self.open_history, "licenses": self.open_licenses, "quick": self.quick_translate_clip,
                       "mode": self.launcher_mode, "is_offline": lambda: bool(CFG.get("offline"))},
                      CFG.get("menu_key", "F10"), self.set_menu_key)

    def talk_active(self):
        try:
            from sv import talk
            return talk.active()
        except Exception:
            return False

    def talk_api(self):
        import types
        return types.SimpleNamespace(
            cfg=CFG, langs=LANGS, save=save_settings, ui=self.ui, log=log, com_init=com_init, to16k=to16k, new_tts=Tts,
            transcribe=lambda audio, lang: HUB.transcribe(audio, lang),
            translate=lambda text, s, d: text if s == d else HUB.translate_plain(text, s, d),
            align=lambda text, s, d: HUB.translate_aligned(text, s, d), reverse=lambda w, s, d: HUB.reverse_word(w, s, d),
            back=self.show_launcher, show_main=self.show_main, quit=self.full_close)

    def open_talk(self):
        """Talking Translator: окно «говорите — переводится и озвучивается» на общей базе (распознавание, перевод, голоса)."""
        import types
        from sv import talk
        api = types.SimpleNamespace(
            cfg=CFG, langs=LANGS, save=save_settings, ui=self.ui, log=log, com_init=com_init, to16k=to16k, new_tts=Tts,
            transcribe=lambda audio, lang: HUB.transcribe(audio, lang),
            translate=lambda text, s, d: text if s == d else HUB.translate_plain(text, s, d),
            align=lambda text, s, d: HUB.translate_aligned(text, s, d), reverse=lambda w, s, d: HUB.reverse_word(w, s, d),
            back=self.show_launcher, show_main=self.show_main, quit=self.full_close)
        talk.show(self.root, api)

    def launcher_video(self):
        """Карточка «Video Translation» в меню 4 направлений: открывает меню этого направления (Начать перевод / Стоп / настройки)."""
        self.menu.show()

    def start_video(self):
        """Кнопка «Начать перевод»: меню сворачивается, перевод начинается."""
        try:
            self.menu.hide()
        except Exception:
            pass
        try:
            self.hide_main_quiet()
        except Exception:
            pass
        if self.engine is None and self.filesess is None and not self.starting:
            hw = getattr(self, "_ext_hwnd", 0)
            if hw and time.time() - getattr(self, "_ext_seen", 0) < 600 and ctypes.windll.user32.IsWindow(hw) and not self._ext_busy:
                log("Начать перевод: беру видео из последнего окна браузера")       # как F10 в браузере: видео открывается в окне Video Translation
                try:
                    u = ctypes.windll.user32
                    if u.IsIconic(hw):
                        u.ShowWindow(hw, 9)
                    u.SetForegroundWindow(hw)
                except Exception:
                    pass
                self.root.after(700, lambda: threading.Thread(target=self.external_flow, daemon=True).start())
                return
            self.start()                                          # браузера не было — переводим звук компьютера (уже идёт перевод — меню просто сворачивается)

    def set_menu_key(self, name):
        CFG["menu_key"] = name
        save_settings()
        if self.hk_tid:
            ctypes.windll.user32.PostThreadMessageW(self.hk_tid, 0x8003, 0, 0)
        log("клавиша вызова меню: %s" % name)

    def open_subtitle_voice(self):
        """Subtitle Voice: отдельный процесс той же программы на общей базе (модели, переводчик, голоса, языки)."""
        import subprocess
        if self.sv_pid():                                         # уже запущен (спрятан в значок): просто показать окно
            self.flag_file("sv_show.flag", "show")
            return
        self.kill_old_subtitle_voice()                            # прежний отдельный Subtitle Voice 1.19.1 перехватывал окно
        cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(sys.argv[0])]
        env = dict(os.environ)
        env["BABELO_OVERLAY"] = "1"                               # модуль запускается из той же сборки, без подмены кода
        env["SUPERTR_VERSION"] = "сборка %d" % APP_BUILD
        subprocess.Popen(cmd + ["--subtitle"], env=env, close_fds=True, creationflags=0x08000000 if os.name == "nt" else 0)
        self.set_status("Открываю Subtitle Voice…")

    def launcher_mode(self, off):
        """Онлайн / Офлайн из меню 4 программ — то же, что «Режим перевода» в настройках Video Translation."""
        if off == bool(CFG.get("offline")):
            return
        if off:
            r = hw_recommend()
            size = CFG["whisper"] if HUB.whisper_ready(CFG["whisper"]) else r["whisper"]
            need = []
            if not HUB.whisper_ready(size):
                need.append("• распознавание речи «%s» (≈%d МБ)" % (size, WH_MB.get(size, 500)))
            if not HUB.translator_local():
                need.append("• перевод NLLB (≈620 МБ)")
            mid = neural_id(CFG["target"])
            voice_missing = bool(mid and not neural_ready(mid))        # голос (60 МБ) докачиваем тихо, фоном, без окна — окно только если не хватает больших моделей
            if need and not messagebox.askyesno("Офлайн-режим", "Офлайн-режим работает без интернета, но нужно скачать:\n%s\n\n%s\n\nСкачать "
                                                "рекомендованные модели сейчас?" % ("\n".join(need), hw_text(r))):
                return
            CFG["offline"] = True
            HUB.force_local = False
            CFG["whisper"] = size
            if CFG.get("engine") == "edge":
                CFG["engine"] = "neural" if mid else "sapi"
            save_settings()
            self.refresh_models_state()
            if need:
                self.download(whisper=True)
            self.ensure_voice_async()
            self.set_status("Офлайн-режим включён." + (" Скачиваю модели — прогресс на полосе загрузки." if need else (" Докачиваю голос (60 МБ) в фоне — пока говорит голос Windows." if voice_missing else "")))
        else:
            CFG["offline"] = False
            if CFG.get("engine") == "neural":
                CFG["engine"] = "edge"
            save_settings()
            self.refresh_models_state()
            self.set_status("Онлайн-режим: нужен интернет, модели скачивать не нужно.")

    def kill_old_subtitle_voice(self):
        """Прежняя отдельная программа Subtitle Voice (1.x, ставилась отдельным установщиком) держала те же имена окна и автозапуск,
        поэтому вместо нового окна открывалось старое. Закрываем её процессы и убираем её автозапуск (саму папку и ярлыки не трогаем)."""
        if os.name != "nt":
            return
        import subprocess
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                try:
                    val = str(winreg.QueryValueEx(k, "SubtitleVoice")[0])
                    if "subtitlevoice" in val.lower() and "panacea" not in val.lower():
                        winreg.DeleteValue(k, "SubtitleVoice")
                        log("автозапуск прежней отдельной программы Subtitle Voice убран")
                except OSError:
                    pass
        except Exception as e:
            log("автозапуск прежнего Subtitle Voice: %s" % e)
        ps = ("Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.Name -match '^SubtitleVoice(\\.exe)?$' } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; 'killed ' + $_.Name }")
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps], capture_output=True, text=True,
                               creationflags=0x08000000, timeout=25)
            if "killed" in (r.stdout or ""):
                log("закрыта прежняя отдельная программа Subtitle Voice: теперь Subtitle Voice открывается только из Super Translation")
        except Exception as e:
            log("поиск прежнего Subtitle Voice: %s" % e)

    def kill_stray_screen(self):
        """Старая отдельная программа ScreenTranslate (своя папка, свой значок у часов) или прежний фоновый экземпляр держат F8/F9 и не дают
        открыться новому окну. Закрываем их и убираем их отдельный автозапуск."""
        import subprocess
        try:
            if os.name == "nt":
                import winreg
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
                    try:
                        winreg.DeleteValue(k, "ScreenTranslate")
                        log("отдельный автозапуск ScreenTranslate убран: он стартует вместе с программой")
                    except OSError:
                        pass
        except Exception as e:
            log("автозапуск ScreenTranslate: %s" % e)
        mine = os.getpid()
        ps = ("$me=%d; Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $me -and $_.ProcessId -ne $PID -and "
              "($_.CommandLine -match '--screen(\\s|\"|$)' -or $_.Name -match '^(ScreenTranslat|Screen Translat)') } | "
              "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue; 'killed ' + $_.Name }") % mine
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps], capture_output=True, text=True,
                               creationflags=0x08000000 if os.name == "nt" else 0, timeout=25)
            if "killed" in (r.stdout or ""):
                log("закрыл прежний экземпляр ScreenTranslator: %s" % r.stdout.strip().replace("\n", "; "))
                time.sleep(0.6)
        except Exception as e:
            log("поиск прежнего ScreenTranslator: %s" % e)

    def _spawn_screen(self, show):
        import subprocess
        if self.screen_active():
            if show:
                self.flag_file("st_toggle.flag", "show")
            return
        self.kill_stray_screen()
        try:
            os.remove(os.path.join(DATA, "st_toggle.flag"))             # старый флаг не должен открыть окно при тихом старте
        except OSError:
            pass
        try:
            cmd = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, os.path.abspath(sys.argv[0])]
            env = dict(os.environ)
            env["BABELO_OVERLAY"] = "1"
            self.screen_proc = subprocess.Popen(cmd + ["--screen", "--hidden"], env=env, close_fds=True, creationflags=0x08000000 if os.name == "nt" else 0)
            log("ScreenTranslator запущен в фоне (F8 — живой перевод, F9 — снимок экрана)")
            if show:
                self.flag_file("st_toggle.flag", "show")                # окно покажется, как только процесс будет готов
        except Exception as e:
            log("ScreenTranslator в фоне не запустился: %s" % e)

    def start_screen_background(self):
        threading.Thread(target=self.kill_old_subtitle_voice, daemon=True).start()
        """ScreenTranslator в фоне (окно спрятано, значка у часов нет): F8 и F9 работают сразу, как F10 и F11."""
        threading.Thread(target=self._spawn_screen, args=(False,), daemon=True).start()

    def close_screen(self):
        """Закрывает фоновый ScreenTranslator (вместе с его вспомогательными процессами)."""
        p = getattr(self, "screen_proc", None)
        if p is not None and p.poll() is None:
            try:
                import subprocess
                subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], creationflags=0x08000000 if os.name == "nt" else 0, timeout=8,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except Exception as e:
                log("закрытие ScreenTranslator: %s" % e)

    def screen_active(self):
        p = getattr(self, "screen_proc", None)
        return p is not None and p.poll() is None

    def screen_toggle(self):
        """Просит окно ScreenTranslator показаться / спрятаться (оно проверяет этот файл каждые 0,3 с)."""
        try:
            with open(os.path.join(DATA, "st_toggle.flag"), "w") as f:
                f.write("1")
        except Exception as e:
            log("ScreenTranslator: %s" % e)

    def open_screen(self):
        """Меню ScreenTranslator сразу: процесс уже работает в фоне — окно просто показывается; если нет — запускается и показывается."""
        if self.screen_active():
            self.flag_file("st_toggle.flag", "show")
            self.set_status("ScreenTranslator: F8 — живой перевод, F9 — снимок экрана")
            return
        self.set_status("Открываю ScreenTranslator… (F8 — живой перевод, F9 — снимок экрана)")
        threading.Thread(target=self._spawn_screen, args=(True,), daemon=True).start()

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
            fg = ctypes.windll.user32.GetForegroundWindow()             # окно браузера запоминаем сразу, до паузы
            self.ui(self.set_status, "Беру видео из браузера: ставлю на паузу и копирую ссылку…")
            self.pause_external()
            url = ""
            for tid in BRIDGE.external_tabs():                          # расширение знает адрес страницы точно
                url = BRIDGE.tab_state(tid).get("url") or ""
                if url:
                    break
            if not url and fg:
                url = uia_browser_url(fg)                               # 1) прочитать адресную строку (клавиши и буфер не трогаем)
            for k in range(2):
                if url:
                    break
                try:
                    ctypes.windll.user32.SetForegroundWindow(fg)
                except Exception:
                    pass
                time.sleep(0.4)
                url = copy_browser_url()                                # 2) запасной путь: Ctrl+L, Ctrl+C (до двух попыток)
            self.pause_external()                                       # пауза должна удержаться
            if url and not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) and " " not in url and "." in url:
                url = "https://" + url
            if not re.match(r"^https?://", url or ""):
                log("F10 в браузере: ссылку получить не удалось (получено: %r)" % (url or "")[:80])
                self.ui(self.set_status, "Не удалось получить ссылку на видео из браузера. Вставьте ссылку вручную.")
                self.ui(self.pick_url)                                  # запасной путь: окно «Открыть ссылку…»
                return
            log("F10 в браузере: ссылка получена: %s" % url[:120])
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
            tabs = list(BRIDGE.builtin_tabs())
            log("встроенное окно: видео не опознано за 90 с; вкладки: %s" % [(t, BRIDGE.tab_state(t).get("vkey"), BRIDGE.tab_state(t).get("state")) for t in tabs])
            if tabs:                                                   # страница открылась, но адрес в ней записан иначе (YouTube меняет ссылку): всё равно включаем перевод
                self._force_pin = tabs[0]
                self.stop()
                self.start()
                return
            self.set_status("Видео не загрузилось во встроенном окне. Нажмите F10 в браузере ещё раз.")
            return
        if time.time() - w["t0"] > 7 and not BRIDGE.builtin_tabs():     # расширение окна молчит: запускаем видео сами и включаем перевод звука
            try:
                pg = self.browser._page()
                if pg is not None:
                    pg.call("Runtime.evaluate", {"expression": "(function(){var v=document.querySelector('video');if(v){v.muted=false;v.play();return 1}return 0})()"})
            except Exception as e:
                log("запуск видео: %s" % e)
            log("встроенное окно: расширение не отвечает — включаю перевод звука без него")
            self._ext_wait = None
            self.stop()
            self.root.after(1200, self.start)
            return
        for tid in BRIDGE.builtin_tabs():
            vk = BRIDGE.tab_state(tid).get("vkey")
            if vk == w["key"] or (vk and vk != w["old"].get(tid) and time.time() - w["t0"] > 4) or (vk and time.time() - w["t0"] > 12):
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
                if not hw_confirm_heavy(size):
                    return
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
                self.ui(self.set_status, "Ярлыки Super Translation Panacea созданы: рабочий стол и меню «Пуск». Чтобы закрепить на панели задач: "
                                         "правая кнопка на значке Super Translation Panacea внизу экрана → «Закрепить на панели задач»." if ok else
                                         "Ярлыки создаются только в собранной программе (Super Translation Panacea.exe).")
            except Exception as e:
                self.ui(self.set_status, "Ярлыки не созданы: %s" % e)
                log(traceback.format_exc())
        threading.Thread(target=run, daemon=True).start()

    def banner_start(self):
        """Верхняя кнопка «Начать перевод»: берёт видео из окна браузера, которое сейчас впереди (в том числе нового окна и нового видео)."""
        if self._ext_busy:
            return
        pid = self.browser.proc.pid if self.browser.proc else None
        if foreground_external_browser(self.browser.profile, pid):
            threading.Thread(target=self.external_flow, daemon=True).start()          # прежний перевод остановится при открытии нового видео
            return
        if self.engine is not None or self.filesess is not None:
            self.stop()                                                                # впереди окно видео Video Translation или другое окно: заново для текущего видео
            self.root.after(900, self.banner_start_idle)
        else:
            self.banner_start_idle()

    def banner_start_idle(self):
        if self.engine is None and self.filesess is None and not self.starting:
            self.start_video()

    def banner_stop(self):
        self.stop()

    def _bar_watch(self):
        try:
            if not self.banner.active:                            # кнопки видны и пока открыто окно видео, даже если перевод ещё не включён
                if self.browser.alive and not self.starting:
                    self.banner.show_ctl()
                else:
                    self.banner.hide_ctl()
                    if not self.browser.alive:
                        self.banner.ctl_dismissed = False                 # окно видео закрыто: при следующем открытии кнопки появятся снова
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
            self.close_screen()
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
            try:                                                       # запоминаем последнее окно обычного браузера: кнопка «Начать перевод» откроет видео из него
                if foreground_external_browser(self.browser.profile, self.browser.proc.pid if self.browser.proc else None):
                    self._ext_hwnd, self._ext_seen = ctypes.windll.user32.GetForegroundWindow(), time.time()
            except Exception:
                pass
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

    def cycle_mode(self):
        """Кнопка «Режим перевода» наверху экрана: по кругу Непрерывный → Прерывистый, прямо во время просмотра."""
        keys = [k for k, _ in MODES]
        cur = CFG.get("mode")
        CFG["mode"] = keys[(keys.index(cur) + 1) % len(keys)] if cur in keys else keys[0]
        CFG.pop("mode_fallback_from", None)
        save_settings()
        log("режим перевода: %s → %s (кнопка наверху)" % (cur, CFG["mode"]))
        try:
            self.banner.refresh_mode()
            self.sync_ui()
            self.on_mode_changed()
            self.subs.flash("Режим перевода: %s" % label_of(MODES, CFG["mode"]), 3500)
        except Exception as e:
            log("смена режима: %s" % e)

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
        need_w = not captions_only and not online_mode() and not HUB.whisper_ready(CFG["whisper"])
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
        self.banner.on(HINT)
        self.banner.status("⏳ Запускаю перевод: готовлю звук и модели — на слабом компьютере это может занять минуту")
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
        if messagebox.askyesno("Super Translation Panacea", "Установить расширение для браузера?\nОно нужно, чтобы переводить видео онлайн по субтитрам "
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
        if self.release_job:                                      # stop() вызывается несколько раз подряд: старые таймеры не должны выгрузить модели посреди нового перевода
            try: self.root.after_cancel(self.release_job)
            except Exception: pass
        self.release_job = self.root.after(180000, self.release_models_idle)    # освободить память через 3 минуты простоя

    def release_models_idle(self):
        """Выгрузка моделей из памяти — только если перевод сейчас не идёт (иначе распознавание зависает на перезагрузке)."""
        self.release_job = None
        if self.engine is not None or self.filesess is not None or self.starting:
            return
        HUB.release()

    def fail(self, where, exc):
        log("ОШИБКА (%s): %s" % (where, exc))
        log(traceback.format_exc())
        self.ui(self._fail_ui, where, exc)

    def _fail_ui(self, where, exc):
        self.stop()
        self.set_status("Остановлено: %s — %s" % (where, exc))
        self.subs.flash("Super Translation Panacea остановлен: %s" % str(exc)[:90], 6000)

    def full_close(self):
        try:
            self.stop()
            self.muter.restore()
            self.master.set(False)
            self.subs.hide()
            self.remember_all_geometry()
            self.browser.close()
            NEURAL.close()
            self.close_screen()
            save_settings()
            try:
                self.tray.stop()
            except Exception:
                pass
            try:
                if self.progtray is not None:
                    self.progtray.stop()
            except Exception:
                pass
            self.root.destroy()
        finally:
            os._exit(0)

    # --- главное окно
    def hide_main(self):
        if not (self.engine is not None or self.filesess is not None or self.starting):
            self.video_closed = True                              # крестик у неработающего Video Translation: F10 снова даст меню 4 программ
        remember_geom("main", self.root)
        self.root.withdraw()
        if not self.hidden_note:
            self.hidden_note = True
            messagebox.showinfo("Super Translation Panacea", "Video Translation продолжает работать в фоне: значок возле часов (если не виден — стрелка ^ рядом с часами).\n"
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
        self.status = tk.Label(top, text="Нажмите F10 и выберите направление (модели должны быть скачаны).", anchor="w", justify="left",
                               wraplength=520, font=("Segoe UI", 10, "bold"))
        Btn(top, kind="red", text="Полное закрытие программы", command=self.full_close).pack(side="right", padx=4)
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
        fb0 = Flow(header or parent)                               # первая строка: назад, начать перевод, стоп
        fb0.pack(fill="x", padx=10, pady=(4, 2))
        def go_back():
            if header is not None:
                self.hide_main_quiet()
            else:
                self.menu.hide()
            self.show_launcher()
        Btn(fb0, kind="navy", text="◀ Назад", command=go_back).pack(side="left", padx=2)
        Btn(fb0, kind="green", text="▶ Начать перевод", command=self.start_video).pack(side="left", padx=2)
        Btn(fb0, kind="red", text="■ Стоп", command=self.stop).pack(side="left", padx=2)
        def copy_log():
            try:
                with open(LOG_FILE, encoding="utf-8", errors="replace") as f:
                    tail = "".join(f.readlines()[-80:])
                self.root.clipboard_clear()
                self.root.clipboard_append("Версия %s\n%s" % (APP_VERSION, tail))
                self.set_status("Журнал скопирован (последние 80 строк) — вставьте его в чат с Claude.")
            except Exception as e:
                self.set_status("Журнал не скопировался: %s" % e)
        Btn(fb0, kind="navy", text="📋 Журнал", command=copy_log).pack(side="left", padx=2)
        fb = Flow(header or parent)
        fb.pack(fill="x", padx=10, pady=(2, 2))
        Btn(fb, kind="green", text="Открыть видео/аудио файл (проигрыватель с непрерывным переводом)", command=self.pick_file).pack(side="left", padx=2)
        Btn(fb, kind="navy", text="⚙ Настройки", command=lambda: self.open_gear(parent.master.master)).pack(side="left", padx=2)
        fb2 = Flow(header or parent)
        fb2.pack(fill="x", padx=10, pady=(2, 2))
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

        def hw_pick():
            r = hw_recommend()
            CFG["whisper"] = r["whisper"]; CFG["threads"] = r["threads"]; CFG["hw_done"] = True
            V.v_whisper.set(r["whisper"])
            save_settings()
            self.refresh_models_state()
            if not HUB.whisper_ready(r["whisper"]) and (CFG.get("offline") or messagebox.askyesno("Модель", hw_text(r) + "\n\nСкачать её сейчас (для офлайн-режима)?")):
                self.download(whisper=True)
                self.set_status(hw_text(r) + " Скачиваю — прогресс на полосе загрузки.")
            else:
                self.set_status(hw_text(r))
        row(5, "Автоподбор модели", ttk.Button(f, text="Подобрать модель под мой ПК", command=hw_pick))
        MODES = ["Онлайн — ничего скачивать не нужно", "Офлайн — работает без интернета (нужны модели)"]
        V.v_mode = tk.StringVar(value=MODES[1] if CFG.get("offline") else MODES[0])
        cm = ttk.Combobox(f, textvariable=V.v_mode, values=MODES, state="readonly")
        row(6, "Режим перевода", cm)

        def pick_mode(_=None):
            off = V.v_mode.get() == MODES[1]
            if off == bool(CFG.get("offline")):
                return
            if off:
                r = hw_recommend()
                size = CFG["whisper"] if HUB.whisper_ready(CFG["whisper"]) else r["whisper"]
                need = []
                if not HUB.whisper_ready(size):
                    need.append("• распознавание речи «%s» (≈%d МБ)" % (size, WH_MB.get(size, 500)))
                if not HUB.translator_local():
                    need.append("• перевод NLLB (≈620 МБ)")
                mid = neural_id(CFG["target"])
                voice_missing = bool(mid and not neural_ready(mid))
                if need and not messagebox.askyesno("Офлайн-режим", "Офлайн-режим работает без интернета, но нужно скачать:\n%s\n\n%s\n\nСкачать "
                                                    "рекомендованные модели сейчас?" % ("\n".join(need), hw_text(r))):
                    V.v_mode.set(MODES[0])
                    return
                CFG["offline"] = True
                HUB.force_local = False
                CFG["whisper"] = size
                V.v_whisper.set(size)
                if CFG["engine"] == "edge":
                    CFG["engine"] = "neural" if mid else "sapi"
                    V.v_engine.set(label_of(ENGINES, CFG["engine"]))
                    fill_voices(reset=True)
                save_settings()
                self.refresh_models_state()
                if need:
                    self.download(whisper=True)
                self.ensure_voice_async()
                upd_hint()
                self.set_status("Офлайн-режим включён." + (" Скачиваю модели — прогресс на полосе загрузки." if need else (" Докачиваю голос (60 МБ) в фоне — пока говорит голос Windows." if voice_missing else "")))
            else:
                CFG["offline"] = False
                if CFG["engine"] == "neural":
                    CFG["engine"] = "edge"
                    V.v_engine.set(label_of(ENGINES, "edge"))
                    fill_voices(reset=True)
                save_settings()
                self.refresh_models_state()
                upd_hint()
                self.set_status("Онлайн-режим: нужен интернет, модели скачивать не нужно. При ручном выборе языка оригинала перевод быстрее и с меньшим числом ошибок.")
        cm.bind("<<ComboboxSelected>>", pick_mode)
        hint_lbl = ttk.Label(f, text="", wraplength=430, justify="left", foreground="#a06000")
        hint_lbl.grid(row=7, column=0, columnspan=2, sticky="w", padx=2, pady=(2, 4))

        def upd_hint():
            if CFG.get("offline"):
                hint_lbl.config(text="")
            elif CFG.get("source", "auto") == "auto":
                hint_lbl.config(text="Совет: в онлайне «Авто» медленнее и чаще ошибается (Google не определяет язык речи, программа перебирает до 4 языков). "
                                     "При ручном выборе языка оригинала перевод быстрее и с меньшим числом ошибок.")
            else:
                hint_lbl.config(text="✓ Язык оригинала выбран вручную: перевод быстрее и точнее.")
        upd_hint()
        V.upd_hint = upd_hint

        def pick_src(_=None):
            n = V.v_src.get()
            CFG["source"] = "auto" if n == "Авто" else codes[names.index(n)]
            save_settings()
            upd_hint()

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
