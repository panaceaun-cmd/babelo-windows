"""Talking Translator для Windows: говорите — программа распознаёт, переводит и озвучивает.
Окно из двух половин (верхняя перевёрнута для собеседника), 🎓 режим «Лекция» (непрерывный перевод), история и избранное.
Распознавание, перевод и голоса — общие с остальными направлениями (api передаёт главное окно программы)."""
import re
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

STYLES = [  # название, основной, светлый, тёмный оттенок
    ("Зелёный неон (как на баннере)", "#00c853", "#76ff03", "#00793a"),
    ("Синий неон", "#2979ff", "#40c4ff", "#1746b0"),
    ("Фиолетовый", "#7c4dff", "#b388ff", "#4527a0"),
    ("Оранжевый", "#ff6d00", "#ffab40", "#bf4300"),
    ("Бирюзовый (классика)", "#009688", "#4db6ac", "#00796b"),
]
NOISE = re.compile(r"\[[^\]]*\]|\([^)]*\)|[♪♫*]+")
SENT_END = re.compile(r'[.!?…。！？]["\')»”]*\s*$')


def _mix(a, b, t):
    pa = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    pb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(int(x + (y - x) * t) for x, y in zip(pa, pb))


def clean(text):
    return re.sub(r"\s+", " ", NOISE.sub(" ", text or "")).strip()


class Mic:
    """Запись с микрофона по умолчанию; возвращает порции float32 mono (частота устройства)."""
    def __init__(self):
        import pyaudiowpatch as pa
        self.pa = pa
        self.p = pa.PyAudio()
        info = self.p.get_default_input_device_info()
        self.rate = int(info["defaultSampleRate"])
        self.ch = max(1, min(2, int(info["maxInputChannels"])))
        self.stream = self.p.open(format=pa.paInt16, channels=self.ch, rate=self.rate, input=True,
                                  input_device_index=info["index"], frames_per_buffer=1024)

    def read(self):
        raw = self.stream.read(1024, exception_on_overflow=False)
        x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
        return x.reshape(-1, self.ch).mean(axis=1) if self.ch > 1 else x

    def close(self):
        try:
            self.stream.stop_stream(); self.stream.close()
        except Exception:
            pass
        try:
            self.p.terminate()
        except Exception:
            pass


class TalkWindow:
    current = None

    def __init__(self, root, api):
        self.root, self.api = root, api
        self.cfg = api.cfg.setdefault("talk", {})
        self.codes = list(api.langs.keys())
        self.src = self.cfg.get("src", "ru") if self.cfg.get("src") in api.langs else "ru"
        self.dst = self.cfg.get("dst", "en") if self.cfg.get("dst") in api.langs else "en"
        self.busy = False
        self.stop_evt = threading.Event()
        self.last = {"orig": "", "tr": "", "side": 0}
        self.lec = None
        self.win = tk.Toplevel(root)
        self.win.title("Talking Translator")
        self.win.geometry("470x780+120+40")
        self.win.minsize(380, 560)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        self.win.bind("<Escape>", lambda e: self.close())
        self.build()

    # ------------------------------------------------------------ оформление
    @property
    def style(self):
        return STYLES[min(self.cfg.get("style", 0), len(STYLES) - 1)]

    @property
    def dark(self):
        return self.cfg.get("dark", True)

    def pal(self):
        _n, main, light, deep = self.style
        if self.dark:
            return dict(bg=_mix("#050a07", deep, 0.14), card=_mix("#0b140f", main, 0.12), text="#f1f7f3", sub="#9fb0a6",
                        main=main, light=light, deep=deep, panel=_mix(deep, "#000000", 0.35), neutral="#27342d")
        return dict(bg="#ffffff", card=_mix("#ffffff", main, 0.08), text="#101614", sub="#5a6761",
                    main=main, light=light, deep=deep, panel=deep, neutral="#455a64")

    def btn(self, parent, text, color, cmd, **kw):
        P = self.P
        col = {"main": P["main"], "deep": P["deep"], "neutral": P["neutral"], "red": "#c62828", "orange": "#ef6c00"}.get(color, color)
        return tk.Button(parent, text=text, command=cmd, bg=col, fg="#ffffff", activebackground=P["light"], activeforeground="#000000",
                         bd=0, padx=kw.pop("padx", 12), pady=kw.pop("pady", 5), font=kw.pop("font", ("Segoe UI", 10, "bold")),
                         cursor="hand2", relief="flat", **kw)

    # ------------------------------------------------------------ интерфейс
    def build(self):
        for w in self.win.winfo_children():
            w.destroy()
        self.P = P = self.pal()
        self.win.configure(bg=P["bg"])
        st = ttk.Style(self.win)
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("T.TCombobox", fieldbackground=P["card"], background=P["card"], foreground=P["text"], arrowcolor=P["text"])
        self.win.option_add("*TCombobox*Listbox.background", P["card"])
        self.win.option_add("*TCombobox*Listbox.foreground", P["text"])

        # верхняя половина: перевёрнута для собеседника
        self.top = tk.Canvas(self.win, bg=P["panel"], highlightthickness=0, height=300)
        self.top.pack(fill="both", expand=True)
        self.top.bind("<Configure>", lambda e: self.draw_top())

        bottom = tk.Frame(self.win, bg=P["bg"])
        bottom.pack(fill="both", expand=True)
        tools = tk.Frame(bottom, bg=P["bg"]); tools.pack(fill="x", padx=8, pady=(6, 0))
        for txt, cmd in (("★", self.fav), ("🔊", self.say_last), ("⧉", self.copy_last), ("🎓", self.open_lecture)):
            tk.Button(tools, text=txt, command=cmd, bg=P["bg"], fg=P["main"], bd=0, font=("Segoe UI Emoji", 16), cursor="hand2",
                      activebackground=P["bg"]).pack(side="left", padx=4)
        tk.Button(tools, text="⋮", command=self.menu, bg=P["bg"], fg=P["sub"], bd=0, font=("Segoe UI", 18, "bold"), cursor="hand2",
                  activebackground=P["bg"]).pack(side="right", padx=4)
        tk.Button(tools, text="◀ В меню", command=self.back, bg=P["neutral"], fg="#fff", bd=0, font=("Segoe UI", 9, "bold"),
                  cursor="hand2", padx=8).pack(side="right", padx=6)

        self.txt = tk.Label(bottom, text=self.last["tr"] or "Нажмите микрофон и говорите", bg=P["bg"], fg=P["text"],
                            font=("Segoe UI", 15), wraplength=420, justify="center")
        self.txt.pack(fill="both", expand=True, padx=14)
        self.status = tk.Label(bottom, text="", bg=P["bg"], fg=P["sub"], font=("Segoe UI", 9), wraplength=420)
        self.status.pack(fill="x")

        bar = tk.Frame(bottom, bg=P["bg"]); bar.pack(pady=6)
        self.btn(bar, "🕘", P["card"], self.history, font=("Segoe UI Emoji", 14), padx=12).pack(side="left", padx=14)
        self.mic = tk.Canvas(bar, width=104, height=104, bg=P["bg"], highlightthickness=0, cursor="hand2")
        self.mic.pack(side="left")
        self.mic.bind("<Button-1>", lambda e: self.listen(0))
        self.btn(bar, "✕", P["neutral"], self.clear, font=("Segoe UI", 14, "bold"), padx=14).pack(side="left", padx=14)
        self.level = 0.0
        self.draw_mic()

        row = tk.Frame(bottom, bg=P["bg"]); row.pack(fill="x", padx=12, pady=(0, 12))
        names = ["%s (%s)" % (self.api.langs[c][0], c) for c in self.codes]
        self.v_src, self.v_dst = tk.StringVar(), tk.StringVar()
        self.cb_src = ttk.Combobox(row, textvariable=self.v_src, values=names, state="readonly", style="T.TCombobox", width=18)
        self.cb_dst = ttk.Combobox(row, textvariable=self.v_dst, values=names, state="readonly", style="T.TCombobox", width=18)
        self.cb_src.set(names[self.codes.index(self.src)]); self.cb_dst.set(names[self.codes.index(self.dst)])
        self.cb_src.pack(side="left", expand=True, fill="x")
        tk.Button(row, text="⇄", command=self.swap, bg=P["bg"], fg=P["sub"], bd=0, font=("Segoe UI", 16, "bold"),
                  cursor="hand2", activebackground=P["bg"]).pack(side="left", padx=6)
        self.cb_dst.pack(side="left", expand=True, fill="x")
        self.cb_src.bind("<<ComboboxSelected>>", lambda e: self.lang_changed())
        self.cb_dst.bind("<<ComboboxSelected>>", lambda e: self.lang_changed())

    def lang_changed(self):
        self.src = self.codes[self.cb_src.current()]
        self.dst = self.codes[self.cb_dst.current()]
        self.cfg["src"], self.cfg["dst"] = self.src, self.dst
        self.api.save()

    def swap(self):
        self.src, self.dst = self.dst, self.src
        self.cb_src.set(self.cb_src["values"][self.codes.index(self.src)])
        self.cb_dst.set(self.cb_dst["values"][self.codes.index(self.dst)])
        self.lang_changed()

    def draw_top(self):
        c, P = self.top, self.P
        c.delete("all")
        w, h = max(c.winfo_width(), 200), max(c.winfo_height(), 120)
        # повернуто на 180°: микрофон «внизу» на экране выглядит для собеседника сверху
        c.create_text(w / 2, h / 2 - 10, text=self.last["tr"] if self.last["side"] == 0 else self.last["orig"] or "Собеседник…",
                      angle=180, fill="#ffffff", font=("Segoe UI", 17), width=w - 50, justify="center")
        cx, cy = w / 2, 52
        ring = P["light"] if self.busy else "#ffffff"
        c.create_oval(cx - 32, cy - 32, cx + 32, cy + 32, fill=_mix(P["panel"], "#ffffff", 0.12), outline=ring, width=3, tags="m")
        c.create_text(cx, cy, text="🎙", angle=180, font=("Segoe UI Emoji", 22), fill="#ffffff", tags="m")
        c.tag_bind("m", "<Button-1>", lambda e: self.listen(1))
        c.create_text(w / 2, h - 18, text="для собеседника ⟲", fill=_mix(P["panel"], "#ffffff", 0.5), angle=180, font=("Segoe UI", 8))

    def draw_mic(self):
        c, P = self.mic, self.P
        try:
            if not c.winfo_exists():
                return
        except Exception:
            return
        c.delete("all")
        c.create_oval(8, 8, 96, 96, fill=P["card"], outline=P["main"], width=3)
        if self.busy:
            c.create_arc(4, 4, 100, 100, start=90, extent=-(40 + 300 * min(1.0, self.level * 6)), style="arc", outline=P["light"], width=5)
        c.create_text(52, 52, text="⏹" if self.busy else "🎙", font=("Segoe UI Emoji", 28), fill=P["text"])

    # ------------------------------------------------------------ распознавание и перевод
    def say(self, s):
        self.api.ui(lambda: self.status.config(text=s) if self.status.winfo_exists() else None)

    def set_result(self, orig, tr, side):
        self.last = {"orig": orig, "tr": tr, "side": side}
        def upd():
            if not self.win.winfo_exists():
                return
            self.txt.config(text=("%s\n\n→ %s" % (orig, tr)) if side == 0 else tr)
            self.draw_top()
        self.api.ui(upd)

    def listen(self, side):
        if self.busy:
            self.stop_evt.set()                                  # повторное нажатие — закончить запись сейчас
            return
        self.busy = True
        self.stop_evt.clear()
        self.draw_mic(); self.draw_top()
        threading.Thread(target=self._listen, args=(side,), daemon=True).start()

    def _finish(self):
        def f():
            self.busy = False
            if self.win.winfo_exists():
                self.draw_mic(); self.draw_top()
        self.api.ui(f)

    def _listen(self, side):
        src, dst = (self.src, self.dst) if side == 0 else (self.dst, self.src)
        try:
            self.api.com_init()
            self.say("Слушаю… говорите (нажмите ещё раз, чтобы закончить)")
            audio = self.record()
            if audio is None or len(audio) < 8000:
                self.say("Речь не услышана. Проверьте микрофон и нажмите ещё раз.")
                return
            self.say("Распознаю…")
            text, _lang = self.api.transcribe(audio, src)
            text = clean(text)
            if not text:
                self.say("Речь не распознана.")
                return
            self.say("Перевожу…")
            tr = self.api.translate(text, src, dst)
            self.set_result(text, tr, side)
            self.add_hist(text, tr, src, dst)
            self.say("Озвучиваю…")
            self.speak(tr, dst)
            self.say("Готово.")
        except Exception as e:
            self.api.log("Talking Translator: %s" % e)
            self.say("Ошибка: %s" % e)
        finally:
            self._finish()

    def record(self, max_s=30):
        mic = Mic()
        try:
            rate = mic.rate
            chunks, started, quiet_since, t0 = [], False, None, time.time()
            noise = []
            while not self.stop_evt.is_set() and time.time() - t0 < max_s:
                x = mic.read()
                rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
                self.level = rms
                self.api.ui(self.draw_mic)
                if len(noise) < 8:
                    noise.append(rms)
                    chunks.append(x)
                    continue
                thr = max(0.012, 3.0 * float(np.mean(noise)))
                if rms > thr:
                    started, quiet_since = True, None
                elif started and quiet_since is None:
                    quiet_since = time.time()
                chunks.append(x)
                if started and quiet_since and time.time() - quiet_since > 1.1:
                    break
                if not started and time.time() - t0 > 9:
                    return None
            if not started:
                return None
            return self.api.to16k(np.concatenate(chunks), rate).astype(np.float32)
        finally:
            mic.close()
            self.level = 0.0

    def speak(self, text, lang, pct=None):
        tts = self.api.new_tts()
        tts.speak(text, lang, threading.Event(), pct)

    # ------------------------------------------------------------ кнопки
    def say_last(self):
        t = self.last["tr"]
        if not t:
            return
        dst = self.dst if self.last["side"] == 0 else self.src
        threading.Thread(target=lambda: (self.api.com_init(), self.speak(t, dst)), daemon=True).start()

    def copy_last(self):
        t = self.last["tr"]
        if t:
            self.root.clipboard_clear(); self.root.clipboard_append(t)
            self.status.config(text="Скопировано.")

    def clear(self):
        self.last = {"orig": "", "tr": "", "side": 0}
        self.txt.config(text="Нажмите микрофон и говорите"); self.draw_top(); self.status.config(text="")

    def back(self):
        self.close()
        try:
            self.api.back()
        except Exception:
            pass

    def close(self):
        self.stop_evt.set()
        if self.lec:
            self.lec.stop()
        try:
            self.win.destroy()
        except Exception:
            pass
        TalkWindow.current = None

    # ------------------------------------------------------------ история и избранное
    def hist(self):
        return self.cfg.setdefault("hist", [])

    def add_hist(self, text, tr, src, dst):
        h = self.hist()
        h.insert(0, {"t": time.strftime("%d.%m %H:%M"), "o": text, "r": tr, "s": src, "d": dst, "f": False})
        del h[200:]
        self.api.save()

    def fav(self):
        h = self.hist()
        if not h:
            return
        h[0]["f"] = not h[0].get("f")
        self.api.save()
        self.status.config(text="★ В избранном" if h[0]["f"] else "Убрано из избранного")

    def history(self, only_fav=False):
        items = [x for x in self.hist() if not only_fav or x.get("f")]
        if not items:
            messagebox.showinfo("Talking Translator", "Пока пусто.", parent=self.win)
            return
        P = self.P
        w = tk.Toplevel(self.win); w.title("Избранное" if only_fav else "История"); w.configure(bg=P["bg"]); w.geometry("520x460")
        lb = tk.Listbox(w, bg=P["card"], fg=P["text"], selectbackground=P["main"], bd=0, font=("Segoe UI", 10), activestyle="none")
        lb.pack(fill="both", expand=True, padx=8, pady=8)
        for x in items:
            lb.insert("end", "%s%s  %s → %s" % ("★ " if x.get("f") else "", x["t"], x["o"], x["r"]))
        def pick(_e=None):
            sel = lb.curselection()
            if sel:
                x = items[sel[0]]
                self.src, self.dst = x["s"], x["d"]
                self.cb_src.set(self.cb_src["values"][self.codes.index(self.src)]); self.cb_dst.set(self.cb_dst["values"][self.codes.index(self.dst)])
                self.lang_changed(); self.set_result(x["o"], x["r"], 0); w.destroy()
        lb.bind("<Double-Button-1>", pick)
        self.btn(w, "Открыть выбранное", "main", pick).pack(pady=(0, 8))

    # ------------------------------------------------------------ меню ⋮
    def menu(self):
        m = tk.Menu(self.win, tearoff=0)
        m.add_command(label="🎓 Непрерывный перевод (лекция)", command=self.open_lecture)
        m.add_command(label="★ Избранное", command=lambda: self.history(True))
        m.add_command(label="🕘 История", command=self.history)
        m.add_separator()
        m.add_command(label="🎨 Оформление…", command=self.appearance)
        m.add_command(label="♻ Сбросить настройки по умолчанию", command=self.reset_all)
        m.tk_popup(self.win.winfo_pointerx(), self.win.winfo_pointery())

    def appearance(self):
        P = self.P
        w = tk.Toplevel(self.win); w.title("Оформление"); w.configure(bg=P["bg"]); w.geometry("360x330"); w.transient(self.win)
        tk.Label(w, text="Стиль цвета", bg=P["bg"], fg=P["text"], font=("Segoe UI", 11, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        v = tk.IntVar(value=self.cfg.get("style", 0))
        for i, s in enumerate(STYLES):
            tk.Radiobutton(w, text=s[0], variable=v, value=i, bg=P["bg"], fg=P["text"], selectcolor=P["card"], activebackground=P["bg"],
                           activeforeground=P["text"], command=lambda: self.apply_look(v.get(), None, w)).pack(anchor="w", padx=22)
        d = tk.BooleanVar(value=self.dark)
        tk.Checkbutton(w, text="Тёмный режим", variable=d, bg=P["bg"], fg=P["text"], selectcolor=P["card"], activebackground=P["bg"],
                       activeforeground=P["text"], command=lambda: self.apply_look(None, d.get(), w)).pack(anchor="w", padx=14, pady=8)
        self.btn(w, "Сбросить оформление по умолчанию", "neutral", lambda: self.apply_look(0, True, w, True)).pack(pady=6)

    def apply_look(self, style, dark, w=None, reset=False):
        if style is not None:
            self.cfg["style"] = style
        if dark is not None:
            self.cfg["dark"] = dark
        self.api.save()
        if w is not None:
            w.destroy()
        self.build()
        if w is not None:
            self.root.after(100, self.appearance)

    def reset_all(self):
        if messagebox.askyesno("Talking Translator", "Вернуть все настройки Talking Translator к исходным?\nИстория переводов останется.", parent=self.win):
            hist = self.cfg.get("hist", [])
            self.cfg.clear(); self.cfg["hist"] = hist
            self.src, self.dst = "ru", "en"
            self.api.save(); self.build()

    # ------------------------------------------------------------ режим «Лекция»
    def open_lecture(self):
        if self.lec and self.lec.alive():
            self.lec.win.lift(); return
        self.lec = Lecture(self)


class Lecture:
    """Непрерывный перевод: запись без остановок → фразы по паузе ≥1 с → распознавание → законченное предложение → перевод → озвучка."""
    def __init__(self, tw):
        self.tw, self.api, self.P = tw, tw.api, tw.P
        P = self.P
        self.src, self.dst = tw.src, tw.dst
        self.running = False
        self.stop_evt = threading.Event()
        self.q = []                                              # распознанные куски, ждущие перевода
        self.log_lines = []
        self.win = tk.Toplevel(tw.win)
        self.win.title("🎓 Непрерывный перевод"); self.win.configure(bg=P["bg"]); self.win.geometry("560x560")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        row = tk.Frame(self.win, bg=P["bg"]); row.pack(fill="x", padx=10, pady=8)
        names = ["%s (%s)" % (self.api.langs[c][0], c) for c in tw.codes]
        self.cb_s = ttk.Combobox(row, values=names, state="readonly", style="T.TCombobox", width=17)
        self.cb_d = ttk.Combobox(row, values=names, state="readonly", style="T.TCombobox", width=17)
        self.cb_s.set(names[tw.codes.index(self.src)]); self.cb_d.set(names[tw.codes.index(self.dst)])
        self.cb_s.pack(side="left"); tk.Label(row, text="→", bg=P["bg"], fg=P["sub"]).pack(side="left", padx=6); self.cb_d.pack(side="left")
        self.cb_s.bind("<<ComboboxSelected>>", lambda e: self.langs()); self.cb_d.bind("<<ComboboxSelected>>", lambda e: self.langs())
        sp = tk.Frame(self.win, bg=P["bg"]); sp.pack(fill="x", padx=10)
        tk.Label(sp, text="Скорость озвучки:", bg=P["bg"], fg=P["text"]).pack(side="left")
        self.speed = tk.DoubleVar(value=1.0)
        tk.Scale(sp, from_=0.7, to=2.2, resolution=0.1, orient="horizontal", variable=self.speed, bg=P["bg"], fg=P["text"],
                 troughcolor=P["card"], highlightthickness=0, length=260).pack(side="left", padx=8)
        self.phones = tk.BooleanVar(value=True)
        tk.Checkbutton(self.win, text="Наушники (микрофон не глушить во время озвучки)", variable=self.phones, bg=P["bg"], fg=P["text"],
                       selectcolor=P["card"], activebackground=P["bg"], activeforeground=P["text"]).pack(anchor="w", padx=10)
        self.state = tk.Label(self.win, text="Остановлено", bg=P["bg"], fg=P["light"], font=("Segoe UI", 11, "bold"))
        self.state.pack(anchor="w", padx=10, pady=(6, 0))
        self.out = tk.Text(self.win, bg=P["card"], fg=P["text"], wrap="word", font=("Segoe UI", 11), bd=0, padx=8, pady=6)
        self.out.pack(fill="both", expand=True, padx=10, pady=6)
        self.out.tag_config("o", foreground=P["sub"]); self.out.tag_config("t", foreground=P["text"], font=("Segoe UI", 12, "bold"))
        bar = tk.Frame(self.win, bg=P["bg"]); bar.pack(pady=(0, 10))
        self.b_go = tw.btn(bar, "▶ Старт", "main", self.toggle); self.b_go.pack(side="left", padx=4)
        tw.btn(bar, "🆕 Новая", "neutral", self.new).pack(side="left", padx=4)
        tw.btn(bar, "💾 Сохранить", "neutral", self.save).pack(side="left", padx=4)
        tw.btn(bar, "Закрыть", "deep", self.close).pack(side="left", padx=4)

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False

    def langs(self):
        self.src = self.tw.codes[self.cb_s.current()]; self.dst = self.tw.codes[self.cb_d.current()]   # языки меняются в любой момент

    def toggle(self):
        if self.running:
            self.stop(); self.state.config(text="Пауза")
        else:
            self.running = True; self.stop_evt.clear(); self.speaking = False
            self.b_go.config(text="⏸ Пауза"); self.state.config(text="Слушаю…")
            threading.Thread(target=self.capture, daemon=True).start()
            threading.Thread(target=self.process, daemon=True).start()

    def stop(self):
        self.running = False; self.stop_evt.set(); self.b_go.config(text="▶ Старт")

    def new(self):
        self.out.delete("1.0", "end"); self.log_lines.clear(); self.q.clear()

    def close(self):
        self.stop()
        try:
            self.win.destroy()
        except Exception:
            pass

    def show(self, orig, tr):
        def f():
            if self.alive():
                self.out.insert("end", orig + "\n", "o"); self.out.insert("end", tr + "\n\n", "t"); self.out.see("end")
        self.api.ui(f)
        self.log_lines.append((orig, tr))

    def capture(self):
        try:
            mic = Mic()
        except Exception as e:
            self.api.ui(lambda: self.state.config(text="Микрофон недоступен: %s" % e)); self.running = False; return
        try:
            buf, started, quiet_since, noise = [], False, None, []
            while self.running:
                x = mic.read()
                if getattr(self, "speaking", False) and not self.phones.get():
                    buf, started, quiet_since = [], False, None            # режим динамика: во время озвучки микрофон «глухой»
                    continue
                rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
                if len(noise) < 10 and not started:
                    noise.append(rms)
                thr = max(0.012, 3.0 * float(np.mean(noise or [0.004])))
                if rms > thr:
                    started, quiet_since = True, None
                elif started and quiet_since is None:
                    quiet_since = time.time()
                if started or len(buf) < 6:
                    buf.append(x)
                if not started and len(buf) > 6:
                    buf = buf[-6:]
                if started and (quiet_since and time.time() - quiet_since > 1.0 or sum(len(b) for b in buf) > mic.rate * 25):
                    seg = np.concatenate(buf)
                    buf, started, quiet_since = [], False, None
                    if len(seg) > mic.rate * 0.6:
                        self.q.append(self.api.to16k(seg, mic.rate).astype(np.float32))
        finally:
            mic.close()

    def process(self):
        self.api.com_init()
        tts = self.api.new_tts()
        pending, pend_src = "", None
        while self.running or self.q:
            if not self.q:
                time.sleep(0.1)
                if not self.running:
                    break
                continue
            audio = self.q.pop(0)
            src, dst = self.src, self.dst
            try:
                text, _l = self.api.transcribe(audio, src)
                text = clean(text)
                if not text:
                    continue
                pending = (pending + " " + text).strip()
                if SENT_END.search(pending) or len(pending) > 220 or not self.q and len(pending) > 90:
                    tr = self.api.translate(pending, src, dst)
                    self.show(pending, tr)
                    pct = int(100 * float(self.speed.get())) + (40 if len(self.q) > 2 else 0)     # при отставании ускоряется само
                    self.speaking = True
                    try:
                        tts.speak(tr, dst, threading.Event(), min(pct, 300))
                    finally:
                        self.speaking = False
                    pending = ""
            except Exception as e:
                self.api.log("Лекция: %s" % e)
                self.api.ui(lambda e=e: self.state.config(text="Ошибка: %s" % e))

    def save(self):
        if not self.log_lines:
            return
        p = filedialog.asksaveasfilename(parent=self.win, defaultextension=".txt", initialfile="Лекция.txt", filetypes=[("Текст", "*.txt")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write("ОРИГИНАЛ:\n" + "\n".join(o for o, _ in self.log_lines) + "\n\nПЕРЕВОД:\n" + "\n".join(t for _, t in self.log_lines) + "\n")


def show(root, api):
    cur = TalkWindow.current
    if cur is not None:
        try:
            cur.win.deiconify(); cur.win.lift(); cur.win.focus_force()
            return cur
        except Exception:
            TalkWindow.current = None
    TalkWindow.current = TalkWindow(root, api)
    return TalkWindow.current
