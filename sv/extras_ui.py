"""Вкладки «Язык и перевод» и «Обновления» (подмешивается в главное окно)."""
import math
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from sv import i18n
from sv import translate as tr
from sv import updater
from sv import host
from sv import tessocr
from sv.capture import ocr_available, ocr_kind, ocr_native
from sv.voices import download_piper_voice, get_voice, piper_available
from sv.config import APP_TITLE, VERSION, log


class ExtrasMixin:
    # ------------------------------------------------------------------ вкладка «Язык и перевод»
    def on_online(self):
        for k, v in tr.ONLINE_PROVIDERS:
            if v == self.online_var.get():
                self.cfg["online_provider"] = k
        self.cfg["online_key"] = self.online_key_var.get().strip()
        tr.set_online(self.cfg["online_provider"], self.cfg["online_key"])
        self.schedule_save()

    def test_online(self):
        self.on_online()
        if self.cfg["online_provider"] == "offline":
            messagebox.showinfo(APP_TITLE, "Выбран офлайн-перевод: проверять нечего.")
            return
        tgt = self.cfg["target_lang"] if self.cfg["target_lang"] != "en" else "ru"

        def work():
            try:
                tr._online_fail_until = 0.0
                out = tr._online_chunk("Hello, how are you?", "en", tgt)
                msg = f"Онлайн-перевод работает: Hello, how are you? → {out}"
            except Exception as ex:
                msg = f"Онлайн-перевод не работает: {type(ex).__name__}: {ex}\nБудет использоваться офлайн-перевод."
            self.ui_q.put(lambda: messagebox.showinfo(APP_TITLE, msg))
        threading.Thread(target=work, daemon=True).start()

    def build_lang_tab(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="🌐 Язык и перевод")

        lf = ttk.LabelFrame(f, text="Языки")
        lf.pack(fill="x", padx=8, pady=6)
        r1 = ttk.Frame(lf)
        r1.pack(fill="x", padx=10, pady=(8, 2))
        ttk.Label(r1, text="Язык субтитров в игре:", width=28).pack(side="left")
        self.src_codes = ["auto"] + tr.OCR_LANGS
        self.src_combo = ttk.Combobox(r1, state="readonly", width=30,
                                      values=["Автоопределение"] + [tr.LANGS[c]["name"] for c in tr.OCR_LANGS])
        cur = self.cfg["source_lang"] if self.cfg["source_lang"] in self.src_codes else "auto"
        self.src_combo.current(self.src_codes.index(cur))
        self.src_combo.pack(side="left")
        self.src_combo.bind("<<ComboboxSelected>>", self.on_src)

        r2 = ttk.Frame(lf)
        r2.pack(fill="x", padx=10, pady=(2, 4))
        ttk.Label(r2, text="Переводить и озвучивать на:", width=28).pack(side="left")
        self.tgt_codes = tr.ALL_LANGS
        self.tgt_combo = ttk.Combobox(r2, state="readonly", width=30,
                                      values=[tr.LANGS[c]["name"] for c in self.tgt_codes])
        tgt = self.cfg["target_lang"] if self.cfg["target_lang"] in tr.LANGS else "ru"
        self.tgt_combo.current(self.tgt_codes.index(tgt))
        self.tgt_combo.pack(side="left")
        self.tgt_combo.bind("<<ComboboxSelected>>", self.on_tgt)

        ttk.Label(lf, justify="left", wraplength=560,
                  text="Если субтитры уже на выбранном языке, они остаются как есть и просто озвучиваются. "
                       "Если на другом языке, программа переводит их офлайн, закрывает оригинал чёрной плашкой "
                       "с переводом и озвучивает перевод."
                  ).pack(anchor="w", padx=10, pady=(0, 8))
        self.check(lf, "Отключить перевод (только озвучивать субтитры как есть, ничего не менять на экране)", "translate_off",
                   extra=lambda _v: self.on_overlay_toggle())
        self.check(lf, "Закрывать оригинал чёрной плашкой с переводом (режим «Окно без рамки»)", "overlay",
                   extra=lambda _v: self.on_overlay_toggle())

        self.check(lf, "Подсвечивать жёлтым слова, которые озвучиваются", "overlay_highlight")

        of = ttk.LabelFrame(f, text="Источник перевода")
        of.pack(fill="x", padx=8, pady=4)
        self.online_var = tk.StringVar(value=dict(tr.ONLINE_PROVIDERS).get(self.cfg["online_provider"], tr.ONLINE_PROVIDERS[0][1]))
        oc = ttk.Combobox(of, state="readonly", width=56, textvariable=self.online_var, values=[v for _, v in tr.ONLINE_PROVIDERS])
        oc.pack(anchor="w", padx=10, pady=(8, 4))
        oc.bind("<<ComboboxSelected>>", lambda e_: self.on_online())
        kr = ttk.Frame(of)
        kr.pack(fill="x", padx=10, pady=2)
        ttk.Label(kr, text="Ключ (DeepL / Google Cloud):", width=28).pack(side="left")
        self.online_key_var = tk.StringVar(value=self.cfg["online_key"])
        ke = ttk.Entry(kr, textvariable=self.online_key_var, width=40, show="•")
        ke.pack(side="left")
        ke.bind("<KeyRelease>", lambda e_: self.on_online())
        ke.bind("<Control-KeyPress>", lambda ev: (ke.event_generate("<<Paste>>"), "break")[1] if ev.keycode == 86 else None)
        ttk.Button(kr, text="✔ Проверить", command=self.test_online).pack(side="left", padx=8)
        ttk.Label(of, justify="left", wraplength=560,
                  text="Онлайн-перевод заметно точнее офлайн-перевода (особенно с испанского). Текст субтитров отправляется "
                       "на сервер выбранной службы. Без интернета, при ошибке ключа или лимите программа сама на 30 секунд "
                       "переходит на офлайн-перевод. Ключ хранится только на вашем компьютере."
                  ).pack(anchor="w", padx=10, pady=(2, 8))

        af = ttk.LabelFrame(f, text="Автоопределение: какие языки могут встречаться в игре")
        af.pack(fill="x", padx=8, pady=4)
        box = ttk.Frame(af)
        box.pack(fill="x", padx=10, pady=6)
        self.cand_list = tk.Listbox(box, selectmode="multiple", height=5, exportselection=False, width=44)
        sb = ttk.Scrollbar(box, command=self.cand_list.yview)
        self.cand_list.configure(yscrollcommand=sb.set)
        self.cand_list.pack(side="left")
        sb.pack(side="left", fill="y")
        for i, c in enumerate(tr.OCR_LANGS):
            self.cand_list.insert("end", i18n.T(tr.LANGS[c]["name"]))
            if c in self.cfg["auto_candidates"]:
                self.cand_list.selection_set(i)
        self.cand_list.bind("<<ListboxSelect>>", self.on_cands)
        ttk.Label(box, justify="left", wraplength=190,
                  text="Отметьте языки (Ctrl+щелчок). Чем меньше отмечено, тем быстрее и точнее."
                  ).pack(side="left", padx=10)

        sf = ttk.LabelFrame(f, text="Что нужно для выбранных языков")
        sf.pack(fill="x", padx=8, pady=4)
        self.lang_status = tk.StringVar()
        ttk.Label(sf, textvariable=self.lang_status, justify="left", wraplength=560).pack(anchor="w", padx=10, pady=6)
        ttk.Style().configure("Big.TButton", font=("Segoe UI", 12, "bold"), padding=(16, 10))
        self.btn_all = ttk.Button(sf, text="⬇  Загрузить выбранный языковый пакет", style="Big.TButton",
                                  command=self.download_language_pack)
        self.btn_all.pack(fill="x", padx=10, pady=(4, 6))
        self.pack_bar = ttk.Progressbar(sf, maximum=100, mode="determinate")
        self.pack_bar.pack(fill="x", padx=10)
        self.pack_text = tk.StringVar(value="")
        ttk.Label(sf, textvariable=self.pack_text, justify="left", wraplength=560).pack(anchor="w", padx=10, pady=(2, 4))
        ttk.Label(sf, justify="left", wraplength=560,
                  text="Кнопка сама скачает всё нужное: распознавание текста Windows (Windows спросит подтверждение "
                       "администратора), компонент и языковые пакеты перевода и один голос для выбранного языка."
                  ).pack(anchor="w", padx=10, pady=(0, 4))
        self.btn_test = ttk.Button(sf, text="▶ Проверить озвучку выбранного языка", command=self.test_translation)
        self.btn_test.pack(anchor="w", padx=10, pady=(4, 8))

        xf = ttk.LabelFrame(f, text="Дополнительно: по отдельности")
        xf.pack(fill="x", padx=8, pady=4)
        b = ttk.Frame(xf)
        b.pack(fill="x", padx=10, pady=6)
        self.btn_ocr = ttk.Button(b, text="1. Команды для распознавания языков (скопировать)", command=self.copy_ocr_cmd)
        self.btn_ocr.pack(anchor="w", pady=2)
        self.btn_comp = ttk.Button(b, text="2. Установить компонент перевода", command=self.install_component)
        self.btn_comp.pack(anchor="w", pady=2)
        self.btn_packs = ttk.Button(b, text="3. Скачать языковые пакеты для перевода", command=self.install_packs)
        self.btn_packs.pack(anchor="w", pady=2)

        self.lang_busy = False
        self.refresh_lang_status()

    # --- выбор языков
    def on_src(self, _=None):
        self.cfg["source_lang"] = self.src_codes[self.src_combo.current()]
        self.schedule_save()
        self.refresh_lang_status()

    def on_tgt(self, _=None):
        self.cfg["target_lang"] = self.tgt_codes[self.tgt_combo.current()]
        self.speaker.stop()
        self.schedule_save()
        self.refresh_lang_status()
        self.refresh_voice_list()          # список голосов зависит от языка озвучки

    def on_cands(self, _=None):
        sel = [tr.OCR_LANGS[i] for i in self.cand_list.curselection()]
        self.cfg["auto_candidates"] = sel or ["ru"]
        self.schedule_save()
        self.refresh_lang_status()

    def on_overlay_toggle(self):
        if not self.cfg["overlay"] or self.cfg["translate_off"]:
            self.overlay.hide()

    # --- какие языки нужны
    def needed_sources(self):
        tgt = self.cfg["target_lang"]
        src = self.cfg["source_lang"]
        base = self.cfg["auto_candidates"] if src == "auto" else [src]
        return [c for c in base if c in tr.LANGS], tgt

    def refresh_lang_status(self):
        sources, tgt = self.needed_sources()
        self.lang_status.set("Проверяю…")

        def work():
            lines, missing_ocr, missing_pairs = [], [], []
            comp = tr.component_installed()
            for c in sources:
                kind = ocr_kind(c)
                ocr = kind is not None
                native = kind in ("windows", "builtin")
                if not native and tr.LANGS[c]["cap"]:
                    missing_ocr.append(c)
                if tr.same_language(c, tgt):
                    tmark = "перевод не нужен"
                elif not tr.pair_possible(c, tgt):
                    tmark = "перевод офлайн недоступен (текст на этом языке только озвучивается)"
                else:
                    ready = tr.pair_ready(c, tgt)
                    if not ready:
                        missing_pairs.append(c)
                    tmark = "перевод ✓" if ready else "перевод ✗"
                omark = ("✓ (встроенное)" if kind == "builtin" else "✓") if native else ("✓ (приближённо, по алфавиту)" if ocr else "✗")
                lines.append(f"{tr.LANGS[c]['name']}: распознавание {omark}, {tmark}")
            head = "Компонент перевода: " + ("✓ установлен" if comp else "✗ не установлен (нужен для перевода)")
            text = head + "\n" + "\n".join(lines)
            self.ui_q.put(lambda: self._set_lang_status(text, missing_ocr, missing_pairs, sources, tgt))

        threading.Thread(target=work, daemon=True).start()

    def _set_lang_status(self, text, missing_ocr, missing_pairs, sources, tgt):
        if (sources, tgt) != self.needed_sources():
            return                      # пока проверяли, выбор изменился
        self.lang_status.set(text)
        self.missing_ocr, self.missing_pairs = missing_ocr, missing_pairs

    def copy_ocr_cmd(self):
        miss = getattr(self, "missing_ocr", None)
        if miss is None:
            miss = [c for c in self.needed_sources()[0] if tr.LANGS[c]["cap"]]
        if not miss:
            messagebox.showinfo(APP_TITLE, "Распознавание текста уже установлено для всех выбранных языков.")
            return
        cmds = "\n".join(f'Add-WindowsCapability -Online -Name "Language.OCR~~~{tr.LANGS[c]["cap"]}~~~0.0.1.0"'
                         for c in miss)
        self.root.clipboard_clear()
        self.root.clipboard_append(cmds)
        names = ", ".join(tr.LANGS[c]["name"] for c in miss)
        messagebox.showinfo(
            APP_TITLE,
            f"Команды для языков ({names}) скопированы в буфер обмена.\n\n"
            "1) Нажмите Win+X и выберите «Терминал (администратор)».\n"
            "2) Вставьте (Ctrl+V) и нажмите Enter. Дождитесь окончания.\n"
            "3) Перезапустите программу.")

    # --- фоновые операции
    def _run_task(self, label, func, done):
        if self.lang_busy:
            messagebox.showinfo(APP_TITLE, "Подождите, предыдущая операция ещё идёт.")
            return
        self.lang_busy = True
        log(label)

        def work():
            try:
                ok, msg = func()
            except Exception as e:
                ok, msg = False, str(e)
            self.ui_q.put(lambda: self._task_done(ok, msg, done))

        threading.Thread(target=work, daemon=True).start()

    def _task_done(self, ok, msg, done):
        self.lang_busy = False
        log(msg if msg else ("Готово." if ok else "Ошибка."))
        if not ok:
            messagebox.showerror(APP_TITLE, msg or "Не удалось выполнить операцию.")
        self.refresh_lang_status()
        if done:
            done(ok)

    def install_component(self):
        if tr.component_installed():
            messagebox.showinfo(APP_TITLE, "Компонент перевода уже установлен.")
            return
        if not messagebox.askyesno(APP_TITLE, "Установить компонент перевода (Argos Translate)?\n"
                                   "Нужен интернет, это может занять несколько минут."):
            return
        self._run_task("Устанавливаю компонент перевода… это может занять несколько минут.",
                       tr.install_component, None)

    def install_packs(self):
        if not tr.component_installed():
            messagebox.showinfo(APP_TITLE, "Сначала установите компонент перевода (пункт 2).")
            return
        sources, tgt = self.needed_sources()
        pairs = [(c, tgt) for c in sources if not tr.same_language(c, tgt) and tr.pair_possible(c, tgt)]
        if not pairs:
            messagebox.showinfo(APP_TITLE, "Для выбранных языков перевод не нужен.")
            return

        def work():
            msgs, ok_all = [], True
            for s, t in pairs:
                ok, msg = tr.install_pair(s, t)
                ok_all &= ok
                msgs.append(msg)
            return ok_all, "\n".join(msgs)

        self._run_task("Скачиваю языковые пакеты для перевода…", work, None)

    # --- одна кнопка: всё нужное для выбранной пары языков
    def download_language_pack(self):
        if self.lang_busy:
            messagebox.showinfo(APP_TITLE, "Подождите, предыдущая операция ещё идёт.")
            return
        self.lang_busy = True
        self.btn_all.state(["disabled"])
        st = {"pct": 0.0, "text": "Проверяю, что уже установлено…", "done": False, "ok": True, "msg": "",
              "steps": [], "cur": None, "t0": time.time(), "indet": False}
        self.pack_state = st
        self.pack_bar["value"] = 0
        log("Загружаю языковой пакет…")
        sources, tgt = self.needed_sources()

        def run_step(name, weight, indet, fn):
            st["cur"] = {"name": name, "w": weight, "p": 0.0}
            st["text"], st["indet"], st["t0"] = name, indet, time.time()
            ok, msg = fn(lambda p: st["cur"].__setitem__("p", float(p)))
            st["steps"].append(weight)
            st["cur"] = None
            return ok, msg

        def work():
            try:
                need_tess = [c for c in sources if not ocr_native(c) and tessocr.TESS.get(c) and tessocr._dir()]
                need_ocr = [c for c in sources if tr.LANGS[c]["cap"] and not ocr_native(c) and c not in need_tess]
                need_pairs = [(c, tgt) for c in sources if not tr.same_language(c, tgt) and tr.pair_possible(c, tgt) and not tr.pair_ready(c, tgt)]
                need_comp = bool(need_pairs) and not tr.component_installed()
                voice_key = None
                if self.cfg["engine"] == "piper":
                    k = get_voice(self.cfg, "piper", tgt)
                    if k and not piper_available(k):
                        voice_key = k
                plan = []
                if need_tess:
                    def tess_dl(cb):
                        msgs, ok_all = [], True
                        for i, c_ in enumerate(need_tess):
                            ok, msg = tessocr.download(c_, lambda p, i=i: cb((i * 100 + p) / len(need_tess)))
                            ok_all &= ok
                            msgs.append(msg)
                        return ok_all, "\n".join(msgs)
                    plan.append(("Встроенное распознавание текста (языковые файлы)", 10, False, tess_dl))
                if need_ocr:
                    plan.append(("Распознавание текста Windows (подтвердите запрос администратора)", 10, True,
                                 lambda cb: tr.install_ocr(need_ocr)))
                if need_comp:
                    plan.append(("Компонент перевода (Argos Translate)", 25, True, lambda cb: tr.install_component()))
                if need_pairs:
                    def packs(cb):
                        msgs, ok_all = [], True
                        for i, (s_, t_) in enumerate(need_pairs):
                            ok, msg = tr.install_pair(s_, t_, lambda p, i=i: cb((i * 100 + p) / len(need_pairs)))
                            ok_all &= ok
                            msgs.append(msg)
                            if not ok:
                                break
                        return ok_all, "\n".join(msgs)
                    plan.append(("Языковые пакеты перевода", 45, False, packs))
                if voice_key:
                    def voice(cb):
                        download_piper_voice(voice_key, cb)
                        return True, ""
                    plan.append(("Голос для выбранного языка", 20, False, voice))
                total = sum(w for _, w, _, _ in plan) or 1
                st["total"] = total
                if not plan:
                    st["msg"] = "Всё уже установлено."
                for name, w, indet, fn in plan:
                    ok, msg = run_step(name, w, indet, fn)
                    if not ok:
                        st["ok"], st["msg"] = False, f"{name}: {msg}"
                        break
                if st["ok"] and need_ocr:
                    # Windows мог не подхватить язык без перезапуска программы
                    self.reader.engine_fail.clear()
                    if any(not ocr_native(c) for c in need_ocr):
                        st["ok"] = False
                        st["msg"] = ("Распознавание текста установлено (Windows подтвердила), но заработает только после "
                                     "ПЕРЕЗАГРУЗКИ КОМПЬЮТЕРА. Перезагрузите компьютер, запустите программу и нажмите кнопку ещё раз.")
            except Exception as e:
                st["ok"], st["msg"] = False, str(e)
            st["done"] = True

        threading.Thread(target=work, daemon=True).start()
        self.poll_language_pack()

    def poll_language_pack(self):
        st = self.pack_state
        total = st.get("total") or 1
        base = sum(st["steps"])
        cur = st["cur"]
        frac = 0.0
        if cur:
            if st["indet"]:
                frac = 0.9 * (1 - math.exp(-(time.time() - st["t0"]) / 45.0))
            else:
                frac = cur["p"] / 100.0
            base += cur["w"] * frac
        pct = 100.0 if (st["done"] and st["ok"]) else min(99.0, base * 100.0 / total) if st.get("total") else 0.0
        self.pack_bar["value"] = pct
        if not st["done"]:
            self.pack_text.set(f"{st['text']} — {int(pct)}%")
            self.root.after(250, self.poll_language_pack)
            return
        self.lang_busy = False
        self.btn_all.state(["!disabled"])
        if st["ok"]:
            self.pack_text.set("Готово: всё нужное установлено — 100%")
            log(st["msg"] or "Языковой пакет загружен.")
            self.speaker.warmup()
        else:
            self.pack_text.set("Ошибка: " + st["msg"])
            log("Ошибка загрузки: " + st["msg"])
            messagebox.showerror(APP_TITLE, st["msg"] or "Не удалось выполнить операцию.")
        self.refresh_lang_status()
        self.refresh_voice_list()

    def test_translation(self):
        tgt = self.cfg["target_lang"]
        sample = tr.LANGS[tgt]["sample"]
        log(f"Пример ({tr.LANGS[tgt]['name']}): {sample}")
        self.speaker.stop()
        self.speaker.say(sample)

    # ------------------------------------------------------------------ вкладка «Обновления»
    def make_report(self):
        import json
        import platform
        import tempfile
        import zipfile
        from datetime import datetime
        from sv.config import DATA_DIR
        try:
            desk = os.path.join(os.path.expanduser("~"), "Desktop")
            out = os.path.join(desk if os.path.isdir(desk) else os.path.expanduser("~"),
                               f"SubtitleVoice_report_{datetime.now():%Y%m%d_%H%M%S}.zip")
            cfgd = {k: v for k, v in dict(self.cfg).items() if k not in ("online_key",)}
            if self.cfg["online_key"]:
                cfgd["online_key"] = "(задан)"
            info = [f"Версия: {VERSION}", f"Windows: {platform.platform()}", f"Python: {platform.python_version()}",
                    f"Экран: {self.root.winfo_screenwidth()}x{self.root.winfo_screenheight()}",
                    f"Язык озвучки: {self.cfg['target_lang']}, источник: {self.cfg['source_lang']}"]
            for c in self.needed_sources()[0]:
                info.append(f"OCR {c}: {ocr_kind(c)}")
            tmp = tempfile.gettempdir()
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("info.txt", "\n".join(info))
                z.writestr("config.json", json.dumps(cfgd, ensure_ascii=False, indent=1, default=str))
                for p in (os.path.join(str(DATA_DIR), "log.txt"),):
                    if os.path.exists(p):
                        z.write(p, os.path.basename(p))
                for name in os.listdir(tmp):
                    if name.lower().startswith("subvoice_") and name.lower().endswith((".log", ".txt")):
                        z.write(os.path.join(tmp, name), "temp_" + name)
                f = os.path.join(str(DATA_DIR), "update_failed.txt")
                if os.path.exists(f):
                    z.write(f, "update_failed.txt")
            log(f"Отчёт сохранён: {out}")
            try:
                import subprocess
                subprocess.Popen(["explorer", "/select,", out])
            except Exception:
                pass
            messagebox.showinfo(APP_TITLE, f"Отчёт сохранён на рабочем столе:\n{out}\n\nПришлите этот файл.")
        except Exception as ex:
            messagebox.showerror(APP_TITLE, f"Не удалось собрать отчёт: {ex}")

    def build_update_tab(self, nb):
        f = ttk.Frame(nb)
        nb.add(f, text="⟳ Обновления")

        vf = ttk.LabelFrame(f, text="Версия")
        vf.pack(fill="x", padx=8, pady=8)
        ttk.Label(vf, text=f"Установлена версия: {VERSION}").pack(anchor="w", padx=10, pady=8)

        rf = ttk.LabelFrame(f, text="Если что-то не работает")
        rf.pack(fill="x", padx=8, pady=4)
        ttk.Label(rf, justify="left", wraplength=540,
                  text="Кнопка соберёт журналы и настройки (без ключей) в один архив на рабочем столе и покажет его в папке. "
                       "Пришлите этот файл, и я найду причину."
                  ).pack(anchor="w", padx=10, pady=(8, 4))
        ttk.Button(rf, text="📤 Отправить отчёт (собрать архив)", style="Orange.TButton",
                   command=self.make_report).pack(anchor="w", padx=10, pady=(0, 8))

        of = ttk.LabelFrame(f, text="Обновление программы")
        of.pack(fill="x", padx=8, pady=4)
        ttk.Label(of, justify="left", wraplength=540,
                  text="Subtitle Voice теперь часть Super Translation: одно обновление ставит сразу все 4 программы "
                       "(Talking Translator, Video Translation, Subtitle Voice, ScreenTranslator); автообновление включено по умолчанию. Языки, модели перевода и голоса "
                       "общие с Video Translation: скачали в одном месте — доступно в другом."
                  ).pack(anchor="w", padx=10, pady=(8, 4))
        ttk.Button(of, text="⟳ Обновить все 4 программы", style="Orange.TButton", command=host.update_program).pack(anchor="w", padx=10, pady=(0, 4))
        ttk.Button(of, text="Открыть главное окно Super Translation", command=host.show_main).pack(anchor="w", padx=10, pady=(0, 8))
        self.repo_var = tk.StringVar(value=self.cfg["github_repo"])

        self.upd_status = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.upd_status, justify="left", wraplength=560).pack(anchor="w", padx=12, pady=6)
        self.upd_busy = False

    def on_repo(self):
        raw = self.repo_var.get()
        repo = updater.normalize_repo(raw) if raw.strip() else updater.DEFAULT_REPO
        if raw.strip() and not repo:
            self.upd_status.set("Неверный формат репозитория. Нужно: владелец/репозиторий")
            return
        self.cfg["github_repo"] = repo
        self.repo_var.set(repo)
        self.schedule_save()

    def one_click_update(self):
        self.auto_install = True
        self.check_updates(True)

    def check_updates(self, manual):
        self.on_repo()
        repo = self.cfg["github_repo"]
        if not repo:
            if manual:
                messagebox.showinfo(APP_TITLE, "Укажите репозиторий GitHub (владелец/репозиторий) и повторите.")
            return
        if self.upd_busy:
            return
        self.upd_busy = True
        self.upd_status.set("Проверяю обновления…")

        def work():
            try:
                info = updater.check_latest(repo)
                self.ui_q.put(lambda: self._on_checked(info, manual))
            except Exception as e:
                msg = str(e)
                self.ui_q.put(lambda: self._on_check_failed(msg, manual))

        threading.Thread(target=work, daemon=True).start()

    def _on_check_failed(self, msg, manual):
        self.upd_busy = False
        self.upd_status.set("Не удалось проверить обновления: " + msg)
        log("Проверка обновлений: " + msg)
        if manual:
            messagebox.showwarning(APP_TITLE, msg)

    def _on_checked(self, info, manual):
        self.upd_busy = False
        auto = getattr(self, "auto_install", False)
        self.auto_install = False
        if not info["newer"]:
            self.upd_status.set(f"У вас последняя версия ({VERSION}).")
            if manual:
                messagebox.showinfo(APP_TITLE, f"У вас последняя версия ({VERSION}).")
            return
        self.upd_status.set(f"Доступна новая версия: {info['tag']}")
        log(f"Доступна новая версия {info['tag']}.")
        if not info["url"]:
            messagebox.showinfo(APP_TITLE, f"Доступна версия {info['tag']}, но в релизе нет файла для установки.\n{info['page']}")
            return
        if auto:
            self.install_update(info, silent=True)
            return
        self.show_window()
        notes = info["notes"][:600]
        text = f"Доступна новая версия {info['tag']} (у вас {VERSION}).\n"
        if notes:
            text += f"\nЧто нового:\n{notes}\n"
        text += "\nУстановить сейчас?"
        if messagebox.askyesno(APP_TITLE, text):
            self.install_update(info)

    def install_update(self, info, silent=False):
        if self.upd_busy:
            return
        self.upd_busy = True
        self.upd_status.set("Скачиваю обновление… 0%")
        prog = {"p": 0}

        def work():
            try:
                tmp = updater.temp_file(".exe" if info["kind"] == "installer" else ".zip")
                updater.download(info["url"], tmp, lambda p: prog.__setitem__("p", p), info.get("size", 0))
                if info["kind"] == "installer":
                    self.ui_q.put(lambda: self._run_installer(tmp, silent))
                    return
                updated = updater.apply_zip(tmp)
                self.ui_q.put(lambda: self._update_done(updated, silent))
            except Exception as e:
                msg = str(e)
                self.ui_q.put(lambda: self._update_failed(msg))

        def tick():
            if self.upd_busy and prog["p"] < 100:
                self.upd_status.set(f"Скачиваю обновление… {prog['p']}%")
                self.root.after(300, tick)

        threading.Thread(target=work, daemon=True).start()
        tick()

    def update_from_file(self):
        if self.upd_busy:
            return
        path = filedialog.askopenfilename(title="Выберите архив с новой версией", filetypes=[("Zip-архив", "*.zip")])
        if not path:
            return
        self.upd_busy = True
        self.upd_status.set("Устанавливаю обновление…")

        def work():
            try:
                updated = updater.apply_zip(path)
                self.ui_q.put(lambda: self._update_done(updated))
            except Exception as e:
                msg = str(e)
                self.ui_q.put(lambda: self._update_failed(msg))

        threading.Thread(target=work, daemon=True).start()

    def _update_failed(self, msg):
        self.upd_busy = False
        self.upd_status.set("Не удалось обновить: " + msg)
        log("Ошибка обновления: " + msg)
        messagebox.showerror(APP_TITLE, "Не удалось обновить программу.\n\n" + msg)

    def _update_done(self, updated, silent=False):
        self.upd_busy = False
        log("Обновлены файлы: " + ", ".join(updated))
        self.upd_status.set("Обновление установлено.")
        if silent or messagebox.askyesno(APP_TITLE, "Обновление установлено.\nПерезапустить программу сейчас?"):
            try:
                updater.restart_app()
            except Exception as e:
                log(f"Не удалось перезапустить: {e}")
                messagebox.showinfo(APP_TITLE, "Закройте программу и запустите её снова вручную.")
                return
            self.quit()

    def _run_installer(self, path, silent=False):
        self.upd_busy = False
        self.upd_status.set("Устанавливаю обновление, программа перезапустится…" if silent else "Запускаю установщик…")
        if silent or messagebox.askyesno(APP_TITLE, "Скачан установщик новой версии.\n"
                               "Программа закроется, и откроется установщик. Продолжить?"):
            try:
                updater.run_installer(path, silent)
            except Exception as e:
                messagebox.showerror(APP_TITLE, f"Не удалось запустить установщик:\n{e}")
                return
            try:
                self.quit()
            finally:
                os._exit(0)          # гарантированно завершаем процесс, чтобы установщик мог заменить файлы
