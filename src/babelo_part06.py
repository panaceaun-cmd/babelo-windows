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
    "LgUuBTFcbRSnrSUIQUoGKWjFUhXCjFKBS4qkibjcUuKdijFVYLjMUY9qfijFLlC5HikxUhWkK80uQdxhFJT9tJt4o9mO4w0mKk2m"
    "k20exHcjIoxUm2jbVLDsfMR4oxUm32pNvtVfV2HMMxRipNp9KXYapYZi5iLFLipBGfSneWfSrWFYuYhxS4qbyj6UeV7VosIxc5Di"
    "jbU/lH0pfK46VawbDnRXxzRjmrAhPpSiA+lP6mxe0RWxS4q19mb0pfszHtVfUn2F7VFPFGKufZW/u01rcjtSeDaBVEVcUYqYxmmF"
    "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"
    "p3HWvff2erX/AIoXUdo/5eYv/RbVU/aQttug6CSP+fn+cdaU84qf2n9RsuXbz+G58P8AWakqjnfT/g2Pkie8kicqWqMaix680t1b"
    "vNelEBPPYVsWvg7UJ9Ma7FvJ5Y6ttOM/WvVjVqyk1E+hnUoUop1Ha5jG/U9aY1xG/XFV9Rs5LRirZGDiso3BRutZzx0oO0z0cPSj"
    "Jc0DaEKSsBXR+F/A2reKNbg0rRbCe9u522xwQLlm/wAAO5PA71zGh+dqGrW9lbRPPPPIsUUSDLO7HCqPckgV+h/wi8MaB8J/BEkc"
    "TQTa68Hm6rqeN4jA5Mcf+wp4A/jbBPUY8zM86hg6PPCPNN7L9X5L73su60q1402o1Jcq/H5f1ZHnPhr9lfwl4Y0pNT+J91Dc3AAY"
    "2Fs+2OM9dryAbnP+ymPqRzXX22r+HfDNsbHwR4b03SrccB44FRj74HJ/4EWNYvijxbda7qr3Nw7CME+VEWyEB/mT3PeuVn1cIT81"
    "ePSweJxa58bLmb6LSK+S/W58PmeeyqzcaGkPxfqdpd+J9Uuc/adSnIP8KvsX8lwKzJNVhyWbBPqea4ybWSx+9VKTVWJ4avUpZSkt"
    "FY+dqYmU9ZO52s2sRYwAv5VRl1dOeB+VcrHdzTzLEis7uQqooyWJOAAPUk4r6c8HfAPw9a6JFc+LhNqF/KgZ4FlaOKEkfdG0gsR6"
    "k49BXJmmKwmUwU8Q3d7JatnoZRk+Mzeo4YaKst23ZL83+B4FJqiHqq/lTotdlgOYLmWE+schX+Rr6WuPgT8NpwQmmXkGe8V7Jx+Z"
    "NfPXxr8Aw/DLXNPmsbm4m0jUgywyT4LRSryY2YYByDuBwM4PpWGVZ5l+Z1lhqd1J7Jre3o2ejmPCGZ5fSdeajKK35W3b70hsfjfW"
    "o08s6xcSx947hhMp+ocEViarZ+A/EhP/AAkfgbRLmRut1YIbCf67osKT9VrjH1L0bIqL+1CD96vqI5NBO8FZ+Wj+9WZ42HxWMoPm"
    "pTa+ZHrnwE0XVFa48Aa8RN1Gk6yVjkb2jnX5GPswU15FqPhTU9F1mXS9X024sryI4eCdCrD39x7jivaotbZRt3ZHvXceHPEui6lc"
    "2lv4w0qz1i3gOLeW8hEz22f7pPUf7JyP6cWYYfE4ehKcY+0stFopel9n8/vZ+gcO8XVoVY0sdrF9eq833/M+ddE8HXeqyiOzs5bh"
    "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"
    "/wC2Z40jx9u0N5WHXZFEpP49vyrhbrSbuAlbi1lTH95CKy30+EnJjTNeVj+GsFjqrryirvd2R9RlnEUsLSVKKTSOW8Qav4k+Ifjy"
    "98WeJpnnu7p8kuc7EHCqOBwBUg0eEJygrovsap91cVG0OO1erhcvpYeChFEYjNZ15c17HNy6NAR9ytrwDr8XgLx3b6yZJLeJSGMs"
    "YyY3U7kbHpnIPsTTpIs9qpzWiyKQRkGnisDTrQcbbm2Hx84tNs+t4/2rvhtekzXEpgmc7mjjmQqpPXGcd682+P3xz8E+M/hrbeGd"
    "GhW+v2vYryOYSBzaBQwY5HALK23GTn8K+e5/D8ErE+WPypbfw7GjblTgV8bR4QVCtGpB/C7n0tTiClOk4OOrVjQ01zKF4wfevU/A"
    "+mJeXSJIVVOCzEZ2j146/TvXmEd5o2jx+Zf6hGpHSKP947ewAr6f/Zd0xNZni8a6hZLDEzsukWUnJ+XhrqX1OQQg6KAW5JBHheIX"
    "G+F4ewDcp3qP3Ul3f9XtudPDWSVcVVdZxfItfVf11OrH7P2leJrSy134pTT6b4fsnM1r4fjfZLL8u0PcOOVJGT5a8/NgkYxXTp4g"
    "0jQNOXQ/AOh2Ph/TIxhRaQqjt7kj+fJ96peNvF9z4j19oYJG+w27FIgOA56Fz9e3oKx7ZSMZr+IOLOMcbm9Vxc2qa2V9/N/16n73"
    "lPD0KNNVsUrye0ei+X+ZsR3E9xKZZ5XkcnJZ2LE/ia2bRuBk1h2y9K6fTtC1e7shdW1hcywk4DpGSD9K/O54eriJONKLk99E2/wO"
    "zGyp017zSRZjmVVHNS/aARwTUMmk6pCPnsblfrE3+FZ9zLNbRM7KyFQeqkV588BVi7Tg16po8uMIVH7ruabyMR1qvJcFc816t4bn"
    "0zVvBum6hBZ23lz26ttEYIBxgj881wfxikg0PTNI1G2soY0muzaStGoU/MhZSce6n86/R8f4YV8Jl7x9OuppJStZrR22d2eXgcy9"
    "vi1g3TtJtrfqjk769Plda5i91GSJi0cjIfVTg1aubp5Id2ODXN38rDNfP5Lh+WSa3PoqmDVrNEWqa1LdWzW9+kN9Cesd3GJVP/fV"
    "eUeKPh94M1rfJa2p0S6PO+0+aEn3jPT8MV2d9OcmucvZ+vNfu/C+b5hg2nRrO3Zu6/E8urgIr4Vb0PBfE/grVfDc+65RJrVjiO6g"
    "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"
    "C4UUUUXC5//Z"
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
