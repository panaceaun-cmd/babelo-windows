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
