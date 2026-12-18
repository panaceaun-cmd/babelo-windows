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
    "YxzVkglQhyDnuFRE+ADxQ77hWMGUrvqHpZzzo/eRnBoU2ORwWVpuUAc2nvhXom624f1Lx9orEfST309JPfShtRu6AeClsqnBZgLv"
    "bx/o732hXqi+W5P+iPH9MfurC/ST31H0nxpQ2seNLeAUltfIP8BZynUVuTyt7hPi6P3V7I1Rbk8rUT5v/wDlWAeknvqIlGlDa+Xn"
    "5J9uKTDQ+Q+i2EnV0FP/APqEHzeV+6p060jpPq2aJ+ktZ/bWuvSj31ESj31w7XyninBi84/F5D6LYv4dFPzLVbx5pUf21MNoM1H9"
    "HDtqf+zg/ea1x6Ue+oelK76bdtW86lK/bFT+crZX8pV8T/RuQ2/zIrY/ZT+VDVCeDd4db/6NCEfcK1p6So8M1D0k99RnbTE8B4JJ"
    "xaoOrz4rYzu0jVTyd1zUdzI7hJUB7gat72q7lK4ybhJez/rHVK+81hXpKu+npB76QNqHt93JJ/aMp1cVlSrySeKsmpDeVjkv41i/"
    "XnPOnXHvrjtqpz+JJ9deeKyRV4WfpmpFXVfYqse640Dx76ju2kmd+Jc9beeKvarksn51eZnLP0qtIdNR66o78bldq5J6dx4q5GWo"
    "9pqQyCeOat/WmnW+NRnYo48VzpCVWl/xqXrePOqTrKBdRnVxPFd31VFyob9U3WGo79Mmquuh699+m/Xhv03802ai66HKo3qhvjNe"
    "O9TepJmSt5Y7SlK89VclKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQl"
    "KUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQlKUoQojlU451IOVTjspxqS5TipgalHOphzqQ0psqc"
    "VEGpRUwp5pSCphUalFTCnQUkqYcqmFS9lTU6ElRqYCpamFOApJUwqYVKKmBp5qQVODUyc1IKnFSGlNlTHlQGoU7KXdJUSahk1Cld"
    "uuqJJqFM9tQyaLrqjmmakJqOaN5dsok1DNQzSjeRZRzwqGaGpaLrtlE+dQqPbSi66oZqFRqXPGi66o0zTOah5126LKPnTIqB5VDF"
    "duu2UTSpc0zxouiymqBqXNM9tduu2Q86hmhqFF0pRzUCahUM1zeXbKYGlQzSgOQo54VHJqXtqNKDihRqBJpmoZo3yiyjk0zUvZTN"
    "G8UWUcmm9UuaiKUHlFlNmoZpUDzru+UKOaZqHZUO2udIV2yiSTUM1ClJ6QpQCjk0CjUmajmudIUoKfeqO8akFKOkKUp8mgUalzSj"
    "pClKfeqIUe+pM8KCjpCuhT5NQ3jmpc1GjpF1RzUcmpajmub5XVHNM1DNKN8rqjvGog1LURXN8rqmyaZ41CoUF5XVNvHFN6peNRrn"
    "SFKU29403ql41CjfK6vTNM1Jxpnxrm+u3XpveNN6pAajXN9KBU4NRzXnUQaVvLoK9AqgVxqSgzmjeSrr/9k="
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
            self._ph = ImageTk.PhotoImage(self._src.resize((width, h), Image.LANCZOS))
            self.config(image=self._ph)
        except Exception as e:
            log("баннер: %s" % e)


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
        self._build_main()
        self.refresh_models_state()
        self.root.after(1000, self._tick)
        self.root.after(4000, lambda: self.check_updates(True))
        self.root.after(6 * 3600 * 1000, self._auto_update_tick)      # тихая проверка обновлений при запуске
        self.root.after(9000, self._maybe_prompt_ext)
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
                          "(tiny — самая быстрая, small — хороший баланс, medium и large-v3 точнее, но медленнее). Настройки сами не меняются.",
                  wraplength=460, justify="left").pack(padx=14, pady=(12, 6))
        hints = {"tiny": "tiny — самая быстрая, неточная", "base": "base — быстрая", "small": "small — хороший баланс",
                 "medium": "medium — точнее, медленнее", "large-v3": "large-v3 — самая точная, очень медленная на процессоре"}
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
            self.set_status("Для перевода по субтитрам нужно расширение Video Translation в браузере (кнопка «Установить расширение»).")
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
        self.banner_bar = BannerBar(r)                             # золотая надпись + знак PANACEA UNIVERSAL
        self.banner_bar.pack(side="top", fill="x")
        top = tk.Frame(r)
        top.pack(side="top", fill="x", padx=10, pady=6)
        self.status = tk.Label(top, text="Нажмите F10, когда модели скачаны.", anchor="w", justify="left",
                               wraplength=520, font=("Segoe UI", 10, "bold"))
        self.status.pack(side="left", fill="x", expand=True)
        Btn(top, kind="navy", text="Полное закрытие программы", command=self.full_close).pack(side="right", padx=4)
        ttk.Label(r, text="F10: включить · ещё раз: показать/убрать окно · Esc: выключить · два раза подряд: перезапуск программы").pack(side="bottom", pady=3)
        self.logbox = tk.Text(r, height=7, state="disabled", bg="#111", fg="#ddd", font=("Consolas", 9))
        self.logbox.pack(side="bottom", fill="x", padx=10, pady=4)
        outer, inner, canvas = make_scroll(r)
        outer.pack(side="top", fill="both", expand=True)
        self.main_view = self.build_settings(inner, False)

    def build_settings(self, parent, dark=False):
        """ВСЕ настройки программы. Одно и то же строится в главном окне и в меню по F10 — меню единое."""
        V = SettingsView()
        fb = ttk.Frame(parent)
        fb.pack(fill="x", padx=10, pady=(8, 2))
        Btn(fb, kind="green", text="Открыть видео/аудио файл (проигрыватель с непрерывным переводом)", command=self.pick_file).pack(side="left", padx=2)
        Btn(fb, kind="blue", text="Открыть ссылку…", command=self.pick_url).pack(side="left", padx=2)
        Btn(fb, kind="purple", text="Установить расширение для браузера", command=self.install_extension).pack(side="left", padx=2)
        fb2 = ttk.Frame(parent)
        fb2.pack(fill="x", padx=10, pady=(2, 2))
        Btn(fb2, kind="red", text="Выключить перевод (Esc)", command=self.stop).pack(side="left", padx=2)
        Btn(fb2, kind="orange", text="Перезапустить программу (двойное F10)", command=self.restart_program).pack(side="left", padx=2)

        ttk.Label(parent, text="F10 в обычном браузере (Chrome, Edge…): видео встаёт на паузу, ссылка копируется и открывается во встроенном окне Video Translation, "
                               "перевод включается в выбранном режиме. F10 в окне Video Translation — окно настроек.", wraplength=480, justify="left").pack(anchor="w", padx=12, pady=(8, 0))

        # --- запуск и ярлыки
        ttk.Label(parent, text="Запуск и значок", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        V.v_autostart = tk.BooleanVar(value=bool(CFG.get("autostart", True)))
        V.v_bar = tk.BooleanVar(value=bool(CFG.get("br_bar2", False)))

        def os_opts():
            if bool(V.v_autostart.get()) != bool(CFG.get("autostart", True)):
                self.toggle_autostart()
            CFG["br_bar2"] = bool(V.v_bar.get())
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
        fb3 = ttk.Frame(parent)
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
        V.v_br_auto = tk.BooleanVar(value=bool(CFG.get("br_auto", True)))
        V.v_br_rem = tk.BooleanVar(value=bool(CFG.get("br_remember", True)))
        V.v_br_ask = tk.BooleanVar(value=bool(CFG.get("br_ask_dir", True)))
        V.v_br_ads = tk.BooleanVar(value=bool(CFG.get("br_adblock", True)))
        V.v_br_adv = tk.BooleanVar(value=bool(CFG.get("br_adv", True)))

        def br_opts():
            CFG["br_auto"] = bool(V.v_br_auto.get())
            CFG["br_remember"] = bool(V.v_br_rem.get())
            CFG["br_ask_dir"] = bool(V.v_br_ask.get())
            CFG["br_adblock"] = bool(V.v_br_ads.get())
            CFG["br_adv"] = bool(V.v_br_adv.get())
            save_settings()
        ttk.Checkbutton(parent, text="Включать перевод видео сам, когда в браузере заиграло видео", variable=V.v_br_auto,
                        command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Панель Video Translation над браузером: ◀ ▶ ⟳ адресная строка, ★ закладки, новая вкладка", variable=V.v_bar,
                        command=os_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Запоминать входы в аккаунты, закладки и историю (свой профиль)", variable=V.v_br_rem,
                        command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="При скачивании спрашивать, куда сохранить файл", variable=V.v_br_ask,
                        command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Блокировать рекламу и всплывающие окна (списки фильтров как у AdBlock; реклама в видео не переводится)",
                        variable=V.v_br_ads, command=br_opts).pack(anchor="w", padx=12)
        ttk.Checkbutton(parent, text="Расширенные правила uBlock: скриптлеты, фильтры по тексту, заглушки вместо рекламных скриптов "
                                     "(отключите, если какой-то сайт работает неправильно)",
                        variable=V.v_br_adv, command=br_opts).pack(anchor="w", padx=12)
        rowa = ttk.Frame(parent)
        rowa.pack(fill="x", padx=12, pady=(0, 3))
        V.ad_info = ttk.Label(rowa, text=ADBLOCK.info, wraplength=330, justify="left")
        V.ad_info.pack(side="left", fill="x", expand=True)
        Btn(rowa, text="Обновить фильтры", command=lambda: threading.Thread(target=lambda: ADBLOCK.load(True),
                                                                                    daemon=True).start()).pack(side="left", padx=(4, 0))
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
        ttk.Label(parent, text="Перевод страницы — как в Chrome: значок перевода в адресной строке или правая кнопка → «Перевести». "
                               "Любой язык выбирается в панели перевода (меню ⋮). Закладки: звёздочка в адресной строке или Ctrl+D. "
                               "Свои правила — файл %LOCALAPPDATA%\\Babelo\\adblock-user.txt (синтаксис AdBlock, например ||site.com^), "
                               "сайты без блокировки — adblock-allow.txt, свои домены — adblock-extra.txt. "
                               "Подгрузка видео вперёд — ползунок «Непрерывный: длина отрезка подгрузки» ниже.",
                  wraplength=480, justify="left").pack(anchor="w", padx=12, pady=(0, 6))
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
        row(2, "Распознавание (tiny быстро … large-v3 точно)", cw)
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
