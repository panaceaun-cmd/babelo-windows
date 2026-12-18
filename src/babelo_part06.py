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
        super().__init__(parent, bd=0, bg="#c8101a")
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
