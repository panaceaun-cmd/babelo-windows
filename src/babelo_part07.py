            V.v_voice.set(CFG.get("voice", ""))                         # при запуске сохранённый голос не трогаем

        def pick_dst(_=None):
            CFG["target"] = codes[names.index(V.v_dst.get())]
            fill_voices(reset=True)
            save_settings()
            self.ensure_voice_async()

        def pick_whisper(_=None):
            if V.v_whisper.get() != CFG["whisper"] and not hw_confirm_heavy(V.v_whisper.get()):
                V.v_whisper.set(CFG["whisper"])
                return
            CFG["whisper"] = V.v_whisper.get()
            save_settings()
            self.refresh_models_state()
            if not HUB.whisper_ready(CFG["whisper"]):
                self.download(whisper=True)                              # выбранную вручную модель скачиваем сами
                self.set_status("Скачиваю модель %s (≈%d МБ) — прогресс на полосе загрузки.%s" % (
                    CFG["whisper"], WH_MB.get(CFG["whisper"], 500), "" if CFG.get("offline") else " Она используется в офлайн-режиме."))

        def pick_engine(_=None):
            CFG["engine"] = key_of(ENGINES, V.v_engine.get())
            fill_voices(reset=True)
            save_settings()
            self.ensure_voice_async()

        def pick_voice(_=None):
            CFG["voice"] = V.v_voice.get()
            CFG.setdefault("voice_by", {})["%s:%s" % (CFG["engine"], CFG["target"])] = CFG["voice"]
            save_settings()
            self.ensure_voice_async()
        cs.bind("<<ComboboxSelected>>", pick_src)
        cd.bind("<<ComboboxSelected>>", pick_dst)
        cw.bind("<<ComboboxSelected>>", pick_whisper)
        ce.bind("<<ComboboxSelected>>", pick_engine)
        V.cv.bind("<<ComboboxSelected>>", pick_voice)
        fill_voices()

        # те же настройки, что в коротком меню: режимы, субтитры, паузы, повторы, громкость
        V.refresh_controls = add_controls(parent, False, self, sliders=False)

        V.models_lbl = ttk.Label(parent, text="", font=("Segoe UI", 9, "bold"))
        V.models_lbl.pack(anchor="w", padx=12, pady=(10, 0))
        V.dl_label = ttk.Label(parent, text="Загрузка не идёт.", wraplength=640)
        V.dl_label.pack(anchor="w", padx=12)
        V.dl_bar = ttk.Progressbar(parent, maximum=100)
        V.dl_bar.pack(fill="x", padx=12, pady=2)
        V.stats_lbl = ttk.Label(parent, text="Перевод выключен.", wraplength=640)
        V.stats_lbl.pack(anchor="w", padx=12, pady=2)
        bar = Flow(parent)
        bar.pack(fill="x", padx=8, pady=8)
        V.v_autoupd = tk.BooleanVar(value=bool(CFG.get("auto_update", True)))
        def save_autoupd():
            CFG["auto_update"] = bool(V.v_autoupd.get())
            save_settings()
        ttk.Checkbutton(parent, text="Обновлять программу автоматически (проверка при запуске и каждые 6 часов; ставится, когда перевод выключен)",
                        variable=V.v_autoupd, command=save_autoupd).pack(anchor="w", padx=12, pady=(8, 0))
        Btn(bar, kind="green", text="Скачать модели", command=self.download).pack(side="left", padx=4)
        Btn(bar, kind="red", text="Отмена загрузки", command=lambda: self.dl_cancel.set()).pack(side="left", padx=4)
        V.btn_update = Btn(bar, kind="gold", text="Проверить обновления", command=self.on_update_btn)
        V.btn_update.pack(side="left", padx=4)
        Btn(bar, text="Обновить из файла…", command=self.update_from_file).pack(side="left", padx=4)
        Btn(bar, kind="blue", text="Проверить голос", command=self.test_voice).pack(side="left", padx=4)
        lic = Flow(parent)                                          # лицензии — в самом низу настроек
        lic.pack(fill="x", padx=8, pady=(14, 10))
        Btn(lic, text="📜 Лицензии и источники", command=self.open_licenses).pack(side="left", padx=4)
        if dark:
            restyle(parent)
        enable_clipboard_all(parent, self.root)
        self.views.append(V)
        return V

    def open_gear(self, outer):
        """«⚙ Настройки»: открываются В ЭТОМ ЖЕ окне — вместо списка настроек, кнопка «Назад» возвращает его.
        outer — прокручиваемая область окна, в котором нажали кнопку (главное окно или окно по F10)."""
        host = outer.master
        old = getattr(outer, "gear_frame", None)
        try:
            if old is not None and old.winfo_exists():
                return
        except Exception:
            pass
        outer.pack_forget()
        w = tk.Frame(host)
        outer.gear_frame = w
        w.pack(side="top", fill="both", expand=True)
        G = SettingsView()

        def on_close():
            G.dead = True
            try:
                self.views.remove(G)
            except ValueError:
                pass
            outer.gear_frame = None
            w.destroy()
            outer.pack(side="top", fill="both", expand=True)
            apply_theme(self.root)
        top = ttk.Frame(w)
        top.pack(side="top", fill="x", padx=8, pady=(6, 0))
        Btn(top, kind="green", text="◀ Назад", command=on_close).pack(side="left")
        ttk.Label(top, text="Настройки", font=("Segoe UI", 12, "bold")).pack(side="left", padx=12)
        outer2, parent, canvas = make_scroll(w)
        outer2.pack(side="top", fill="both", expand=True)

        # ---------------- оформление: стиль цвета, тёмный режим, сброс
        ttk.Label(parent, text="Оформление", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        ttk.Label(parent, text="Стиль цвета:").pack(anchor="w", padx=12)
        cb_theme = ttk.Combobox(parent, state="readonly", values=[t for _, t in THEME_LIST])
        cb_theme.set(label_of(THEME_LIST, CFG.get("theme", "ocean")))
        cb_theme.pack(fill="x", padx=12, pady=(0, 3))
        G.v_dark = tk.BooleanVar(value=bool(CFG.get("dark", True)))

        def theme_pick(_=None):
            CFG["theme"] = key_of(THEME_LIST, cb_theme.get())
            CFG["dark"] = bool(G.v_dark.get())
            save_settings()
            apply_theme(self.root)
        cb_theme.bind("<<ComboboxSelected>>", theme_pick)
        ttk.Checkbutton(parent, text="Тёмный режим", variable=G.v_dark, command=theme_pick).pack(anchor="w", padx=12, pady=1)

        def theme_reset():
            CFG["theme"], CFG["dark"] = "ocean", True
            G.v_dark.set(True)
            cb_theme.set(label_of(THEME_LIST, "ocean"))
            save_settings()
            apply_theme(self.root)

        def all_reset():
            if not messagebox.askyesno("Super Translation Panacea", "Вернуть все настройки перевода и браузера к значениям по умолчанию?\n"
                                       "(Язык, голос и скачанные модели не меняются.)", parent=self.root):
                return
            for k in ("pause_s", "repeats", "block_sec", "phrase_sec", "pause_ms", "speed", "volume", "sub_size", "threads",
                      "pause_speech", "speed_hint", "atmosphere", "separate", "esc_stops", "br_auto", "br_bar2", "br_remember", "br_ask_dir",
                      "br_adblock", "br_adv", "theme", "dark"):
                if k in DEFAULTS:
                    CFG[k] = DEFAULTS[k]
            save_settings()
            on_close()
            apply_theme(self.root)
            self.open_gear(outer)
        rr = Flow(parent)
        rr.pack(fill="x", padx=10, pady=(4, 2))
        Btn(rr, kind="orange", text="Сбросить оформление по умолчанию", command=theme_reset).pack(side="left", padx=2)
        Btn(rr, kind="red", text="Сбросить все настройки по умолчанию", command=all_reset).pack(side="left", padx=2)

        # ---------------- настройки браузера
        ttk.Label(parent, text="Настройки браузера", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=12, pady=(10, 2))
        G.v_br_auto = tk.BooleanVar(value=bool(CFG.get("br_auto", True)))
        G.v_bar = tk.BooleanVar(value=bool(CFG.get("br_bar2", False)))
        G.v_br_rem = tk.BooleanVar(value=bool(CFG.get("br_remember", True)))
        G.v_br_ask = tk.BooleanVar(value=bool(CFG.get("br_ask_dir", True)))
        G.v_br_ads = tk.BooleanVar(value=bool(CFG.get("br_adblock", True)))
        G.v_br_adv = tk.BooleanVar(value=bool(CFG.get("br_adv", True)))

        def br_opts():
            CFG["br_auto"] = bool(G.v_br_auto.get())
            CFG["br_bar2"] = bool(G.v_bar.get())
            CFG["br_remember"] = bool(G.v_br_rem.get())
            CFG["br_ask_dir"] = bool(G.v_br_ask.get())
            CFG["br_adblock"] = bool(G.v_br_ads.get())
            CFG["br_adv"] = bool(G.v_br_adv.get())
            save_settings()
        for var, text in (
                (G.v_br_auto, "Включать перевод видео сам, когда в браузере заиграло видео"),
                (G.v_bar, "Панель Video Translation над браузером: ◀ ▶ ⟳ адресная строка, ★ закладки, новая вкладка"),
                (G.v_br_rem, "Запоминать входы в аккаунты, закладки и историю (свой профиль)"),
                (G.v_br_ask, "При скачивании спрашивать, куда сохранить файл"),
                (G.v_br_ads, "Блокировать рекламу и всплывающие окна (списки фильтров как у AdBlock; реклама в видео не переводится)"),
                (G.v_br_adv, "Расширенные правила uBlock: скриптлеты, фильтры по тексту, заглушки вместо рекламных скриптов "
                             "(отключите, если какой-то сайт работает неправильно)")):
            ttk.Checkbutton(parent, text=text, variable=var, command=br_opts).pack(anchor="w", padx=12, pady=1)
        Btn(parent, text="Обновить фильтры блокировки", command=lambda: threading.Thread(
            target=lambda: ADBLOCK.load(True), daemon=True).start()).pack(anchor="w", padx=12, pady=(4, 2))

        # ---------------- настройки перевода
        ttk.Label(parent, text="Настройки перевода", font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=12, pady=(14, 2))
        G.refresh_controls = add_controls(parent, False, self, basic=False, sliders=True)
        G.v_pause_speech = tk.BooleanVar(value=bool(CFG.get("pause_speech", False)))

        def ps_opt():
            CFG["pause_speech"] = bool(G.v_pause_speech.get())
            save_settings()
        ttk.Checkbutton(parent, text="Приостанавливать видео, пока фраза не договорит (голос не перебивается)",
                        variable=G.v_pause_speech, command=ps_opt).pack(anchor="w", padx=12, pady=(6, 0))
        G.v_atmo = tk.BooleanVar(value=bool(CFG.get("atmosphere", True)))

        def atmo_opt():
            CFG["atmosphere"] = bool(G.v_atmo.get())
            save_settings()
        ttk.Checkbutton(parent, text="Оставлять звуки видео (музыку, шум, атмосферу), когда в видео никто не говорит",
                        variable=G.v_atmo, command=atmo_opt).pack(anchor="w", padx=12, pady=(2, 0))
        G.v_sep = tk.BooleanVar(value=bool(CFG.get("separate", False)))

        def sep_opt():
            CFG["separate"] = bool(G.v_sep.get())
            save_settings()
            if CFG["separate"]:
                self.ensure_sep_model_async()
        ttk.Checkbutton(parent, text="Отделять голос от музыки и шума: звуки видео остаются, вместо речи — озвучка перевода",
                        variable=G.v_sep, command=sep_opt).pack(anchor="w", padx=12, pady=(8, 0))
        tk.Label(parent, text="⚠ Увеличивает время подгрузки — рекомендуется только для мощного компьютера. "
                              "Нужна модель ~170 МБ: скачается сама при включении.", anchor="w", justify="left",
                 wraplength=460, fg="#9a4a00").pack(fill="x", padx=34, pady=(0, 2))
        Btn(parent, text="Не успевает озвучивать", command=self.show_speed_help).pack(anchor="w", padx=12, pady=2)
        Btn(parent, text="Не успевает распознавать", command=self.show_model_help).pack(anchor="w", padx=12, pady=2)
        G.v_esc = tk.BooleanVar(value=bool(CFG.get("esc_stops", True)))

        def esc_opt():
            CFG["esc_stops"] = bool(G.v_esc.get())
            save_settings()
        ttk.Checkbutton(parent, text="Esc выключает перевод (пока перевод включён, Esc не работает в других программах)",
                        variable=G.v_esc, command=esc_opt).pack(anchor="w", padx=12, pady=(8, 0))
        lab = ttk.Label(parent, text="")
        lab.pack(anchor="w", padx=12, pady=(8, 0))

        def upd(v):
            CFG["threads"] = int(float(v))
            lab.config(text="Потоки распознавания (больше — быстрее, но тяжелее): %d" % CFG["threads"])
        sc = ttk.Scale(parent, from_=2, to=12, orient="horizontal", command=upd)
        sc.set(int(CFG["threads"]))
        sc.bind("<ButtonRelease-1>", lambda e: save_settings())
        sc.pack(fill="x", padx=12, pady=(0, 10))
        upd(CFG["threads"])
        G.refresh_controls = (lambda base=G.refresh_controls: (base(), G.v_pause_speech.set(bool(CFG.get("pause_speech", False)))))
        enable_clipboard_all(parent, self.root)
        self.views.append(G)
        apply_theme(self.root)

    def ensure_sep_model_async(self):
        """Включено отделение голоса, а модели нет: скачиваем её в фоне (прогресс — на полосе загрузки)."""
        if sep_ready():
            return
        t = getattr(self, "sep_thread", None)
        if t is not None and t.is_alive():
            return
        self.sep_cancel = threading.Event()

        def run():
            try:
                download_sep(lambda tx, f: self.ui(self._on_progress, tx, f), self.sep_cancel)
                self.ui(self.set_status, "Модель разделения звука скачана ✓ Отделение голоса заработает со следующей подгрузки.")
            except Cancelled:
                self.ui(self.set_status, "Загрузка модели разделения звука отменена.")
            except Exception as e:
                self.ui(self.set_status, "Не удалось скачать модель разделения звука: %s" % e)
                log(traceback.format_exc())
        self.sep_thread = threading.Thread(target=run, daemon=True)
        self.sep_thread.start()
        self.set_status("Скачиваю модель разделения звука (~170 МБ) — прогресс на полосе загрузки.")

    def ensure_voice_async(self):
        """Выбран нейроголос, а файлов нет: скачиваем его в фоне (прогресс на полосе загрузки)."""
        if CFG["engine"] != "neural":
            return
        mid = neural_id(CFG["target"])
        if not mid or neural_ready(mid):
            return
        if self.voice_thread is not None and self.voice_thread.is_alive():
            return
        self.voice_cancel.clear()

        def run():
            try:
                download_neural(mid, lambda t, f: self.ui(self._on_progress, t, f), self.voice_cancel)
                self.ui(self.set_status, "Голос скачан ✓ Нажмите «Проверить голос».")
            except Cancelled:
                self.ui(self.set_status, "Загрузка голоса отменена.")
            except Exception as e:
                self.ui(self.set_status, "Не удалось скачать голос: %s. Пока говорит голос Windows; повторите выбор голоса." % e)
                log(traceback.format_exc())
        self.voice_thread = threading.Thread(target=run, daemon=True)
        self.voice_thread.start()
        self.set_status("Скачиваю нейроголос (~60 МБ) — прогресс на полосе загрузки.")

    def browser_open(self, text, search=None):
        try:
            self.browser.open(text, search)
            self.set_status("Встроенный браузер открыт. Включите видео — перевод начнётся сам (или нажмите F10).")
        except Exception as e:
            self.set_status("Встроенный браузер: %s" % e)
            log(traceback.format_exc())

    def vset(self, name, **kw):
        for v in list(self.views):
            try:
                getattr(v, name).config(**kw)
            except Exception:
                pass

    def vbar(self, value):
        for v in list(self.views):
            try:
                v.dl_bar["value"] = value
            except Exception:
                pass

    def pick_file(self):
        p = filedialog.askopenfilename(title="Видео или аудио", filetypes=[
            ("Видео и аудио", "*.mp4 *.mkv *.avi *.mov *.webm *.m4v *.ts *.mp3 *.m4a *.wav *.flac *.ogg"), ("Все файлы", "*.*")])
        if p:
            self.open_file(p)

    def pick_url(self):
        u = simpledialog.askstring("Ссылка", "Прямая ссылка на видео или аудио (mp4, m3u8, mp3…):", parent=self.root)
        if u:
            self.open_file(u.strip())

    def open_file(self, path):
        if not HUB.ready(CFG["whisper"]):
            self.set_status("Сначала скачайте модели (кнопка «Скачать модели»).")
            return
        if self.engine is not None or self.filesess is not None:
            self.stop()
        try:
            self.filesess = FileSession(self, path)
        except Exception as e:
            self.filesess = None
            self.set_status("Не удалось открыть проигрыватель: %s" % e)
            log(traceback.format_exc())
            return
        self.banner.on(HINT)
        if CFG.get("esc_stops"):
            self.esc_hotkey(True)
        self.set_status("Файл открыт: перевод готовится вперёд, потом видео пойдёт с переводом. F10 — окно настроек.")

    def refresh_models_state(self):
        w = os.path.exists(os.path.join(HUB.whisper_dir(CFG["whisper"]), "model.bin"))
        n = os.path.exists(os.path.join(NLLB_DIR, "model.bin"))
        self.vset("models_lbl", text=("Режим: ОНЛАЙН (скачивать ничего не нужно).   Офлайн-модели: " if online_mode() else "Режим: ОФЛАЙН.   Модели:  ") +
                  "распознавание (%s) — %s     перевод (NLLB) — %s" % (
            CFG["whisper"], "✓ скачано" if w else "✗ нет", "✓ скачано" if n else "✗ нет"))

    def _on_progress(self, text, frac):
        self.vset("dl_label", text=text)
        if frac is not None:
            self.vbar(frac * 100)

    def download(self, whisper=True, then_start=False):
        if self.dl_thread is not None and self.dl_thread.is_alive():
            self.set_status("Загрузка уже идёт — следите за полосой прогресса над журналом.")
            return
        self.dl_cancel.clear()
        self.vbar(0)

        def run():
            try:
                HUB.download(CFG["whisper"], lambda t, f: self.ui(self._on_progress, t, f), self.dl_cancel, whisper)
                mid = neural_id(CFG["target"]) if CFG["engine"] == "neural" else None
                if mid:
                    download_neural(mid, lambda t, f: self.ui(self._on_progress, t, f), self.dl_cancel)
                self.ui(self.set_status, "Модели готовы ✓ Включите видео и нажмите F10." if not then_start
                        else "Модели скачаны ✓ Включаю перевод…")
                if then_start:
                    self.ui(self.start)
            except Cancelled:
                self.ui(self.set_status, "Загрузка отменена. «Скачать модели» продолжит с того же места.")
            except Exception as e:
                self.ui(self.set_status, "Ошибка загрузки: %s. Проверьте интернет и нажмите «Скачать модели» — загрузка продолжится." % e)
                log(traceback.format_exc())
            finally:
                self.ui(self.refresh_models_state)
        self.dl_thread = threading.Thread(target=run, daemon=True)
        self.dl_thread.start()
        self.set_status("Загрузка моделей началась — прогресс показан на полосе прогресса над журналом.")

    # --- обновления: новая версия ставится ПОВЕРХ старой, модели и настройки остаются
    def on_update_btn(self):
        if self.pending_local:
            self.install_local()
        elif self.pending_update:
            self.install_update()
        else:
            self._local_scan(True)
            if not self.pending_local:
                self.check_updates(False)

    def _local_scan(self, manual=False):
        """Новая версия, скачанная из чата в «Загрузки», находится сама."""
        try:
            found = find_local_update()
        except Exception as e:
            log("поиск обновления в «Загрузках»: %s" % e)
            found = None
        if found and (not self.pending_local or found[0] > self.pending_local[0]):
            self.pending_local = found
            self.vset("btn_update", text="Установить обновление (%s)" % found[0])
            self.set_status("Найдена новая версия %s в «Загрузках». Нажмите «Установить обновление» — программа перезапустится сама." % found[0])
            if not manual and self.root.state() != "withdrawn":
                self.subs.flash("Найдено обновление Video Translation (%s). Откройте окно Video Translation и нажмите «Установить обновление»." % found[0], 8000)
        if not manual:
            self.root.after(60000, self._local_scan)

    def install_local(self, path=None):
        if self.engine is not None or self.filesess is not None:
            self.set_status("Сначала выключите перевод (Esc или кнопка «■ Стоп»), потом обновляйте.")
            return
        path = path or (self.pending_local[1] if self.pending_local else None)
        if not path:
            return
        self.set_status("Устанавливаю обновление…")

        def run():
            try:
                ver = install_local_update(path)
                log("обновление из файла установлено: %s (%s)" % (ver, path))
                self.ui(self.set_status, "Обновление %s установлено. Перезапускаю программу…" % ver)
                self.pending_local = None
                self.ui(self.root.after, 1200, self.restart_program)
            except Exception as e:
                log(traceback.format_exc())
                self.ui(self.set_status, "Не удалось установить обновление: %s" % e)
        threading.Thread(target=run, daemon=True).start()

    def update_from_file(self):
        path = filedialog.askopenfilename(parent=self.root, title="Файл обновления Video Translation (babelo-windows.zip или babelo.py)",
                                          initialdir=downloads_dir(), filetypes=[("Обновление Video Translation", "*.zip *.py"), ("Все файлы", "*.*")])
        if not path:
            return
        ver = read_update_version(path)
        if not ver:
            self.set_status("В этом файле нет обновления Video Translation.")
        elif ver <= APP_VERSION:
            self.set_status("Версия в файле (%s) не новее установленной (%s)." % (ver, APP_VERSION))
        else:
            self.install_local(path)

    def _overlay_ok(self):
        """Обновление «поверх» запустилось и проработало 20 секунд — отметка о неудачном запуске снимается."""
        try:
            os.remove(os.path.join(os.environ.get("BABELO_OVERLAY_DIR", ""), "starting.flag"))
        except OSError:
            pass

    def check_updates(self, silent=False, ask=False):
        def run():
            try:
                build, asset = check_update()
                if build > APP_BUILD and asset:
                    self.ui(self.offer_update, build, asset, silent)
                elif not silent:
                    self.ui(self.set_status, "У вас последняя версия (сборка %d)." % APP_BUILD)
                    if ask:
                        self.ui(self._say_update, "У вас последняя версия программы (сборка %d)." % APP_BUILD)
            except Exception as e:
                log("проверка обновлений: %s" % e)
                if not silent:
                    self.ui(self.set_status, "Не удалось проверить обновления: %s" % e)
                    if ask:
                        self.ui(self._say_update, "Не удалось проверить обновления: %s" % e)
        threading.Thread(target=run, daemon=True).start()

    def update_program(self):
        """Кнопка «Обновить программу» в меню 4 направлений: проверяет и, если есть новая версия, спрашивает об установке."""
        if self.pending_local:
            self.install_local()
        elif self.pending_update:
            self.offer_update(self.pending_update[0], self.pending_update[1], False)
        else:
            self.check_updates(False, ask=True)

    def _update_parent(self):
        """Окно-родитель для вопроса: работает, даже если главное окно скрыто (вопрос всегда виден поверх всех окон)."""
        top = tk.Toplevel(self.root)
        top.withdraw()
        try:
            top.attributes("-topmost", True)
        except Exception:
            pass
        return top

    def _say_update(self, text):
        top = self._update_parent()
        try:
            messagebox.showinfo("Super Translation Panacea", text, parent=top)
        finally:
            top.destroy()

    def _auto_update_tick(self):
        """Раз в 6 часов тихо проверяет, не вышла ли новая версия (если включено «Обновлять автоматически»)."""
        try:
            if CFG.get("auto_update", True):
                self.check_updates(True)
        finally:
            self.root.after(6 * 3600 * 1000, self._auto_update_tick)

    def offer_update(self, build, asset, silent):
        """Вышла новая версия: программа сама спрашивает, ставить ли её (модели и настройки сохраняются)."""
        self.pending_update = (build, asset)
        self.vset("btn_update", text="Установить обновление (сборка %d)" % build)
        self.set_status("Вышла новая версия (сборка %d, у вас %d). Нажмите «Установить обновление»." % (build, APP_BUILD))
        if self.engine is not None or self.filesess is not None:
            if not silent:
                self.set_status("Вышла новая версия (сборка %d). Сначала выключите перевод, потом обновляйте." % build)
            return
        if silent and getattr(self, "_asked_build", 0) == build:
            return                                                  # на эту версию уже спрашивали в этом запуске
        self._asked_build = build
        top = self._update_parent()
        try:
            yes = messagebox.askyesno("Super Translation Panacea", "Вышла новая версия программы (сборка %d, у вас %d).\n\n"
                                      "Обновить сейчас? Программа сама скачает обновление и перезапустится.\n"
                                      "Модели и настройки сохранятся, удалять ничего не нужно." % (build, APP_BUILD), parent=top)
        finally:
            top.destroy()
        if yes:
            self.install_update()

    def install_update(self):
        if not getattr(sys, "frozen", False):
            self.set_status("Обновление работает только в собранной программе (Super Translation Panacea.exe).")
            return
        if self.engine is not None:
            self.set_status("Сначала выключите перевод (Esc или кнопка «■ Стоп»), потом обновляйте.")
            return
        if not self.pending_update:
            self.check_updates(False)
            return
        if self.dl_thread is not None and self.dl_thread.is_alive():
            self.set_status("Загрузка уже идёт — следите за полосой прогресса «Обновление: …%» над журналом.")
            return
        build, asset = self.pending_update
        zip_path = os.path.join(tempfile.gettempdir(), "Video Translation-update-%d.zip" % build)
        self.dl_cancel.clear()
        self.vbar(0)

        def run():
            try:
                download_asset(asset, zip_path, lambda t, f: self.ui(self._on_progress, t, f), self.dl_cancel)
                self.ui(self._finish_update, zip_path)
            except Cancelled:
                self.ui(self.set_status, "Загрузка обновления отменена.")
            except Exception as e:
                self.ui(self.set_status, "Не удалось скачать обновление: %s" % e)
                log(traceback.format_exc())
        self.dl_thread = threading.Thread(target=run, daemon=True)
        self.dl_thread.start()
        self.set_status("Скачиваю обновление — прогресс показан на полосе прогресса над журналом.")

    def _finish_update(self, zip_path):
        try:
            launch_updater(zip_path)
        except Exception as e:
            self.set_status("Не удалось запустить установку обновления: %s" % e)
            return
        self.set_status("Устанавливаю обновление… Video Translation закроется, откроется чёрное окно установки (не закрывайте его) — потом программа запустится сама.")
        self.muter.restore()
        self.master.set(False)
        self.remember_all_geometry()
        save_settings()
        try:
            NEURAL.close()
        except Exception:
            pass
        self.root.after(1200, lambda: os._exit(0))

    def _tick(self):
        e = self.engine
        if self.filesess is not None:
            fs = self.filesess
            txt = "Проигрыватель: %s · фраз переведено: %d · язык файла: %s" % (fs.status, len(fs.items), fs.src_lang)
        elif e is None:
            txt = "Перевод выключен. F10 — включить. Расширение браузера: %s." % ("подключено" if BRIDGE.fresh() else "не подключено")
        else:
            if not e.listening:
                sound = "подключаюсь к звуку компьютера…"
            else:
                sound = "звук идёт" if time.time() - e.last_loud < 2 else "тихо (включите видео или музыку)"
            s = e.stats
            if self.media.available():
                player = "плеер: %s%s" % ("расширение браузера" if self.media.src == "ext" else "Windows",
                                          "" if self.media.can_seek() else ", без перемотки")
            else:
                player = "плеер не найден"
            txt = "Перевод включён · слышу: %s · %s · фраз услышано %d, распознано %d, переведено %d, озвучено %d, ошибок %d" % (
                sound, player, s["heard"], s["recognised"], s["translated"], s["spoken"], s["errors"])
        self.vset("stats_lbl", text=txt)
        self.vset("ad_info", text="%s · заблокировано запросов: %d" % (ADBLOCK.info, ADBLOCK.blocked))
        self.root.after(1000, self._tick)

    def test_voice(self):
        def run():
            com_init()
            try:
                Tts().speak(TEST_PHRASE.get(CFG["target"], TEST_PHRASE["en"]), CFG["target"], threading.Event())
                self.ui(self.set_status, "Проверка голоса выполнена. Вы слышали голос?")
            except Exception as e:
                self.ui(self.set_status, "Ошибка озвучки: %s" % e)
                log(traceback.format_exc())
        threading.Thread(target=run, daemon=True).start()

    def run(self):
        self.root.mainloop()

NEW_EXE = "Super Translation Panacea.exe"


def migrate_exe_name():
    """Файл программы раньше назывался Babelo.exe. После обновления переименовываем его в «Super Translation Panacea.exe» (ярлыки и автозапуск
    переписываются). Работающий файл переименовать нельзя, поэтому программа закрывается, маленький скрипт переименовывает
    и запускает её снова. Если не вышло — запускается прежний файл, работа не страдает."""
    if not getattr(sys, "frozen", False):
        return False
    exe = os.path.abspath(sys.executable)
    base = os.path.basename(exe)
    if base.lower() != "babelo.exe" or any(a in sys.argv for a in ("--subtitle", "--no-migrate", "--neural-worker", "--screen", "--screen-offline-worker")):
        return False
    new = os.path.join(os.path.dirname(exe), NEW_EXE)
    args = " ".join('"%s"' % a if " " in a else a for a in sys.argv[1:])
    ps = ("param([int]$P,[string]$Old,[string]$New,[string]$Extra)\n"
          "try { Wait-Process -Id $P -Timeout 30 } catch {}\n"
          "Start-Sleep -Seconds 1\n"
          "$run = $Old\n"
          "try { if (Test-Path -LiteralPath $New) { Remove-Item -Force -LiteralPath $New }; "
          "Rename-Item -LiteralPath $Old -NewName (Split-Path $New -Leaf) -ErrorAction Stop; $run = $New } catch {}\n"
          "$a = '--no-migrate'; if ($Extra) { $a = $Extra + ' --no-migrate' }\n"
          "Start-Process -FilePath $run -ArgumentList $a -WorkingDirectory (Split-Path $run)\n")
    try:
        os.makedirs(DATA, exist_ok=True)
        path = os.path.join(DATA, "rename.ps1")
        with open(path, "w", encoding="utf-8-sig") as f:
            f.write(ps)
        subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden", "-File", path,
                          "-P", str(os.getpid()), "-Old", exe, "-New", new, "-Extra", args],
                         creationflags=0x08000000, close_fds=True)
    except Exception as e:
        log("переименование программы не запущено: %s" % e)
        return False
    log("переименование файла программы: %s -> %s" % (base, NEW_EXE))
    return True


def fix_after_rename():
    """Один раз после переименования: ярлыки и автозапуск указывают на новый файл."""
    flag = os.path.join(DATA, "renamed.flag")
    if not getattr(sys, "frozen", False) or os.path.exists(flag) or os.path.basename(sys.executable).lower() == "babelo.exe":
        return
    try:
        set_autostart(bool(CFG.get("autostart", True)))
        create_shortcuts()
        with open(flag, "w") as f:
            f.write("1")
    except Exception as e:
        log("после переименования: %s" % e)


def run_subtitle_module():
    """Subtitle Voice как часть Super Translation: свой процесс и окно, но общая база — языки, переводчик NLLB, нейроголоса, папки."""
    from sv import host as svhost
    from sv import app as svapp
    threads = lambda: max(1, int(CFG.get("threads", 4)))

    def tr_download(cb):
        HUB.download(CFG.get("whisper", "small"), lambda msg, frac=None: cb(int((frac or 0) * 100)), threading.Event(), whisper=False)

    def tr_local(text, src, dst):
        HUB.load_nllb(threads())
        return HUB.translate_plain(text, src, dst)

    def n_download(mid, cb):
        download_neural(mid, lambda msg, frac=None: cb(int((frac or 0) * 100)), threading.Event())

    def n_synth(mid, text, speed_pct, out):
        speed = max(0.5, min(2.5, 1.0 + float(speed_pct) / 100.0))
        NEURAL.synth(neural_dir(mid), mid, text, speed, 1.0, max(1, threads() // 2), out)

    svhost.set_host(translator_ready=HUB.translator_ready, download_translator=tr_download, translate_local=tr_local,
                    neural_ready=neural_ready, download_neural=n_download, neural_synth=n_synth, data_dir=lambda: DATA)
    if "--launchertest" in sys.argv:                                   # проверка сборки: меню на 4 баннера и общий каталог голосов
        lines, ok = [], True
        try:
            from sv import launcher, voices
            r = tk.Tk()
            r.withdraw()
            acts = {"video": lambda: None, "subs": lambda: None, "talk": lambda: None, "screen": lambda: None}
            L = launcher.show(r, acts, "F10", lambda n: None)
            r.update()
            assert len(L.btns) == 4 and L.alive()
            L.pick("screen")                                           # ScreenTranslator готов: действие запускается, окно меню закрывается
            assert not L.alive()
            assert not L.alive()
            r.destroy()
            lines.append("OK launcher: 4 banners")
            from PIL import Image as _I, ImageDraw as _D
            from sv import screen_core as sc
            sc.set_ui_language("ru")
            assert sc.tr("live_on_btn") and sc.tr("app_title")
            assert sc.protect_names("Open YouTube settings") == ("Open {0} settings", ["YouTube"])
            _img = _I.new("RGB", (400, 160), "white")
            _D.Draw(_img).text((20, 50), "Hello world", fill="black")
            _bl = sc.Block([sc.Line("Hello world", 20, 50, 200, 85, words=[("Hello", 20, 50, 100, 85), ("world", 110, 50, 200, 85)])])
            _out = sc.render_translation(_img, [_bl], ["Привет мир"], writer=sc.Writer("ru"))
            assert _out.size == _img.size
            assert len(sc.ui_languages()) >= 45, "языки ScreenTranslator не найдены"
            assert sc.app_icon_image(32).size == (32, 32)
            assert sc.detect_lang("Hello, how are you doing today my friend?") == "en" and sc.detect_lang("Привет, как дела у тебя сегодня?") == "ru"
            sc.OFFLINE.available()                                     # без главной программы не падает
            assert "F8" not in launcher.HOTKEYS and "F9" not in launcher.HOTKEYS
            lines.append("OK ScreenTranslator: module, languages %d, render" % len(sc.ui_languages()))
            from sv import camera_tr as ct
            import cv2 as _cv2                                         # модуль камеры попал в сборку
            _t = _I.new("RGB", (900, 500), (235, 232, 225))
            _dd = _D.Draw(_t)
            for _i in range(18):
                _dd.text((20, 20 + _i * 24), "Small print text line %d: hello world 12345" % _i, fill=(30, 30, 30))
            from PIL import ImageFilter as _IF
            assert ct.sharpness(_t) > 4 * ct.sharpness(_t.filter(_IF.GaussianBlur(3))), "резкость не отличает размытый снимок"
            _j = ct.FocusJudge()
            assert [_j.feed(x) for x in (300, 310, 305, 302)][-1] == 2 and _j.feed(20) == 0
            assert [n for n, _im in ct.photo_variants(_t)] == ["orig", "flat", "hard"]
            assert ct.split_paragraphs("a\n\nb") == ["a", "b"]
            assert ct.camera_icon(48).size == (48, 48)
            _hd, _rc = sc.compose_header(_I.open(sc.resource_path("st_header.png")).convert("RGB"), 574, "normal", "Фото")
            assert _hd.size == (574, 108) and _rc[2] <= 574
            _hd2, _rc2 = sc.compose_header(_I.open(sc.resource_path("st_header.png")).convert("RGB"), 574, "active", "Фото", logo=_I.open(sc.resource_path("st_logo_new.png")).convert("RGB"))
            assert _hd2.size == (574, 108)
            try:                                                       # Windows читает мелкий текст с «фото» (если языки распознавания установлены)
                _paras, _v, _sc = ct.read_photo(_t.resize((1800, 1000)), ["en-US"])
                lines.append("OK camera OCR: variant %s, %d paragraphs, score %d" % (_v, len(_paras), _sc))
            except Exception as _e:
                lines.append("SKIP camera OCR: %s" % str(_e)[:80])
            lines.append("OK camera: cv2 %s, sharpness, focus judge, variants, header" % _cv2.__version__)
            r3 = tk.Tk()
            class _A:                                                  # заглушка окна ScreenTranslator
                root, target, ocr_tags, ui_lang = r3, "en", ["en-US"], "ru"
                smart = staticmethod(lambda parts, t: list(parts))
            ct.set_lang("ru")
            cw = ct.CameraWindow(_A, lambda im: None)                  # без камеры на сервере: окно открывается и пишет «камера не найдена»
            for _ in range(30):
                r3.update(); time.sleep(0.05)
            assert cw.win.winfo_exists() and cw.msg.get(), "окно камеры не открылось"
            lines.append("OK camera window: %s" % cw.msg.get()[:50])
            cw.close()
            rw = ct.ResultWindow(_A, _t, lambda: None)
            for _ in range(10):
                r3.update(); time.sleep(0.05)
            rw.t_src.insert("1.0", "Hello"); rw.zoom_by(1.2, text_only=True); rw.nb.select(1); r3.update(); rw.zoom_by(1.5); rw._img_wheel(type("E", (), {"delta": 120, "x": 50, "y": 50})())
            assert rw.size > 13 and rw.zoom > rw.fit * 0.99
            assert ct.translate_text(_A, "one\n\ntwo", "ru") == "one\n\ntwo"
            rw.close(); r3.destroy()
            lines.append("OK camera result window: zoom, texts")
            from sv import theme as svtheme
            rt = tk.Tk()
            rt.withdraw()
            n_looks = 0
            for stl in svtheme.STYLES:                                 # Subtitle Voice и ScreenTranslator: все стили в обоих режимах
                for dk in (False, True):
                    svtheme.apply(rt, stl, dk)
                    assert getattr(rt, "_round_imgs", None), "закруглённые кнопки и закладки не подключились"
                    assert "Pill" in str(ttk.Style(rt).layout("Green.TButton")), "кнопка не стала закруглённой"
                    b_ = sc.PillBtn(rt, "Тест", lambda: None, "green")
                    b_.config(text="Тест 2")
                    b_.destroy()
                    ib = ttk.Button(rt, text="⚙ Настройки")                 # значки из набора вместо эмодзи
                    assert str(ib.cget("image")) not in ("", "()") and ib.cget("text") == "Настройки", "значок кнопки не подключился"
                    ib.config(text="▶ Старт")
                    assert ib.cget("text") == "Старт"
                    ib.config(text="Просто текст")
                    assert ib.cget("text") == "Просто текст" and str(ib.cget("image")) in ("", "()"), "значок не снялся"
                    kb = tk.Button(rt, text="⏸ Пауза")
                    assert kb.cget("text") == "Пауза" and str(kb.cget("image")) not in ("", "()")
                    pb = launcher.PillBtn(rt, "⟳ Обновить", lambda: None, "green")
                    assert getattr(pb, "_icn", None) == "refresh", "значок PillBtn не подключился"
                    pb.set_text("Без значка")
                    for w_ in (ib, kb, pb):
                        w_.destroy()
                    n_looks += 1
            old_t, old_d = CFG.get("theme"), CFG.get("dark")
            for key in THEMES:                                         # Video Translation: все темы в обоих режимах
                for dk in (False, True):
                    CFG["theme"], CFG["dark"] = key, dk
                    apply_theme(rt)
                    n_looks += 1
            CFG["theme"], CFG["dark"] = old_t, old_d
            rt.destroy()
            lines.append("OK looks: %d style/mode combinations (Subtitle Voice, ScreenTranslator, Video Translation)" % n_looks)
            import types
            from sv import talk
            r2 = tk.Tk()
            r2.withdraw()
            fake = types.SimpleNamespace(cfg={}, langs=LANGS, save=lambda: None, ui=lambda f, *a: f(*a), log=lambda m: None,
                                         com_init=lambda: None, to16k=to16k, new_tts=lambda: None, back=lambda: None, show_main=lambda: None,
                                         transcribe=lambda a_, l: ("привет", "ru"), translate=lambda x, s, d: "hello")
            tw = talk.TalkWindow(r2, fake)
            r2.update()
            tw.set_result("привет", "hello", 0)
            tw.apply_look(2, False)
            tw.apply_look(0, True)
            for _i in range(len(talk.STYLES)):      # Talking Translator: все оформления в обоих режимах
                tw.apply_look(_i, False); tw.apply_look(_i, True)
            tw.apply_look(0, False)
            tw.swap()
            tw.add_hist("привет", "hello", "ru", "en")
            pw = tw.pill_window("test", [("a", lambda: None, None), ("b", lambda: None, "#d62839")])
            r2.update(); pw.destroy()
            r2.update()
            tw.layout(0, 500, 480); tw.layout(1, 500, 480)
            assert tw.half[0].find_withtag("micimg") and tw.half[1].find_withtag("micimg"), "микрофон не нарисован"
            tw.vol_var.set(35); tw.vol_lbl.config(text=""); tw.api.cfg["volume"] = 35; r2.update()
            assert int(tw.api.cfg["volume"]) == 35 and hasattr(tw, "vol_lbl"), "ползунок громкости не создан"
            tw.set_result("привет", "hello", 0); r2.update()
            tw.inline_edit(1, "big"); r2.update()                  # правка прямо на месте: нажатие на текст
            assert tw._ied and tw._ied["which"] == "tr", "правка на месте не открылась"
            tw._ied["w"].delete("1.0", "end"); tw._ied["w"].insert("1.0", "hi there")
            tw.close_inline(True); r2.update()
            assert tw.last["tr"] == "hi there" and tw._ied is None, "правка на месте не сохранилась"
            tw.copy_side(1); assert r2.clipboard_get() == "hi there", "копирование половины не работает"
            tw.set_result("привет", "hello", 0)
            tw.edit_dialog(); r2.update()
            for ch in tw.win.winfo_children():
                if isinstance(ch, tk.Toplevel) and ch.title() == "Исправить текст":
                    ch.destroy()
            r2.update()
            assert tw.last["tr"] == "hello" and tw.cfg["hist"] and tw.mic[0].winfo_exists() and tw.big[1].winfo_exists()
            lec = talk.Lecture(tw)
            r2.update()
            assert lec.alive()
            lec.show("Привет, мир.", "Hello, world."); lec.show("Вторая фраза.", "Second phrase."); r2.update()
            assert lec.texts() == ("Привет, мир. Вторая фраза.", "Hello, world. Second phrase."), "лекция: текст не сплошной"
            lec.show("Я иду домой.", "I am going home.", [("I", "Я"), ("going", "иду"), ("home", "домой")]); r2.update()
            _k = len(lec.pairs) - 1
            _r = lec.out.tag_ranges("s%d" % _k)
            assert _r and lec.out_tr.tag_ranges("s%d" % _k), "предложения не помечены"
            _ix = lec.out.index("%s+8c" % _r[0])                               # слово «домой»
            assert lec.highlight_at(0, _ix), "нажатие на слово не сработало"
            _h0, _h1 = lec.out.tag_ranges("hl"), lec.out_tr.tag_ranges("hl")
            assert lec.out.get(_h0[0], _h0[1]) == "домой" and lec.out_tr.get(_h1[0], _h1[1]) == "home", "подсветка пары слов неверна"
            _rt = lec.out_tr.tag_ranges("s%d" % _k)
            assert lec.highlight_at(1, lec.out_tr.index("%s+5c" % _rt[0])), "нажатие на слово перевода не сработало"
            _h0 = lec.out.tag_ranges("hl")
            assert lec.out.get(_h0[0], _h0[1]) == "иду", "обратная подсветка неверна: %r" % lec.out.get(_h0[0], _h0[1])
            assert not lec.running and not lec.q, "после нажатия на слово лекция должна стоять"
            import tempfile as _tf, wave as _wv
            from sv import lecrec as _lr
            _d = _tf.mkdtemp()
            _rc = _lr.Recorder("t", _d); _ag = _lr.Agc(0.0)
            _x, _g = _ag.apply((np.random.randn(2048) * 0.003).astype(np.float32))
            assert _g > 5 and float(np.abs(_x).max()) <= 0.98, "автоусиление не подняло тихий звук"
            _rc.write(_x, 16000); _rc.close()
            assert _wv.open(_rc.wav).getnframes() == 2048
            _mp = _rc.to_mp3()
            assert (_mp and _mp.endswith(".mp3") and os.path.getsize(_mp) > 200) or _mp is None
            lines.append("OK lecture audio: %s" % ("mp3" if _mp else "wav (no lameenc)"))
            _tp = _lr.export_txt(lec.pairs, os.path.join(_d, "l.txt"), "T", "ru", "en")
            assert "I am going home." in open(_tp, encoding="utf-8-sig").read()
            lec.listen_now(); r2.update()
            lec.new(); r2.update()
            lec.show("Привет, мир.", "Hello, world."); lec.show("Вторая фраза.", "Second phrase."); r2.update()
            lec.save(); r2.update()
            assert tw.cfg["lect"] and tw.cfg["lect"][0]["o"].startswith("Привет"), "лекция не сохранилась"
            for ch in tw.win.winfo_children():
                if isinstance(ch, tk.Toplevel) and ch.title() == "📝 Текст лекции":
                    ch.destroy()
            lec.close()
            from sv import dictation
            assert dictation.local_fix("привет  как дела ,надеюсь", "ru") == "Привет как дела, надеюсь."
            dic = dictation.Dictaphone(tw)
            r2.update()
            dic.add_text("Первая фраза."); dic.add_text("Вторая фраза."); dic.save_item()
            assert dic.get() == "Первая фраза. Вторая фраза." and tw.cfg["dict"]["items"], "диктофон: текст не накапливается"
            dic.translate(); r2.update(); dic.close()
            lines.append("OK Talking Translator: dictaphone")
            tw.close()
            r2.destroy()
            lines.append("OK Talking Translator: window, styles, lecture")
            have = voices._sherpa_keys()
            lines.append("OK shared voices list: %s" % (len(have) if have else "not received (offline fallback)"))
            for lg in ("ru", "es", "de", "fr", "it", "uk"):
                lines.append("   voices[%s] = %d" % (lg, len(voices.piper_voices_for(lg))))
            assert len(LANGS) >= 44
            lines.append("OK Video Translation languages: %d" % len(LANGS))
        except Exception:
            ok = False
            lines.append("FAIL " + traceback.format_exc())
        lines.append("LAUNCHERTEST " + ("PASSED" if ok else "FAILED"))
        try:
            with open(os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "launchertest.txt"), "w", encoding="utf-8") as f:
                f.write("\n".join(lines))
        except Exception:
            pass
        os._exit(0 if ok else 1)
    svapp.main()


def run_screen_module():
    """ScreenTranslator (4-е направление): отдельный процесс, код в sv/screen_core.py."""
    from sv import screen_core
    screen_core.main()


def main():
    if "--screen" in sys.argv or "--screen-offline-worker" in sys.argv:
        try:
            run_screen_module()
        except Exception:
            log(traceback.format_exc())
            raise
        return
    if "--subtitle" in sys.argv:                                       # модуль Subtitle Voice (отдельный процесс)
        try:
            run_subtitle_module()
        except Exception:
            log(traceback.format_exc())
            raise
        return
    if len(sys.argv) >= 3 and sys.argv[1] == "--neural-worker":      # отдельный процесс озвучки нейроголосом
        try:
            lf = open(neural_worker_log_path(), "a", buffering=1)
            os.dup2(lf.fileno(), 1)
            os.dup2(lf.fileno(), 2)
        except Exception:
            pass
        neural_worker_main(int(sys.argv[2]))
        return
    k32 = ctypes.windll.kernel32
    if migrate_exe_name():                                             # файл переименовывается в «Super Translation Panacea.exe», программа перезапустится
        return
    mutex = k32.CreateMutexW(None, False, "Video Translation_single_instance")
    if k32.GetLastError() == 183:
        try:                                                       # окно уже работающей программы — на передний план
            import requests
            try:
                requests.post("http://127.0.0.1:%d/app/menu" % LocalServer.PORT, json={}, timeout=3).raise_for_status()
            except Exception:                                      # работает старая версия без меню по ярлыку: хотя бы главное окно
                requests.post("http://127.0.0.1:%d/app/show" % LocalServer.PORT, json={}, timeout=3).raise_for_status()
            return
        except Exception:
            pass
        r = tk.Tk(); r.withdraw()
        messagebox.showinfo("Super Translation Panacea", "Super Translation Panacea уже запущен. Значок — возле часов, F10 — включить перевод.")
        return
    threading.Thread(target=fix_after_rename, daemon=True).start()
    try:
        hw_first_run()
        App().run()
    except Exception:
        log(traceback.format_exc())
        raise

if __name__ == "__main__":
    main()

