"""Профили по программам: когда активно нужное окно, сами выбираются область, режим озвучки и голос."""
import os
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

from sv import theme
from sv import voices
from sv.areas_ui import MODE_SHORT, MODE_TEXT
from sv.config import APP_TITLE, log
from sv.winfocus import foreground_info


class ProfilesMixin:
    def init_profiles(self):
        self._prof_key = None
        self._prof_capture = None          # время (monotonic), до которого ждём переключения на нужное окно
        self.root.after(1000, self._profile_tick)

    # ---- слежение за активным окном ----
    def _profile_tick(self):
        try:
            self._profile_check()
        except Exception as e:
            log(f"Профили: {e}")
        self.root.after(700, self._profile_tick)

    def _match(self, info):
        pid, exe, title = info
        best = None
        for p in self.cfg["profiles"]:
            if p.get("proc", "").lower() != exe:
                continue
            ft = p.get("title", "").strip().lower()
            if ft and ft not in title.lower():
                continue
            if best is None or len(ft) > len(best.get("title", "")):
                best = p
        return best

    def _profile_check(self):
        info = foreground_info()
        if not info or info[0] == os.getpid():
            return
        if self._prof_capture is not None:
            left = self._prof_capture - time.monotonic()
            if left > 0:
                self.prof_status.set(f"Переключитесь на нужное окно… {int(left) + 1}")
                return
            self._prof_capture = None
            self.prof_status.set("")
            self._add_profile_for(info)
            return
        if not self.cfg["profiles_on"]:
            return
        key = (info[1], info[2])
        if key == self._prof_key:
            return
        self._prof_key = key
        p = self._match(info)
        if p:
            self.apply_profile(p)

    def apply_profile(self, p):
        names = self.area_names()
        if p.get("area") in names:
            idx = names.index(p["area"])
            if idx != self.cfg["area_idx"]:
                self.select_area(idx)
        if p.get("mode") in MODE_TEXT and p["mode"] != self.cfg["sub_mode"]:
            self.cfg["sub_mode"] = p["mode"]                 # временно, на область не записываем
            self.reader.memory.clear()
        if p.get("engine") and p.get("voice"):
            self.cfg["engine"] = p["engine"]
            voices.set_voice(self.cfg, p["engine"], p["voice"])
            try:
                self.engine_var.set(p["engine"])
                self.refresh_voice_list()
            except Exception:
                pass
        self.update_ui_state()
        log(f"Применён профиль «{p.get('name', p.get('proc'))}».")

    # ---- создание профилей ----
    def add_profile_countdown(self):
        self._prof_capture = time.monotonic() + 5
        self.prof_status.set("Переключитесь на нужное окно… 5")

    def _snapshot(self):
        eng = self.cfg["engine"]
        return {"area": self.active_area()["name"], "mode": self.cfg["sub_mode"],
                "engine": eng, "voice": voices.get_voice(self.cfg, eng) or ""}

    def _add_profile_for(self, info):
        pid, exe, title = info
        if not exe:
            messagebox.showwarning(APP_TITLE, "Не удалось определить программу этого окна.")
            return
        self.show_window()
        part = simpledialog.askstring(APP_TITLE, f"Программа: {exe}\nЗаголовок окна сейчас: {title}\n\n"
                                      "Часть заголовка, по которой узнавать окно (например, YouTube).\n"
                                      "Оставьте пустым — профиль для всех окон этой программы:", parent=self.root)
        if part is None:
            return
        p = {"name": (part.strip() or exe), "proc": exe, "title": part.strip()}
        p.update(self._snapshot())
        self.cfg["profiles"] = [x for x in self.cfg["profiles"] if not (x["proc"] == exe and x.get("title", "") == p["title"])] + [p]
        self.cfg.save()
        self.refresh_profiles()
        log(f"Профиль «{p['name']}» сохранён.")

    def update_profile(self):
        i = self._prof_sel()
        if i is None:
            return
        self.cfg["profiles"][i].update(self._snapshot())
        self.cfg.save()
        self.refresh_profiles()

    def delete_profile(self):
        i = self._prof_sel()
        if i is not None:
            del self.cfg["profiles"][i]
            self.cfg.save()
            self.refresh_profiles()

    def _prof_sel(self):
        sel = self.prof_list.curselection()
        if not sel:
            messagebox.showinfo(APP_TITLE, "Выберите профиль в списке.")
            return None
        return int(sel[0])

    # ---- интерфейс ----
    def build_profiles_ui(self, parent):
        pf = ttk.LabelFrame(parent, text="Профили по программам (игра, браузер…)")
        pf.pack(fill="x", padx=8, pady=4)
        self.check(pf, "Включить профили: при смене активного окна сами выбираются область, режим и голос", "profiles_on")
        self.prof_list = tk.Listbox(pf, height=4, exportselection=False, font=("Segoe UI", 10), activestyle="none")
        theme.style_tk(self.prof_list)
        self.prof_list.pack(fill="x", padx=10, pady=(2, 4))
        row = ttk.Frame(pf)
        row.pack(fill="x", padx=10, pady=(0, 4))
        ttk.Button(row, text="➕ Добавить профиль для окна (за 5 секунд)", style="Green.TButton",
                   command=self.add_profile_countdown).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="💾 Записать текущие настройки", style="Blue.TButton", command=self.update_profile).pack(side="left", padx=(0, 6))
        ttk.Button(row, text="🗑 Удалить", style="Red.TButton", command=self.delete_profile).pack(side="left")
        self.prof_status = tk.StringVar()
        ttk.Label(pf, textvariable=self.prof_status, foreground="#b00020").pack(anchor="w", padx=10)
        ttk.Label(pf, justify="left", wraplength=540,
                  text="Как добавить: выберите нужные область, режим и голос → нажмите «Добавить профиль» → в течение 5 секунд "
                       "переключитесь на игру или вкладку браузера. Профиль запомнит эти настройки для этого окна. "
                       "«Записать текущие настройки» обновляет выбранный профиль."
                  ).pack(anchor="w", padx=10, pady=(2, 8))
        self.refresh_profiles()

    def refresh_profiles(self):
        if getattr(self, "prof_list", None) is None:
            return
        self.prof_list.delete(0, "end")
        for p in self.cfg["profiles"]:
            self.prof_list.insert("end", f"{p.get('name')} [{p.get('proc')}] → {p.get('area')}, "
                                         f"режим {MODE_SHORT.get(p.get('mode'), '?')}, голос {p.get('voice') or 'по умолчанию'}")
