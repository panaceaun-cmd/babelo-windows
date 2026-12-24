"""Вкладка «Субтитры»: сохранённые области экрана и режим озвучки для каждой."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from sv import theme
from sv import translate as tr
from sv.capture import select_region
from sv.config import APP_TITLE, log
from sv.docreader import MODES

MODE_KEYS = [k for k, _ in MODES]
MODE_TEXT = dict(MODES)
MODE_SHORT = {"orig": "1. оригинал", "keep": "2. перевод + оригинал", "replace": "3. перевод вместо оригинала",
              "word": "4. по слову", "phrase": "5. по фразам", "sent": "6. по предложениям", "all": "7. весь текст"}


LAG_TEXT = {"ask": "Предлагать выбор на экране (ускорить речь или поставить видео на паузу)",
            "faster": "Ускорять речь автоматически (если не помогло — пауза видео)",
            "pause": "Ставить видео на паузу автоматически, пока озвучка не дочитает",
            "none": "Ничего не делать"}


class AreasMixin:
    def reset_area_ocr(self):
        self.active_area().pop("ocr", None)
        self.cfg.save()
        log("Подобранные настройки распознавания области сброшены.")

    def _set_lag_action(self):
        for k, v in LAG_TEXT.items():
            if v == self.lag_var.get():
                self.cfg["lag_action"] = k
        self.schedule_save()

    # ---- данные ----
    def init_areas(self):
        cfg = self.cfg
        if cfg["sub_mode"] not in MODE_KEYS:
            cfg["sub_mode"] = "replace"
        areas = [a for a in cfg["areas"] if isinstance(a, dict) and isinstance(a.get("region"), dict)]
        if not areas:
            areas = [{"name": "Область субтитров - 1", "region": dict(cfg["region"]), "mode": cfg["sub_mode"]}]
        for a in areas:
            if a.get("mode") not in MODE_KEYS:
                a["mode"] = "replace"
        cfg["areas"] = areas
        cfg["area_idx"] = min(max(int(cfg["area_idx"]), 0), len(areas) - 1)
        self._apply_area(save=False)

    def _apply_area(self, save=True):
        a = self.cfg["areas"][self.cfg["area_idx"]]
        self.cfg["region"] = dict(a["region"])
        self.cfg["sub_mode"] = a["mode"]
        self.reader.memory.clear()
        if save:
            self.cfg.save()

    def area_names(self):
        return [a["name"] for a in self.cfg["areas"]]

    def active_area(self):
        return self.cfg["areas"][self.cfg["area_idx"]]

    # ---- действия ----
    def select_area(self, idx):
        if idx < 0 or idx >= len(self.cfg["areas"]) or idx == self.cfg["area_idx"]:
            return
        self.cfg["area_idx"] = idx
        self._apply_area()
        self.update_ui_state()
        log(f"Выбрана область: {self.active_area()['name']}")

    def set_mode(self, key):
        if key not in MODE_KEYS:
            return
        self.cfg["sub_mode"] = key
        self.active_area()["mode"] = key
        self.reader.memory.clear()
        self.schedule_save()
        self.update_ui_state()
        log("Режим озвучки: " + MODE_TEXT[key])

    def add_area(self):
        region = self._grab_region()
        if not region:
            return
        names = set(self.area_names())
        n = len(names) + 1
        while f"Область субтитров - {n}" in names:
            n += 1
        self.cfg["areas"].append({"name": f"Область субтитров - {n}", "region": region, "mode": self.cfg["sub_mode"]})
        self.cfg["area_idx"] = len(self.cfg["areas"]) - 1
        self._apply_area()
        self.update_ui_state()

    def redo_area(self):
        """Выбрать заново положение текущей области."""
        region = self._grab_region()
        if region:
            self.active_area()["region"] = region
            self._apply_area()
            self.update_ui_state()

    def rename_area(self):
        a = self.active_area()
        name = simpledialog.askstring(APP_TITLE, "Новое название области:", initialvalue=a["name"], parent=self.root)
        if name and name.strip():
            a["name"] = name.strip()[:60]
            self.cfg.save()
            self.update_ui_state()

    def delete_area(self):
        if len(self.cfg["areas"]) <= 1:
            messagebox.showinfo(APP_TITLE, "Должна остаться хотя бы одна область.")
            return
        a = self.active_area()
        if not messagebox.askyesno(APP_TITLE, f"Удалить «{a['name']}»?"):
            return
        del self.cfg["areas"][self.cfg["area_idx"]]
        self.cfg["area_idx"] = max(0, self.cfg["area_idx"] - 1)
        self._apply_area()
        self.update_ui_state()

    def _grab_region(self):
        self.busy = True
        try:
            self.root.withdraw()
            self.root.update()
            self.root.after(250)
            region = select_region(self.root)
        finally:
            self.root.deiconify()
            self.busy = False
        if region:
            log(f"Область выбрана: {region['width']}×{region['height']}")
        return region

    # ---- интерфейс ----
    def build_areas_tab(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="🎯 Субтитры")
        lf = ttk.LabelFrame(f, text="Сохранённые области субтитров (выбор мышкой сразу применяется)")
        lf.pack(fill="x", padx=8, pady=8)
        self.area_list = tk.Listbox(lf, height=6, exportselection=False, font=("Segoe UI", 11), activestyle="none")
        theme.style_tk(self.area_list)
        self.area_list.pack(fill="x", padx=10, pady=(8, 4))
        self.area_list.bind("<<ListboxSelect>>", self._on_area_list)
        row = ttk.Frame(lf)
        row.pack(fill="x", padx=10, pady=(0, 8))
        ttk.Button(row, text="➕ Добавить область", style="Green.TButton", command=self.add_area).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="🎯 Выбрать заново", style="Orange.TButton", command=self.redo_area).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="✏ Переименовать", style="Blue.TButton", command=self.rename_area).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="🗑 Удалить", style="Red.TButton", command=self.delete_area).pack(side="left")

        mf = ttk.LabelFrame(f, text="Режим озвучки для выбранной области")
        mf.pack(fill="x", padx=8, pady=4)
        self.area_mode_var = tk.StringVar()
        for k, t in MODES:
            ttk.Radiobutton(mf, text=t, value=k, variable=self.area_mode_var,
                            command=lambda: self.set_mode(self.area_mode_var.get())).pack(anchor="w", padx=10, pady=2)
        ff = ttk.LabelFrame(f, text="Размер шрифта субтитров (перевода на экране)")
        ff.pack(fill="x", padx=8, pady=4)
        sr = ttk.Frame(ff)
        sr.pack(fill="x", padx=10, pady=4)
        ttk.Label(sr, text="Размер шрифта", width=16).pack(side="left")
        self.font_var = tk.DoubleVar(value=self.cfg["overlay_font_pct"])
        ttk.Scale(sr, from_=50, to=250, variable=self.font_var, command=self._set_font).pack(side="left", fill="x", expand=True)
        self.font_lbl = ttk.Label(sr, width=6, anchor="e", text=f"{int(self.cfg['overlay_font_pct'])}%")
        self.font_lbl.pack(side="left")
        fr = ttk.Frame(ff)
        fr.pack(fill="x", padx=10, pady=(0, 8))
        ttk.Button(fr, text="Меньше", command=lambda: self._bump_font(-10)).pack(side="left", padx=(0, 6))
        ttk.Button(fr, text="Больше", command=lambda: self._bump_font(10)).pack(side="left", padx=(0, 6))
        ttk.Button(fr, text="Как у оригинала (100%)", style="Blue.TButton", command=lambda: self._bump_font(0)).pack(side="left")
        ttk.Label(ff, text="Применяется к следующей озвученной фразе. 100% = размер, как у оригинального текста.",
                  wraplength=540, justify="left").pack(anchor="w", padx=10, pady=(0, 8))
        self.build_profiles_ui(f)
        tf = ttk.LabelFrame(f, text="Распознавание текста в области")
        tf.pack(fill="x", padx=8, pady=4)
        self.check(tf, "Автоподбор масштаба и контраста (если текст распознаётся плохо; запоминается для области)", "auto_tune")
        ttk.Button(tf, text="Сбросить подобранные настройки этой области", command=self.reset_area_ocr).pack(anchor="w", padx=10, pady=(0, 8))

        lagf = ttk.LabelFrame(f, text="Если озвучка не успевает за субтитрами")
        lagf.pack(fill="x", padx=8, pady=4)
        self.lag_var = tk.StringVar(value=LAG_TEXT[self.cfg["lag_action"]] if self.cfg["lag_action"] in LAG_TEXT else LAG_TEXT["ask"])
        cb = ttk.Combobox(lagf, state="readonly", width=62, textvariable=self.lag_var, values=list(LAG_TEXT.values()))
        cb.pack(anchor="w", padx=10, pady=8)
        cb.bind("<<ComboboxSelected>>", lambda e: self._set_lag_action())
        ttk.Label(f, justify="left", wraplength=560,
                  text="Режимы 2–7 переводят на язык из вкладки «Язык и перевод» и читают голосом из вкладки «Голос». "
                       "Если язык субтитров совпадает с языком озвучки, текст просто озвучивается. "
                       "Режим также меняется быстро в главном окне под надписью «Перевод включён».").pack(anchor="w", padx=10, pady=8)

    def _set_font(self, v):
        v = max(50, min(250, int(round(float(v) / 5.0) * 5)))
        self.cfg["overlay_font_pct"] = v
        self.font_var.set(v)
        self.font_lbl.config(text=f"{v}%")
        self.schedule_save()

    def _bump_font(self, delta):
        self._set_font(100 if delta == 0 else int(self.cfg["overlay_font_pct"]) + delta)

    def _on_area_list(self, _=None):
        sel = self.area_list.curselection()
        if sel:
            self.select_area(int(sel[0]))

    def refresh_areas(self):
        """Обновить списки областей и режимов во всех местах окна."""
        names = self.area_names()
        idx = self.cfg["area_idx"]
        if getattr(self, "area_list", None) is not None:
            self.area_list.delete(0, "end")
            for i, n in enumerate(names):
                self.area_list.insert("end", ("● " if i == idx else "   ") + n)
            self.area_list.selection_clear(0, "end")
            self.area_list.selection_set(idx)
            self.area_mode_var.set(self.cfg["sub_mode"])
        if getattr(self, "hdr_area", None) is not None:
            self.hdr_area.configure(values=names)
            self.hdr_area.current(idx)
            self.hdr_mode.current(MODE_KEYS.index(self.cfg["sub_mode"]))

    def setup_indicator(self):
        ind = self.indicator
        ind.modes = [(k, t, MODE_SHORT[k]) for k, t in MODES]
        ind.get_state = lambda: (self.translation_status_text(), self.cfg["sub_mode"], not self.cfg["translate_off"])
        ind.on_pick = self.set_mode

    def translation_status_text(self):
        cfg = self.cfg
        if cfg["translate_off"]:
            return "Перевод выключен — текст читается как есть"
        if cfg["sub_mode"] == "orig":
            return "Перевод выключен — читается оригинал на своём языке"
        name = tr.LANGS.get(cfg["target_lang"], {}).get("name", cfg["target_lang"])
        return f"Перевод включён → {name}"
