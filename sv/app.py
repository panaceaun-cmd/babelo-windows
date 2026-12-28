"""
Subtitle Voice — озвучка субтитров из игр и видео.
F11 (можно сменить): первое нажатие - начать озвучку выделенной области,
второе - пауза и меню со всеми настройками.
"""
import copy
import ctypes
import os
import queue
import sys
import threading
import time
import traceback
import winsound
from pathlib import Path

import tkinter as tk
from tkinter import messagebox, ttk

from sv.config import APP_TITLE, DATA_DIR, DEFAULTS, LOG_PATH, LOG_Q, VOICES_DIR, Config, log
from sv.tts_engines import Speaker
from sv import voices
from sv.voices import download_piper_voice, piper_available
from sv.capture import Reader, ocr_available, select_region
from sv.overlay import TranslationOverlay
from sv import translate as tr
from sv.extras_ui import ExtrasMixin
from sv.tray import Tray
from sv.areas_ui import AreasMixin, MODE_KEYS, MODES
from sv.profiles_ui import ProfilesMixin
from sv.indicator import CORNERS, Indicator
from sv import i18n
from sv import theme
from sv import updater

HOTKEYS = {"F6": 0x75, "F7": 0x76, "F8": 0x77, "F9": 0x78, "F10": 0x79, "F11": 0x7A, "F12": 0x7B}
ENGINE_TEXT = [
    ("piper", "Офлайн — Piper (без интернета, без задержек)"),
    ("edge", "Онлайн — Microsoft Edge (нужен интернет)"),
    ("sapi", "Системный голос Windows (офлайн)"),
]
TEST_PHRASE ="Проверка голоса. Так будут звучать субтитры в игре."



def pb(parent, text, cmd, kind="navy", h=38, minw=110):
    """Компактная закруглённая кнопка в общем стиле программ (вместо больших прямоугольных ttk-кнопок)."""
    from sv.launcher import PillBtn
    bg = "#1b1f2e"
    try:
        st = ttk.Style()
        cls = parent.winfo_class()
        try:
            sty = parent.cget("style")
        except Exception:
            sty = ""
        bg = st.lookup(sty or cls, "background") or st.lookup(cls, "background") or st.lookup("TFrame", "background") or bg
    except Exception:
        pass
    return PillBtn(parent, text, cmd, kind, bg=bg, h=h, minw=minw)


class App(ExtrasMixin, AreasMixin, ProfilesMixin):
    def __init__(self, cfg, minimized=False, autostart=False):
        self.cfg = cfg
        if not cfg["github_repo"]:
            cfg["github_repo"] = updater.DEFAULT_REPO
        self.root = tk.Tk()
        theme.apply(self.root, cfg["ui_style"], cfg["ui_dark"])
        self.root.title(i18n.T(APP_TITLE))
        try:
            icon = Path(__file__).with_name("icon.ico")
            if icon.exists():
                self.root.iconbitmap(str(icon))
        except Exception:
            pass

        self.speaker = Speaker(cfg)
        self.speaker.apply_volume()
        self.reader = Reader(cfg, self.speaker)
        self.reader.start()
        self.indicator = Indicator(self.root)
        self.setup_indicator()
        self.overlay = TranslationOverlay(self.root)
        self.reader.on_overlay = self._overlay_from_thread
        self.speaker.on_play = self._on_speech_play
        self._hl_job = 0
        self.catalog_checked = False

        self.reading = False
        self.busy = False
        self.prev_key = False
        self.last_press = 0.0
        self.dl = None
        self.voice_keys = []
        self.save_job = None
        self.ocr_warned = False
        self.ui_q = queue.Queue()       # действия из фоновых потоков, выполняются в главном потоке

        self._reset_fullscreen_regions()
        tr.set_online(self.cfg["online_provider"], self.cfg["online_key"])
        self.init_areas()
        self.build_ui()
        self.refresh_voice_list()
        self.refresh_areas()
        self.update_ui_state()
        self.init_profiles()

        self.tray = None
        self.show_evt = None
        if "--uitest" not in sys.argv:
            self.show_evt = ctypes.windll.kernel32.CreateEventW(None, False, False, "SuperTranslation_SV_show_window")
            self.tray = Tray(lambda: self.ui_q.put(self.show_window), lambda: self.ui_q.put(self.toggle),
                             lambda: self.ui_q.put(self.quit), lambda: self.reading, lambda: self.cfg["hotkey"])
            if not self.tray.start():
                self.tray = None
        self.root.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.root.bind("<Unmap>", self._on_unmap)
        self.root.after(40, self.poll_hotkey)
        self.root.after(200, self.poll_logs)
        self.lag = {"since": None, "cool": 0.0, "paused": False, "paused_at": 0.0, "drained": None}
        self.root.after(1000, self._lag_tick)
        self.root.after(1200, self.first_run_checks)
        if minimized:
            self.root.after(100, self.hide_to_tray)
        if autostart and self.cfg["region"]:
            self.root.after(1500, self.start_reading)       # после перезапуска сразу продолжаем озвучку
        self.root.after(5000, self.watchdog)

    # ------------------------------------------------------------------ интерфейс
    def _reset_fullscreen_regions(self):
        """Области почти на весь экран (из старой кнопки «Весь экран») заменяем областью по умолчанию."""
        try:
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
            def big(r):
                return isinstance(r, dict) and r.get("width", 0) >= 0.9 * sw and r.get("height", 0) >= 0.9 * sh
            from sv.config import DEFAULTS
            for a in [self.cfg] + list(self.cfg["areas"]):
                key = "region"
                if big(a.get(key)):
                    a[key] = dict(DEFAULTS["region"])
                    log("Область «весь экран» заменена областью по умолчанию: выберите область субтитров вручную.")
        except Exception:
            pass

    def build_ui(self):
        root = self.root
        root.minsize(560, 420)
        sh = root.winfo_screenheight()
        root.geometry(f"880x{max(480, min(800, sh - 100))}")

        # вся страница прокручивается ползунком справа
        outer = ttk.Frame(root)
        outer.pack(fill="both", expand=True)
        bg = ttk.Style().lookup("TFrame", "background") or root.cget("bg")
        canvas = tk.Canvas(outer, highlightthickness=0, bd=0, bg=bg)
        vsb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        vsb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        body = ttk.Frame(canvas)
        win = canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))

        def on_wheel(e):
            try:
                if e.widget.winfo_class() in ("Text", "Listbox", "TCombobox"):
                    return
                if body.winfo_reqheight() > canvas.winfo_height():
                    canvas.yview_scroll(int(-e.delta / 120), "units")
            except Exception:
                pass

        root.bind_all("<MouseWheel>", on_wheel)

        top = ttk.Frame(body)
        top.pack(fill="x", padx=12, pady=(10, 4))
        Pl = theme.P
        YEL, BLUE, INK = Pl["head"], Pl["border"], Pl["head_fg"]
        head = tk.Frame(top, bg=YEL, highlightbackground=BLUE, highlightthickness=3)
        head.pack(fill="x", pady=(0, 8))
        hrow = tk.Frame(head, bg=YEL)
        hrow.pack(fill="x")
        base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
        try:  # торговая марка в левом верхнем углу
            self.logo_img = tk.PhotoImage(file=str(base / "logo.png")).zoom(2, 2).subsample(3, 3)     # чуть меньше
            tk.Label(hrow, image=self.logo_img, bg="white", bd=0).pack(side="left", padx=8, pady=6)
        except Exception:
            pass
        try:  # баннер Subtitle Voice
            self.banner_img = tk.PhotoImage(file=str(base / "banner.png"))
            tk.Label(hrow, image=self.banner_img, bg=YEL, bd=0).pack(side="left", expand=True, fill="x", pady=2)
        except Exception:
            tk.Label(hrow, text="🎧 " + i18n.T(APP_TITLE), bg=YEL, fg=BLUE, font=("Georgia", 22, "bold italic")).pack(side="left", padx=10)
        info = tk.Frame(head, bg=YEL)
        info.pack(fill="x", padx=12, pady=(0, 8))
        self.status_var = tk.StringVar()
        tk.Label(info, textvariable=self.status_var, bg=YEL, fg=INK, font=("Segoe UI", 12, "bold")).pack(anchor="w")
        self.trans_var = tk.StringVar()
        tk.Label(info, textvariable=self.trans_var, bg=YEL, fg=Pl["head_fg2"], font=("Segoe UI", 11, "bold")).pack(anchor="w")
        self.hdr_mode = ttk.Combobox(info, state="readonly", width=62, values=[t for _, t in MODES])
        self.hdr_mode.pack(anchor="w", pady=(2, 2))
        self.hdr_mode.bind("<<ComboboxSelected>>", lambda e: self.set_mode(MODE_KEYS[self.hdr_mode.current()]))
        self.hdr_area = ttk.Combobox(info, state="readonly", width=62)
        self.hdr_area.pack(anchor="w", pady=(0, 4))
        self.hdr_area.bind("<<ComboboxSelected>>", lambda e: self.select_area(self.hdr_area.current()))
        self.hint_var = tk.StringVar()
        tk.Label(info, textvariable=self.hint_var, bg=YEL, fg=Pl["head_hint"], wraplength=700, justify="left").pack(anchor="w")
        from sv.launcher import PillBtn
        tbg = ttk.Style().lookup("TFrame", "background") or "#1b1f2e"
        acts = ttk.Frame(top)                                     # крупные глянцевые кнопки в два столбца — как в меню Android и остальных программ
        acts.pack(fill="x")
        for c_ in (0, 1):
            acts.columnconfigure(c_, weight=1, uniform="act")

        def pill(r_, c_, text, cmd, kind):
            b_ = PillBtn(acts, text, cmd, kind, bg=tbg, h=54, minw=260)
            b_.grid(row=r_, column=c_, padx=4, pady=4, sticky="ew")
            return b_
        pill(0, 0, "◀ Назад в меню Super Translation", self.back_to_menu, "navy")
        pill(0, 1, "✖ Закрыть программу полностью", self.close_all, "red")
        self.start_btn = pill(1, 0, "▶ Начать озвучку", self.toggle, "green")
        pill(1, 1, "🎯 Выбрать область субтитров", self.pick_region, "orange")
        pill(2, 0, "📄 Читать документ…", self.open_doc_reader, "purple")
        self.region_var = tk.StringVar()
        ttk.Label(top, textvariable=self.region_var).pack(anchor="w", pady=(6, 0))

        # журнал сразу под кнопками, чтобы его было видно
        lf = ttk.LabelFrame(body, text="Журнал")
        lf.pack(fill="x", padx=12, pady=(4, 4))
        self.log_text = tk.Text(lf, height=6, wrap="word", state="disabled", font=("Consolas", 9))
        sb = ttk.Scrollbar(lf, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=sb.set)
        theme.style_tk(self.log_text)
        self.log_text.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        from sv.pilltabs import PillTabs
        nb = PillTabs(body, cols=3)                               # закладки-таблетки с картинками на всю ширину, как в Planner и на Android
        nb.pack(fill="both", expand=True, padx=12, pady=(4, 10))
        self.build_voice_tab(nb)
        self.build_areas_tab(nb)
        self.build_ocr_tab(nb)
        self.build_lang_tab(nb)
        self.build_app_tab(nb)
        self.build_update_tab(nb)

    def slider(self, parent, title, key, lo, hi, unit="", step=1, cast=int):
        row = ttk.Frame(parent)
        row.pack(fill="x", padx=10, pady=4)
        ttk.Label(row, text=title, width=22).pack(side="left")
        var = tk.DoubleVar(value=self.cfg[key])
        lbl = ttk.Label(row, width=9, anchor="e")

        def show(v):
            lbl.config(text=f"{v}{unit}")

        def on_change(_=None):
            v = round(var.get() / step) * step
            v = cast(round(v, 2)) if cast is float else cast(v)
            self.cfg[key] = v
            show(v)
            self.schedule_save()
            if key == "volume_percent":
                self.speaker.apply_volume()

        ttk.Scale(row, from_=lo, to=hi, variable=var, command=on_change).pack(side="left", fill="x", expand=True)
        lbl.pack(side="left")
        show(self.cfg[key])

    def check(self, parent, text, key, extra=None):
        var = tk.BooleanVar(value=bool(self.cfg[key]))

        def on_change():
            self.cfg[key] = bool(var.get())
            self.schedule_save()
            if extra:
                extra(bool(var.get()))

        ttk.Checkbutton(parent, text=text, variable=var, command=on_change).pack(anchor="w", padx=10, pady=3)

    def build_voice_tab(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="🔊 Голос")

        mode = ttk.LabelFrame(f, text="Режим озвучки")
        mode.pack(fill="x", padx=8, pady=8)
        self.engine_var = tk.StringVar(value=self.cfg["engine"])
        for value, text in ENGINE_TEXT:
            ttk.Radiobutton(mode, text=text, value=value, variable=self.engine_var,
                            command=self.on_engine).pack(anchor="w", padx=10, pady=3)

        vf = ttk.LabelFrame(f, text="Голос")
        vf.pack(fill="x", padx=8, pady=4)
        self.voice_lang_var = tk.StringVar()
        ttk.Label(vf, textvariable=self.voice_lang_var, wraplength=520, justify="left").pack(anchor="w", padx=10, pady=(8, 0))
        self.voice_combo = ttk.Combobox(vf, state="readonly", width=60)
        self.voice_combo.pack(anchor="w", padx=10, pady=(4, 4))
        self.voice_combo.bind("<<ComboboxSelected>>", self.on_voice)
        self.voice_status = tk.StringVar()
        ttk.Label(vf, textvariable=self.voice_status, wraplength=520, justify="left").pack(anchor="w", padx=10)
        dlrow = ttk.Frame(vf)
        dlrow.pack(fill="x", padx=10, pady=(4, 8))
        self.dl_btn = pb(dlrow, "⬇ Скачать голос", self.download_selected, "blue")
        self.dl_btn.pack(side="left")
        self.dl_bar = ttk.Progressbar(dlrow, maximum=100, length=220)
        self.dl_bar.pack(side="left", padx=10)

        sf = ttk.LabelFrame(f, text="Скорость и громкость")
        sf.pack(fill="x", padx=8, pady=4)
        self.slider(sf, "Скорость речи", "speed_percent", -50, 100, "%", step=5)
        self.slider(sf, "Громкость", "volume_percent", 0, 100, "%", step=5)

        pb(f, "▶ Проверить голос", self.test_voice, "green").pack(anchor="w", padx=8, pady=8)

    def build_ocr_tab(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="🎚 Распознавание")
        sf = ttk.LabelFrame(f, text="Чтение текста с экрана")
        sf.pack(fill="x", padx=8, pady=8)
        self.slider(sf, "Порог яркости (0 = выкл.)", "threshold", 0, 255, "", step=5)
        self.slider(sf, "Увеличение картинки", "scale", 1, 4, "×")
        self.slider(sf, "Проверка экрана, сек", "interval", 0.1, 1.0, " с", step=0.05, cast=float)
        self.slider(sf, "Мин. длина строки", "min_chars", 1, 15, "")
        self.check(sf, "Не читать имя говорящего в начале строки («Артур: …»)", "skip_speaker_name")
        self.check(sf, "Не повторять уже озвученные фразы", "dedupe")
        self.slider(sf, "Сколько фраз помнить", "dedupe_memory", 20, 1000, "", step=10)
        pb(sf, "🧹 Забыть озвученные фразы", self.forget_phrases, "navy").pack(anchor="w", padx=10, pady=(2, 8))
        ttk.Label(f, text="Если текст распознаётся с ошибками, подвигайте «Порог яркости»\n"
                          "(для белых субтитров обычно 150–210) и нажмите проверку.",
                  justify="left").pack(anchor="w", padx=12, pady=4)
        pb(f, "✔ Проверить распознавание", self.test_ocr, "green").pack(anchor="w", padx=8, pady=8)

    def build_look_frame(self, f):
        lf = ttk.LabelFrame(f, text="Оформление")
        lf.pack(fill="x", padx=8, pady=8)
        row = ttk.Frame(lf)
        row.pack(fill="x", padx=10, pady=(8, 2))
        ttk.Label(row, text="Стиль:").pack(side="left")
        names = [v["name"] for v in theme.STYLES.values()]
        self.style_combo = ttk.Combobox(row, state="readonly", width=32, values=names)
        self.style_combo.current(list(theme.STYLES).index(self.cfg["ui_style"]) if self.cfg["ui_style"] in theme.STYLES else 0)
        self.style_combo.pack(side="left", padx=8)
        self.dark_var = tk.BooleanVar(value=bool(self.cfg["ui_dark"]))
        ttk.Checkbutton(lf, text="Тёмный режим", variable=self.dark_var).pack(anchor="w", padx=10, pady=4)
        row2 = ttk.Frame(lf)
        row2.pack(fill="x", padx=10, pady=(2, 4))
        pb(row2, "✔ Применить оформление", self.apply_look, "green").pack(side="left", padx=(0, 6))
        pb(row2, "↺ Оформление по умолчанию", self.reset_look, "orange").pack(side="left")
        ttk.Label(lf, justify="left", wraplength=540,
                  text="Для применения программа перезапустится (настройки сохраняются)."
                  ).pack(anchor="w", padx=10, pady=(2, 4))
        pb(lf, "⚠ Сбросить ВСЕ настройки по умолчанию", self.reset_all, "red").pack(anchor="w", padx=10, pady=(4, 10))

    def _restart_visible(self):
        self.reader.active.clear()
        self.speaker.stop()
        self.cfg.save()
        updater.restart_app([])
        self.root.after(300, self.quit)

    def apply_look(self):
        self.cfg["ui_style"] = list(theme.STYLES)[self.style_combo.current()]
        self.cfg["ui_dark"] = bool(self.dark_var.get())
        self._restart_visible()

    def reset_look(self):
        self.cfg["ui_style"], self.cfg["ui_dark"] = "banner", False
        self._restart_visible()

    def reset_all(self):
        if not messagebox.askyesno(APP_TITLE, "Сбросить ВСЕ настройки (языки, голоса, области, профили, оформление) "
                                   "к значениям по умолчанию?\nКопия текущих настроек сохранится в config.backup.json."):
            return
        try:
            import shutil
            shutil.copy(str(DATA_DIR / "config.json"), str(DATA_DIR / "config.backup.json"))
        except Exception:
            pass
        keep = {"github_repo": self.cfg["github_repo"]}
        for k, v in DEFAULTS.items():
            self.cfg[k] = copy.deepcopy(v)
        self.cfg.update(keep)
        for k in ("translate_reset_done",):
            self.cfg[k] = True
        self._restart_visible()

    def build_app_tab(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="⚙ Программа")
        self.build_look_frame(f)
        hf = ttk.LabelFrame(f, text="Горячая клавиша")
        hf.pack(fill="x", padx=8, pady=8)
        row = ttk.Frame(hf)
        row.pack(fill="x", padx=10, pady=8)
        ttk.Label(row, text="Клавиша:").pack(side="left")
        self.hotkey_combo = ttk.Combobox(row, state="readonly", width=6, values=list(HOTKEYS))
        self.hotkey_combo.set(self.cfg["hotkey"] if self.cfg["hotkey"] in HOTKEYS else "F11")
        self.hotkey_combo.pack(side="left", padx=8)
        self.hotkey_combo.bind("<<ComboboxSelected>>", self.on_hotkey)
        self.slider(hf, "Время двойного нажатия", "double_press_sec", 0.2, 1.0, " с", step=0.05, cast=float)
        ttk.Label(hf, text="Два нажатия быстрее этого времени = свернуть и выключить озвучку.",
                  justify="left").pack(anchor="w", padx=10, pady=(0, 6))

        qf =ttk.LabelFrame(f, text="Очередь озвучки")
        qf.pack(fill="x", padx=8, pady=4)
        self.slider(qf, "Макс. строк в очереди", "max_queue", 0, 10, "")
        ttk.Label(qf, text="0 — читать всё по порядку. Если озвучка отстаёт от игры,\n"
                           "поставьте 2–3: старые строки будут пропускаться.",
                  justify="left").pack(anchor="w", padx=10, pady=(0, 6))

        of = ttk.LabelFrame(f, text="Прочее")
        of.pack(fill="x", padx=8, pady=4)
        self.check(of, "Звуковой сигнал при старте и паузе", "beep")
        self.check(of, "Показывать значок «Озвучка включена» на экране", "indicator",
                   extra=lambda _v: self.refresh_indicator())
        crow = ttk.Frame(of)
        crow.pack(fill="x", padx=10, pady=(0, 6))
        ttk.Label(crow, text="Положение значка:").pack(side="left")
        self.corner_combo = ttk.Combobox(crow, state="readonly", width=16, values=list(CORNERS.values()))
        self.corner_combo.set(CORNERS.get(self.cfg["indicator_corner"], CORNERS["top-left"]))
        self.corner_combo.pack(side="left", padx=8)
        self.corner_combo.bind("<<ComboboxSelected>>", self.on_corner)

        lgf = ttk.LabelFrame(f, text="Язык меню")
        lgf.pack(fill="x", padx=8, pady=4)
        lrow = ttk.Frame(lgf)
        lrow.pack(fill="x", padx=10, pady=8)
        names = [n for _, n in i18n.UI_LANGS]
        codes = [c for c, _ in i18n.UI_LANGS]
        self.ui_lang_combo = ttk.Combobox(lrow, state="readonly", width=20, values=names)
        self.ui_lang_combo.current(codes.index(self.cfg["ui_lang"]) if self.cfg["ui_lang"] in codes else 0)
        self.ui_lang_combo.pack(side="left")

        def on_ui_lang(_=None):
            self.cfg["ui_lang"] = codes[self.ui_lang_combo.current()]
            self.cfg.save()
            messagebox.showinfo(APP_TITLE, "Язык меню изменится после перезапуска программы.\n"
                                           "Закройте программу полностью и запустите её снова.")

        self.ui_lang_combo.bind("<<ComboboxSelected>>", on_ui_lang)

        bf = ttk.Frame(f)
        bf.pack(fill="x", padx=8, pady=10)
        pb(bf, "📂 Папка с голосами", lambda: self.open_folder(VOICES_DIR), "navy").pack(side="left")
        pb(bf, "📁 Папка настроек и журнала", lambda: self.open_folder(DATA_DIR), "navy").pack(side="left", padx=8)
        pb(bf, "✖ Закрыть программу полностью", self.close_all, "red").pack(side="right")

    # ------------------------------------------------------------------ состояние
    def _overlay_from_thread(self, rect, text):
        """Вызывается из потока чтения экрана; сама плашка рисуется в главном потоке."""
        reg = self.cfg["region"]
        if rect is None or not reg:
            self.ui_q.put(self.overlay.hide)
            return
        rl, rt, rw, rh = rect
        gl, gt = min(reg["left"], rl), min(reg["top"], rt)
        gr, gb = max(reg["left"] + reg["width"], rl + rw), max(reg["top"] + reg["height"], rt + rh)
        region = (gl, gt, gr - gl, gb - gt)          # область + плашка (режим «перевод рядом» выходит за область)
        pad = int(self.cfg["overlay_pad"])

        def show():
            if self.reading and self.cfg["overlay"]:
                self.overlay.show(rect, region, text, pad, int(self.cfg["overlay_font_pct"]))

        self.ui_q.put(show)

    def _on_speech_play(self, dur):
        """Начало озвучки фразы (поток воспроизведения): запускаем подсветку слов в плашке."""
        if not self.cfg["overlay_highlight"] or dur <= 0.2:
            return
        self.ui_q.put(lambda: self._start_highlight(dur))

    def _start_highlight(self, dur):
        self._hl_job += 1
        job = self._hl_job
        words = self.overlay.words()
        if not words or not self.overlay.visible:
            return
        weights = [len(w) + 1 for w in words]
        total = float(sum(weights))
        bounds, acc = [], 0.0
        for w in weights:
            acc += w
            bounds.append(acc / total * dur)
        t0 = time.time()

        def tick():
            if job != self._hl_job:
                return
            t = time.time() - t0
            if t >= dur:
                self.overlay.highlight(-1)
                return
            i = next((k for k, b in enumerate(bounds) if t < b), len(words) - 1)
            self.overlay.highlight(i)
            self.root.after(40, tick)

        tick()

    def forget_phrases(self):
        self.reader.memory.clear()
        log("Список озвученных фраз очищен.")

    # ---- озвучка не успевает за субтитрами ----
    LAG_N, LAG_SECONDS = 3, 2.5

    def _lag_tick(self):
        try:
            self._lag_check()
        except Exception as e:
            log(f"Контроль отставания озвучки: {e}")
        self.root.after(500, self._lag_tick)

    def _media_key(self):
        import ctypes
        u = ctypes.windll.user32
        u.keybd_event(0xB3, 0, 0, 0)          # VK_MEDIA_PLAY_PAUSE: ставит на паузу/продолжает видео в браузере и плеерах
        u.keybd_event(0xB3, 0, 2, 0)

    def _lag_check(self):
        st, now = self.lag, time.time()
        bl = self.speaker.backlog() if self.reading else 0
        if st["paused"]:
            st["drained"] = (st["drained"] or now) if bl == 0 else None
            if (st["drained"] and now - st["drained"] >= 1.5) or now - st["paused_at"] > 90 or not self.reading:
                self._resume_video()
            return
        if bl >= self.LAG_N:
            st["since"] = st["since"] or now
            if now - st["since"] >= self.LAG_SECONDS and now > st["cool"]:
                st["since"] = None
                self._on_lag()
        else:
            st["since"] = None
            if bl <= 1 and getattr(self.indicator, "offer", None) is not None:
                self.indicator.hide_offer()

    def _on_lag(self):
        act = self.cfg["lag_action"]
        st = self.lag
        if act == "none":
            return
        if act == "ask" and not (self.cfg["indicator"] and self.indicator.win is not None):
            act = "faster"                                   # значка нет - предложить негде, действуем сами
        log("Озвучка не успевает за субтитрами.")
        if act == "faster":
            if int(self.cfg["speed_percent"]) < 100:
                self._faster(15)
                st["cool"] = time.time() + 8
            else:
                self._pause_video()
        elif act == "pause":
            self._pause_video()
        else:
            self.indicator.show_offer("Озвучка не успевает за субтитрами", [
                ("⏩  Ускорить речь (+25%)", lambda: (self._faster(25), self.indicator.hide_offer())),
                ("⏸  Поставить видео на паузу, пока дочитаю", lambda: (self.indicator.hide_offer(), self._pause_video())),
                ("✖  Не предлагать минуту", lambda: self.indicator.hide_offer())])
            st["cool"] = time.time() + 45

    def _faster(self, step):
        v = min(100, int(self.cfg["speed_percent"]) + step)
        self.cfg["speed_percent"] = v
        self.schedule_save()
        log(f"Скорость речи увеличена до +{v}%")

    def _pause_video(self):
        st = self.lag
        try:
            self._media_key()
        except Exception as e:
            log(f"Не удалось поставить видео на паузу: {e}")
            return
        st.update(paused=True, paused_at=time.time(), drained=None, since=None)
        log("Видео поставлено на паузу: дочитываю озвучку.")
        self.indicator.show_offer("⏸ Видео на паузе, дочитываю озвучку…", [
            ("▶  Продолжить видео сейчас", self._resume_video)])

    def _resume_video(self):
        st = self.lag
        if not st["paused"]:
            return
        st.update(paused=False, drained=None, cool=time.time() + 10)
        try:
            self._media_key()
        except Exception as e:
            log(f"Не удалось продолжить видео: {e}")
        self.indicator.hide_offer()
        log("Видео продолжено.")

    def refresh_indicator(self):
        if not self.reading:
            self.overlay.hide()
        try:
            if self.reading and self.cfg["indicator"]:
                self.indicator.show(self.cfg["indicator_corner"])
            else:
                self.indicator.hide()
        except Exception as e:
            log(f"Значок на экране: {e}")

    def on_corner(self, _=None):
        idx = self.corner_combo.current()
        keys = list(CORNERS)
        self.cfg["indicator_corner"] = keys[idx] if 0 <= idx < len(keys) else "top-left"
        self.schedule_save()
        self.refresh_indicator()

    def _state_path(self, name):
        try:
            from sv import host
            base = str(host.data_dir())
        except Exception:
            base = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Babelo")
        return os.path.join(base, name)

    def back_to_menu(self):
        """«Назад»: окно Subtitle Voice убирается, открывается меню с выбором 4 программ."""
        from sv import host
        threading.Thread(target=host.show_launcher, daemon=True).start()
        self.win_state("closed")
        try:
            self.root.withdraw()
        except Exception:
            pass

    def publish_state(self):
        """Главная программа узнаёт, озвучивает ли Subtitle Voice прямо сейчас (меню по F10 зависит от этого)."""
        try:
            with open(self._state_path("sv_state.txt"), "w") as f:
                f.write("%d %d" % (os.getpid(), 1 if self.reading else 0))
        except Exception:
            pass

    def check_show_request(self):
        """Главная программа просит показать окно Subtitle Voice (F10, пока идёт озвучка)."""
        try:
            p = self._state_path("sv_show.flag")
            if os.path.exists(p):
                try:
                    mode = open(p).read().strip()
                except Exception:
                    mode = ""
                os.remove(p)
                if mode == "toggle" and self.root.state() == "normal" and self.root.winfo_viewable():
                    self.win_state("hidden")                       # F10 ещё раз — спрятать окно
                    self.root.withdraw()
                else:
                    self.show_window()
        except Exception:
            pass

    def update_ui_state(self):
        self.publish_state()
        self.refresh_indicator()
        key = self.cfg["hotkey"]
        if self.reading:
            self.status_var.set("● Озвучка работает")
            self.start_btn.config(text="■ Пауза и меню")
        else:
            self.status_var.set("Озвучка остановлена")
            self.start_btn.config(text="▶ Начать озвучку")
        self.trans_var.set(self.translation_status_text())
        if getattr(self, "tray", None) is not None:
            self.tray.refresh()
        self.refresh_areas()
        self.hint_var.set(f"{key} — начать озвучку, ещё раз {key} — пауза и это меню, "
                          f"двойное {key} — перезапуск программы")
        r = self.cfg["region"]
        if r:
            self.region_var.set(f"Область субтитров: {r['width']}×{r['height']} пикс. (x={r['left']}, y={r['top']})")
        else:
            self.region_var.set("Область субтитров не выбрана — нажмите «Выбрать область субтитров»")

    def schedule_save(self):
        if self.save_job:
            self.root.after_cancel(self.save_job)
        self.save_job = self.root.after(500, self.cfg.save)

    def beep(self, high):
        if not self.cfg["beep"]:
            return
        threading.Thread(target=lambda: winsound.Beep(1100 if high else 600, 90), daemon=True).start()

    # ------------------------------------------------------------------ старт / пауза
    def toggle(self):
        if self.reading:
            self.pause_reading()
        else:
            self.start_reading()

    def start_reading(self):
        if not self.cfg["region"]:
            self.show_window()
            messagebox.showinfo(APP_TITLE, "Сначала выберите область, где в игре появляются субтитры.")
            self.pick_region()
            if not self.cfg["region"]:
                return
        sources, tgt = self.needed_sources()
        problem = None
        if self.cfg["translate_off"]:
            sources = [tgt]
            log("ВНИМАНИЕ: включена галочка «Отключить перевод» (вкладка «Язык и перевод»): читается только текст на языке озвучки. "
                "Чтобы читать и переводить тексты на других языках, снимите эту галочку.")
        if not any(ocr_available(c) for c in sources):
            problem = "В Windows не установлено распознавание текста для выбранных языков."
        elif (not self.cfg["translate_off"] and any(not tr.same_language(c, tgt) and tr.pair_possible(c, tgt) for c in sources)
              and not tr.component_installed()):
            problem = "Не установлен компонент перевода."
        if problem:
            self.show_window()
            messagebox.showwarning(APP_TITLE, problem + "\n\nОткройте вкладку «Язык и перевод» и выполните пункты 1–3.")
            return
        if self.cfg["engine"] == "piper" and not piper_available(voices.get_voice(self.cfg, "piper") or "-"):
            log("Голос Piper для этого языка не скачан: звучит другой голос. Скачайте голос на вкладке «Голос».")
        self.reader.active.set()
        self.reading = True
        self.update_ui_state()
        self.beep(True)
        self.hide_to_tray()
        log("Озвучка включена.")

    def pause_reading(self):
        self.reader.active.clear()
        self.speaker.stop()
        self.reading = False
        self.update_ui_state()
        self.beep(False)
        self.show_window()
        log("Пауза.")

    def hide_and_stop(self):
        """Двойное нажатие горячей клавиши: полностью закрыть программу и автоматически запустить заново."""
        log("Перезапуск программы (двойное нажатие)…")
        self.restart_program(resume=True)

    def restart_program(self, resume=False):
        self.reader.active.clear()
        self.speaker.stop()
        try:
            self.cfg.save()
        except Exception:
            pass
        try:
            args = ["--minimized"] + (["--start"] if resume else [])
            updater.restart_app(args)
        except Exception as e:
            log(f"Не удалось перезапустить: {e}")
            return
        threading.Timer(3.0, lambda: os._exit(0)).start()     # на случай, если что-то держит процесс
        self.quit()

    def watchdog(self):
        """Проверка работоспособности: если поток распознавания завис или упал, запускаем его заново."""
        try:
            r = self.reader
            if not r.quit and (not r.is_alive() or time.time() - r.beat > 60):
                log("Распознавание перестало отвечать, перезапускаю его…")
                was_active = r.active.is_set()
                r.quit = True
                new = Reader(self.cfg, self.speaker)
                new.memory = r.memory
                new.on_overlay = r.on_overlay
                self.reader = new
                new.start()
                if was_active:
                    new.active.set()
        except Exception as e:
            log(f"Проверка работы: {e}")
        self.root.after(5000, self.watchdog)

    def hide_to_tray(self):
        """Прячем окно: на панели задач кнопки нет, значок остаётся возле часов, F11 работает."""
        self.win_state("closed")
        if self.tray is None:
            self.root.iconify()
            return
        self.root.withdraw()
        self.tray.hint_once()

    def _on_unmap(self, event):
        if event.widget is self.root and getattr(self, 'tray', None) is not None and not getattr(self, 'busy', False):
            try:
                if self.root.state() == "iconic":          # кнопка «Свернуть» тоже прячет окно в трей
                    self.root.after_idle(self.hide_to_tray)
            except Exception:
                pass

    def close_all(self):
        if messagebox.askyesno(APP_TITLE, "Закрыть программу полностью?\nОзвучка прекратится и значок возле часов исчезнет. "
                               "Чтобы просто спрятать окно, используйте крестик или «Свернуть»."):
            try:
                from sv import host
                host.quit_all()                                   # и главная программа с остальными направлениями
            except Exception:
                pass
            self.quit()

    def win_state(self, v):
        """Для главной программы: окно показано / спрятано по F10 / закрыто крестиком (тогда F10 снова даёт меню 4 программ)."""
        try:
            with open(self._state_path("win_sv.txt"), "w") as f:
                f.write(v)
        except Exception:
            pass

    def show_window(self):
        self.win_state("shown")
        self.root.deiconify()
        self.root.lift()
        self.root.attributes("-topmost", True)
        self.root.after(400, lambda: self.root.attributes("-topmost", False))
        try:
            self.root.focus_force()
        except Exception:
            pass

    def poll_hotkey(self):
        vk = HOTKEYS.get(self.cfg["hotkey"], 0x7A)
        down = bool(ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000)
        if down and not self.prev_key and not self.busy:
            now = time.monotonic()
            if now - self.last_press < float(self.cfg["double_press_sec"]):
                self.last_press = 0.0
                self.hide_and_stop()          # двойное нажатие: свернуть и не озвучивать
            else:
                self.last_press = now
                self.toggle()
        self.prev_key = down
        if self.show_evt and ctypes.windll.kernel32.WaitForSingleObject(self.show_evt, 0) == 0:
            self.show_window()                 # вторая копия программы просит показать окно первой
        self.root.after(40, self.poll_hotkey)

    def on_hotkey(self, _=None):
        self.cfg["hotkey"] = self.hotkey_combo.get()
        self.schedule_save()
        self.update_ui_state()

    def pick_region(self):
        self.busy = True
        try:
            self.root.withdraw()
            self.root.update()
            self.root.after(250)
            region = select_region(self.root)
            if region:
                self.cfg["region"] = region
                self.active_area()["region"] = dict(region)
                self.cfg.save()
                log(f"Область выбрана: {region['width']}×{region['height']}")
        finally:
            self.root.deiconify()
            self.update_ui_state()
            self.busy = False

    # ------------------------------------------------------------------ голоса
    def on_engine(self):
        self.cfg["engine"] = self.engine_var.get()
        self.schedule_save()
        self.refresh_voice_list()
        if self.cfg["engine"] == "piper":
            self.speaker.warmup()

    def open_doc_reader(self):
        w = getattr(self, "doc_win", None)
        try:
            if w and w.win.winfo_exists():
                w.win.lift()
                return
        except Exception:
            pass
        if self.reading:
            self.pause_reading()    # остановить чтение субтитров, чтобы озвучка не смешивалась
        from sv.docreader import DocWindow
        self.doc_win = DocWindow(self)
        self.doc_win.open_file()

    def target_lang(self):
        t = self.cfg["target_lang"]
        return t if t in tr.LANGS else "ru"

    def refresh_voice_list(self):
        eng = self.cfg["engine"]
        lang = self.target_lang()
        self.voice_lang_var.set(f"Язык озвучки: {tr.LANGS[lang]['name']} (меняется на вкладке «Язык и перевод»)")
        if eng == "piper":
            items = voices.piper_voices_for(lang)
            self.voice_keys = [k for k, _ in items] or [""]
            labels = [voices.piper_label(k, v) for k, v in items] or ["(для этого языка нет голосов Piper)"]
        elif eng == "edge":
            items = voices.edge_voices_for(lang)
            self.voice_keys = [n for n, _ in items]
            labels = [lab for _, lab in items]
        else:
            names = voices.sapi_matches(lang, voices.list_sapi_voices())
            self.voice_keys = names or [""]
            labels = names or ["(голоса Windows не найдены)"]
        self.voice_combo["values"] = labels
        current = voices.get_voice(self.cfg, eng, lang)
        idx = self.voice_keys.index(current) if current in self.voice_keys else 0
        self.voice_combo.current(idx)
        if self.voice_keys[idx] and self.voice_keys[idx] != current:
            self.on_voice()
        self.update_voice_status()
        self.refresh_catalogs_async()

    def refresh_catalogs_async(self):
        """Один раз за запуск обновляет списки голосов Piper и Edge с серверов."""
        if self.catalog_checked:
            return
        self.catalog_checked = True

        def work():
            changed = voices.refresh_piper_catalog()
            changed = voices.refresh_edge_catalog() or changed
            if changed:
                self.ui_q.put(self.refresh_voice_list)

        threading.Thread(target=work, daemon=True).start()

    def on_voice(self, _=None):
        idx = self.voice_combo.current()
        if idx < 0 or idx >= len(self.voice_keys) or not self.voice_keys[idx]:
            return
        eng = self.cfg["engine"]
        voices.set_voice(self.cfg, eng, self.voice_keys[idx])
        self.schedule_save()
        self.update_voice_status()
        if eng == "piper":
            self.speaker.warmup()

    def update_voice_status(self):
        eng = self.cfg["engine"]
        if eng == "piper":
            key = voices.get_voice(self.cfg, "piper")
            info = voices.piper_catalog().get(key) or {}
            if not key:
                self.voice_status.set("Для этого языка нет офлайн-голосов Piper. Выберите режим Edge (онлайн) или голос Windows.")
                self.dl_btn.pack_forget()
                self.dl_bar.pack_forget()
                return
            if piper_available(key):
                self.voice_status.set("Голос скачан. Работает полностью без интернета.")
                self.dl_btn.state(["disabled"])
            else:
                self.voice_status.set("Голос ещё не скачан. Нажмите «Скачать голос» (один раз, нужен интернет).")
                self.dl_btn.state(["!disabled"])
            mb = info.get("size", 0) // 1048576
            self.dl_btn.config(text=f"Скачать голос (≈{mb} МБ)" if mb else "Скачать голос")
            self.dl_btn.pack(side="left")
            self.dl_bar.pack(side="left", padx=10)
        else:
            self.dl_btn.pack_forget()
            self.dl_bar.pack_forget()
            if eng == "edge":
                self.voice_status.set("Нужен интернет. Если связи нет, включится офлайн-голос (если он скачан).")
            else:
                self.voice_status.set("Качество ниже, чем у Piper, зато ничего скачивать не нужно. "
                                      "Голоса для других языков устанавливаются в настройках Windows.")

    def download_selected(self):
        if self.cfg["engine"] != "piper":
            return
        key = voices.get_voice(self.cfg, "piper")
        if not key or (self.dl and not self.dl["done"]):
            return
        self.dl = {"key": key, "pct": 0, "done": False, "error": None}
        self.dl_btn.state(["disabled"])
        log(f"Скачиваю голос «{key}»…")
        dl = self.dl

        def work():
            try:
                download_piper_voice(key, lambda p: dl.__setitem__("pct", p))
            except Exception as e:
                dl["error"] = str(e)
            dl["done"] = True

        threading.Thread(target=work, daemon=True).start()
        self.poll_download()

    def poll_download(self):
        d = self.dl
        if not d:
            return
        self.dl_bar["value"] = d["pct"]
        if not d["done"]:
            self.root.after(200, self.poll_download)
            return
        if d["error"]:
            log(f"Не удалось скачать голос: {d['error']}")
            messagebox.showerror(APP_TITLE, f"Не удалось скачать голос.\nПроверьте интернет и попробуйте снова.\n\n{d['error']}")
        else:
            log("Голос скачан.")
            self.speaker.warmup()
        self.refresh_voice_list()

    def test_voice(self):
        self.speaker.stop()
        self.speaker.say(tr.LANGS[self.target_lang()]["sample"])

    # ------------------------------------------------------------------ распознавание
    def test_ocr(self):
        if not self.cfg["region"]:
            messagebox.showinfo(APP_TITLE, "Сначала выберите область субтитров.")
            return
        try:
            while True:
                self.reader.test_q.get_nowait()
        except queue.Empty:
            pass
        self.test_wait = 0
        self.reader.test_flag.set()
        self.root.after(300, self.poll_test_ocr)

    def poll_test_ocr(self):
        try:
            text = self.reader.test_q.get_nowait()
        except queue.Empty:
            self.test_wait += 1
            if self.test_wait < 20:
                self.root.after(300, self.poll_test_ocr)
            else:
                messagebox.showwarning(APP_TITLE, "Нет ответа от распознавания. Подробности в журнале.")
            return
        messagebox.showinfo(APP_TITLE, f"Распознанный текст:\n\n{text}")

    # ------------------------------------------------------------------ прочее
    def on_autostart(self, enabled):
        try:
            from sv.install_helper import set_autostart
            set_autostart(enabled)
            log("Автозапуск включён." if enabled else "Автозапуск выключен.")
        except Exception as e:
            log(f"Не удалось изменить автозапуск: {e}")

    def open_folder(self, path):
        try:
            Path(path).mkdir(parents=True, exist_ok=True)
            os.startfile(str(path))
        except Exception as e:
            log(f"Не удалось открыть папку: {e}")

    def poll_logs(self):
        self.check_show_request()
        lines = []
        try:
            while True:
                lines.append(LOG_Q.get_nowait())
        except Exception:
            pass
        if lines:
            lines = [i18n.T_log(x) for x in lines]
            self.log_text.configure(state="normal")
            self.log_text.insert("end", "\n".join(lines) + "\n")
            total = int(self.log_text.index("end-1c").split(".")[0])
            if total > 300:
                self.log_text.delete("1.0", f"{total - 300}.0")
            self.log_text.see("end")
            self.log_text.configure(state="disabled")
        try:                                   # действия из фоновых потоков (обновления, перевод)
            while True:
                self.ui_q.get_nowait()()
        except queue.Empty:
            pass
        cap = self.reader.ocr_missing_cap
        if cap and cap != self.ocr_warned:
            self.ocr_warned = cap
            self.show_window()
            messagebox.showwarning(
                APP_TITLE,
                "В Windows не установлено распознавание текста для выбранных языков.\n\n"
                "Откройте вкладку «Язык и перевод» и нажмите пункт 1, либо в PowerShell "
                "от имени администратора выполните:\n"
                f'Add-WindowsCapability -Online -Name "Language.OCR~~~{cap}~~~0.0.1.0"\n\n'
                "Затем перезапустите программу.",
            )
        self.root.after(200, self.poll_logs)

    def first_run_checks(self):
        if self.cfg["check_updates"] and self.cfg["github_repo"]:
            self.check_updates(False)
        if self.cfg["engine"] == "piper":
            key = voices.get_voice(self.cfg, "piper")
            if key and piper_available(key):
                self.speaker.warmup()
            elif key:
                self.show_window()
                if messagebox.askyesno(
                    APP_TITLE,
                    "Для офлайн-озвучки нужно один раз скачать голос "
                    f"«{(voices.piper_catalog().get(key) or {}).get('name', key)}».\nСкачать сейчас?",
                ):
                    self.download_selected()

    def quit(self):
        try:
            os.remove(self._state_path("sv_state.txt"))
        except Exception:
            pass
        try:
            if self.tray is not None:
                self.tray.stop()
            self.reader.quit = True
            self.reader.active.clear()
            self.cfg.save()
            self.indicator.destroy()
            self.overlay.destroy()
            self.speaker.close()
        finally:
            self.root.destroy()

    def run(self):
        self.root.mainloop()


def handle_crash(exc_type, exc, tb):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    log("КРИТИЧЕСКАЯ ОШИБКА:\n" + text)
    try:
        messagebox.showerror(APP_TITLE, f"Произошла ошибка. Подробности в файле:\n{LOG_PATH}\n\n{exc}")
    except Exception:
        pass


def selftest():
    """Проверка сборки: компонент перевода встроен и загружается. Результат пишется в selftest.txt рядом с программой."""
    lines = []
    ok = True
    for name in ("ctranslate2", "sentencepiece", "sherpa_onnx", "langdetect", "mss", "pygame"):
        try:
            __import__(name)
            lines.append("OK " + name)
        except Exception as e:
            ok = False
            lines.append(f"FAIL {name}: {e!r}")
    try:
        assert len(tr.LANGS) >= 44 and all(v["nllb"] for v in tr.LANGS.values())
        assert tr.pair_possible("es", "ru") and tr.same_language("ru", "ru")
        lines.append("OK shared language base: %d languages" % len(tr.LANGS))
    except Exception as e:
        ok = False
        lines.append(f"FAIL language base: {e!r}")
    try:
        from sv import capture
        spoken = []
        class _Sp:
            def say(self, text, lang=None, *a, **k):
                spoken.append((text, lang))
        r = capture.Reader.__new__(capture.Reader)
        r.speaker = _Sp()
        r._unit_txt, r._unit_gen = {}, 0
        capture.translate_text = lambda t, a, b: "<" + t + ">"
        r._say_units("Hello big world. Bye", "<all>", "en", "ru", "word")
        assert spoken[:4] == [("Hello", "en"), ("<Hello>", "ru"), ("big", "en"), ("<big>", "ru")], spoken
        spoken.clear()
        r._say_units("Hello big world. Bye", "<all>", "en", "ru", "sent")
        assert [s[0] for s in spoken] == ["Hello big world.", "<Hello big world.>", "Bye", "<Bye>"], spoken
        spoken.clear()
        r._say_units("Hello big world. Bye", "<all>", "en", "ru", "all")
        assert spoken == [("Hello big world. Bye", "en"), ("<all>", "ru")], spoken
        lines.append("OK say_units modes")
    except Exception as e:
        ok = False
        lines.append(f"FAIL say_units: {e!r}")
    try:
        from sv.indicator import Indicator
        import tkinter as _tk
        _r = _tk.Tk()
        _i = Indicator(_r)
        _i.modes = [("orig", "Оригинал", "1"), ("keep", "Перевод", "2")]
        _i.get_state = lambda: ("Перевод включён → Русский", "keep", True)
        _i.show("top-left")
        _i.show_offer("test", [("a", lambda: None)])
        _i.hide_offer()
        _i.open_menu()
        assert _i.popup is not None
        _i.close_menu()
        _i.destroy()
        _r.destroy()
        lines.append("OK indicator menu")
    except Exception as e:
        ok = False
        lines.append(f"FAIL indicator menu: {e!r}")
    try:
        sc = updater.restart_script(["--minimized", "--start"])
        assert "--minimized --start" in sc and "start \"\"" in sc and "tasklist" in sc, sc
        lines.append("OK restart script")
    except Exception as e:
        ok = False
        lines.append(f"FAIL restart script: {e!r}")
    try:
        from sv import tessocr
        from PIL import Image, ImageDraw, ImageFont
        assert tessocr.available("es"), "tesseract spa not bundled"
        im = Image.new("RGB", (900, 120), "white")
        ImageDraw.Draw(im).text((20, 30), "Operador de plataformas elevadoras móvil", fill="black",
                                font=ImageFont.truetype("arial.ttf", 44))
        txt, bb = tessocr.TessEngine("es").recognize(im)
        assert "plataformas" in txt.lower() and bb, repr((txt, tessocr.LAST))
        lines.append("OK tesseract spa: " + txt)
    except Exception as e:
        ok = False
        lines.append(f"FAIL tesseract: {e!r}")
    try:
        assert tr._fix_caps("FORMACIÓN ACADEMICA") == "Formación academica"
        assert tr._fix_caps("Hola Mundo") == "Hola Mundo"
        assert tr._dedupe("a " + "ИНД " * 30 + "b") == "a ИНД b", tr._dedupe("a " + "ИНД " * 30 + "b")
        assert tr._dedupe("x y x y x y x y z") == "x y z"
        assert tr._dedupe("да да нет") == "да да нет"
        lines.append("OK translate guards")
    except Exception as e:
        ok = False
        lines.append(f"FAIL translate guards: {e!r}")
    try:
        import pystray  # noqa
        from sv.tray import Tray as _T, _icon_path
        assert _icon_path() is not None, "icon.ico not found"
        lines.append("OK tray imports")
    except Exception as e:
        ok = False
        lines.append(f"FAIL tray: {e!r}")
    try:
        sent = []
        def fake(url, data=None, headers=None, timeout=7):
            sent.append(url)
            if "translate_a" in url:
                return '[[["Привет, ","Hello, ",null,null,10],["мир","world",null,null,10]],null,"en"]'
            if "deepl" in url:
                return '{"translations":[{"text":"Привет"}]}'
            raise OSError("no network")
        old = tr._http
        tr._http = fake
        tr.set_online("google")
        assert tr._translate_online("Hello, world", "en", "ru") == "Привет, мир"
        tr.set_online("deepl", "k:fx")
        assert tr._translate_online("Hello!", "en", "ru") == "Привет" and "api-free" in sent[-1]
        tr.set_online("gcloud", "k")
        assert tr._translate_online("Hello again", "en", "ru") is None and tr._online_fail_until > 0   # ошибка сети -> откат на офлайн
        tr._http = old
        tr.set_online("offline")
        lines.append("OK online translate")
    except Exception as e:
        ok = False
        lines.append(f"FAIL online translate: {e!r}")
    try:
        from sv.capture import text_quality
        good = text_quality("Operador de plataformas elevadoras móvil, teórico-práctico", "es")
        bad = text_quality("Pexum O3ByuKu 4na C UuTaTb OpuruHan Ha azbike", "es")
        assert good > 0.72 > bad and good - bad > 0.2, (good, bad)
        lines.append(f"OK text_quality {good:.2f}/{bad:.2f}")
    except Exception as e:
        ok = False
        lines.append(f"FAIL text_quality: {e!r}")
    try:
        from sv.profiles_ui import ProfilesMixin
        class _F(ProfilesMixin):
            cfg = {"profiles": [{"proc": "chrome.exe", "title": "", "name": "any"},
                                {"proc": "chrome.exe", "title": "YouTube", "name": "yt"}]}
        f = _F()
        assert f._match((1, "chrome.exe", "Video - YouTube - Chrome"))["name"] == "yt"
        assert f._match((1, "chrome.exe", "Gmail"))["name"] == "any"
        assert f._match((1, "game.exe", "x")) is None
        from sv.winfocus import foreground_info
        foreground_info()
        lines.append("OK profiles match")
    except Exception as e:
        ok = False
        lines.append(f"FAIL profiles: {e!r}")
    try:
        from sv import ocrtests, tessocr
        assert str(tessocr.user_data_dir()).endswith("tessdata")
        okr, mean = ocrtests.run(lines.append)
        if not okr:
            ok = False
            lines.append(f"FAIL ocr regression: mean {mean:.2f}")
    except Exception as e:
        ok = False
        lines.append(f"FAIL ocr regression: {e!r}")
    try:
        from sv import theme as _th
        import tkinter as _tk
        _r = _tk.Tk()
        for sty in _th.STYLES:
            for dk in (False, True):
                _th.apply(_r, sty, dk)
                assert _th.P["bg"] and _th.P["heading"]
        _r.destroy()
        lines.append("OK themes")
    except Exception as e:
        ok = False
        lines.append(f"FAIL themes: {e!r}")
    lines.append("SELFTEST " + ("PASSED" if ok else "FAILED"))
    try:
        Path(sys.executable).with_name("selftest.txt").write_text("\n".join(lines), encoding="utf-8")
    except Exception:
        pass
    os._exit(0 if ok else 1)


def uitest_finish(ok, text):
    """Проверка запуска окна (для сборки): пишет результат рядом с программой и завершает процесс."""
    try:
        Path(sys.executable).with_name("uitest.txt").write_text(("UITEST PASSED" if ok else "UITEST FAILED") + "\n" + text, encoding="utf-8")
    except Exception:
        pass
    os._exit(0 if ok else 1)


def show_update_failure():
    """Если прошлое обновление не удалось, сообщаем причину и ссылку на установщик."""
    f = DATA_DIR / "update_failed.txt"
    try:
        if f.exists():
            code = f.read_text(encoding="utf-8", errors="replace").strip()
            f.unlink()
            messagebox.showwarning(APP_TITLE, f"Обновление не удалось (код {code}). Программа осталась прежней версии.\n\n"
                "Скачайте установщик и запустите его:\nhttps://github.com/pugachej3-lang/subtitlevoice-windows/releases/latest/download/SubtitleVoice_Setup.exe")
    except Exception:
        pass


def main():
    if "--selftest" in sys.argv:
        selftest()
    uitest = "--uitest" in sys.argv
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # координаты в реальных пикселях
    except Exception:
        pass

    # только одна копия программы
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "SuperTranslation_SV_single_instance" + ("_ui" if uitest else ""))
    if ctypes.windll.kernel32.GetLastError() == 183:
        try:                                           # просим первую копию показать своё окно
            ev = ctypes.windll.kernel32.OpenEventW(0x0002, False, "SuperTranslation_SV_show_window")
            if ev:
                ctypes.windll.kernel32.SetEvent(ev)
                return
        except Exception:
            pass
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(APP_TITLE, "Программа уже запущена. Нажмите F11 или найдите её значок возле часов.")
        return

    sys.excepthook = handle_crash
    threading.excepthook = lambda args: handle_crash(args.exc_type, args.exc_value, args.exc_traceback)

    cfg = Config.load()
    if cfg["ui_lang"] not in [c for c, _ in i18n.UI_LANGS]:
        cfg["ui_lang"] = "ru"                      # меню на русском по умолчанию; язык меняется во вкладке «Программа»
        if not uitest:
            cfg.save()
    i18n.install(cfg["ui_lang"])
    if uitest:
        def fail(t, v, tb):
            uitest_finish(False, "".join(traceback.format_exception(t, v, tb)))
        sys.excepthook = fail
        threading.excepthook = lambda a: fail(a.exc_type, a.exc_value, a.exc_traceback)
    app = App(cfg, minimized="--minimized" in sys.argv, autostart="--start" in sys.argv)
    if uitest:
        app.root.report_callback_exception = fail
        app.root.after(3000, lambda: uitest_finish(True, "window created and ran 3 seconds"))
    else:
        app.root.report_callback_exception = handle_crash
        app.root.after(1500, show_update_failure)
    app.run()
    del mutex


if __name__ == "__main__":
    main()
