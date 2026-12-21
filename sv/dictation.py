"""Диктофон Talking Translator: речь → текст с исправлением ошибок и знаками препинания; пауза/стоп; копировать, дописать,
перевести, озвучить, отправить (e-mail, Telegram, WhatsApp, любой мессенджер через буфер), сохранить."""
import json
import os
import re
import threading
import time
import urllib.parse
import urllib.request
import webbrowser
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import numpy as np

from sv.talk import Mic, clean

LT_CODE = {"en": "en-US", "de": "de-DE", "pt": "pt-PT", "ru": "ru-RU", "uk": "uk-UA", "pl": "pl-PL", "ca": "ca-ES", "zh": "zh-CN",
           "ja": "ja-JP", "es": "es", "fr": "fr", "it": "it", "nl": "nl", "sv": "sv", "ar": "ar", "el": "el-GR", "ro": "ro-RO",
           "sk": "sk-SK", "sl": "sl-SI", "ga": "ga-IE", "fa": "fa", "br": "br-FR", "da": "da-DK", "eo": "eo", "gl": "gl-ES", "ta": "ta-IN", "tl": "tl"}
LT_OK = {"TYPOS", "GRAMMAR", "PUNCTUATION", "CASING", "TYPOGRAPHY", "COMPOUNDING"}
NO_SPACE = ("zh", "ja")


def local_fix(t, lang=""):
    """Без интернета: пробелы, пробел после запятой, заглавная в начале предложений, точка в конце."""
    t = re.sub(r"\s+", " ", t or "").strip()
    if not t:
        return ""
    if lang in NO_SPACE:
        return t if re.search(r"[。！？.!?]$", t) else t + "。"
    t = re.sub(r"\s+([,;:!?…])", r"\1", t)
    t = re.sub(r"([,;:!?])(?=[^\s\d\"')\]»])", r"\1 ", t)
    t = re.sub(r"(?<=[.!?…])\s+(\w)", lambda m: " " + m.group(1).upper(), t)
    t = t[:1].upper() + t[1:]
    if t[-1] not in ".!?…»\")":
        t += "."
    return t


def lt_fix(t, lang):
    """Онлайн-исправление: LanguageTool (опечатки, грамматика, пунктуация, заглавные). Любой сбой — текст возвращается как был."""
    code = LT_CODE.get(lang, lang)
    data = urllib.parse.urlencode({"text": t, "language": code}).encode()
    req = urllib.request.Request("https://api.languagetool.org/v2/check", data, {"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    res = json.load(urllib.request.urlopen(req, timeout=7))
    out, lim = t, len(t)
    for m in sorted(res.get("matches", []), key=lambda m: -m["offset"]):
        cat = (m.get("rule", {}).get("category", {}) or {}).get("id", "")
        reps = m.get("replacements") or []
        o, n = m["offset"], m["length"]
        if cat not in LT_OK or not reps or o + n > lim:
            continue
        word = t[o:o + n]
        if cat == "TYPOS" and word[:1].isupper() and o > 0:          # имена и названия не «исправляем»
            continue
        out = out[:o] + reps[0]["value"] + out[o + n:]
        lim = o
    return out


def fix_text(t, lang, online=True):
    t = local_fix(t, lang)
    if online and t:
        try:
            t = local_fix(lt_fix(t, lang), lang)
        except Exception:
            pass
    return t


class Dictaphone:
    def __init__(self, tw, init_text="", lang=None, to=None, title="🎙 Диктофон", on_save=None):
        self.tw, self.api, self.P = tw, tw.api, tw.P
        P = self.P
        self.on_save = on_save                                    # режим «текст лекции»: сохранение правок через эту функцию
        self.lang, self.to = lang or tw.src, to or tw.dst
        self.running, self.finishing = False, False
        self.q, self.working = [], 0
        self.cfg = tw.cfg.setdefault("dict", {"items": [], "online": True})
        self.cfg.setdefault("items", []); self.cfg.setdefault("online", True)
        self.win = tk.Toplevel(tw.win)
        self.win.title(title); self.win.configure(bg=P["bg"]); self.win.geometry("760x720")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        names = ["%s (%s)" % (self.api.langs[c][0], c) for c in tw.codes]
        top = tk.Frame(self.win, bg=P["bg"]); top.pack(fill="x", padx=12, pady=(10, 2))
        tk.Label(top, text="Язык диктовки:", bg=P["bg"], fg=P["text"]).pack(side="left")
        self.cb = ttk.Combobox(top, values=names, state="readonly", style="T.TCombobox", width=22)
        self.cb.set(names[tw.codes.index(self.lang)]); self.cb.pack(side="left", padx=8)
        self.cb.bind("<<ComboboxSelected>>", lambda e: setattr(self, "lang", tw.codes[self.cb.current()]))
        self.online = tk.BooleanVar(value=bool(self.cfg["online"]))
        tk.Checkbutton(top, text="Исправлять ошибки и знаки препинания (онлайн)", variable=self.online, bg=P["bg"], fg=P["text"],
                       selectcolor=P["card"], activebackground=P["bg"], activeforeground=P["text"], command=self.opt).pack(side="left", padx=8)
        self.state = tk.Label(self.win, text="Нажмите «Запись» и диктуйте. Пауза в речи — диктофон ждёт следующую фразу.", bg=P["bg"],
                              fg=P["light"], font=("Segoe UI", 11, "bold"), wraplength=720, justify="left")
        self.state.pack(anchor="w", padx=12, pady=(6, 2))
        bar = tk.Frame(self.win, bg=P["bg"]); bar.pack(pady=4)
        self.b_go = tw.btn(bar, "● Запись", "#c62828", self.toggle, font=("Segoe UI", 12, "bold")); self.b_go.pack(side="left", padx=4)
        self.b_stop = tw.btn(bar, "■ Стоп", "deep", self.stop, font=("Segoe UI", 12, "bold")); self.b_stop.pack(side="left", padx=4)
        tw.btn(bar, "📚 Записи", "neutral", self.library).pack(side="left", padx=4)
        tw.btn(bar, "🆕 Новая", "neutral", self.new).pack(side="left", padx=4)
        self.txt = tk.Text(self.win, bg=P["card"], fg=P["text"], insertbackground=P["text"], wrap="word", font=("Segoe UI", 13), bd=0,
                           padx=10, pady=8, height=10, undo=True, highlightthickness=2, highlightbackground=P["deep"], highlightcolor=P["main"])
        self.txt.pack(fill="both", expand=True, padx=12, pady=4)
        act = tk.Frame(self.win, bg=P["bg"]); act.pack(pady=2)
        tw.btn(act, "⧉ Копировать", "main", lambda: self.copy(self.get())).pack(side="left", padx=3)
        tw.btn(act, "➕ Дописать", "deep", self.append_more).pack(side="left", padx=3)
        tw.btn(act, "🔊 Озвучить", "deep", lambda: self.speak(self.get(), self.lang)).pack(side="left", padx=3)
        tw.btn(act, "💾 .txt", "neutral", self.save_file).pack(side="left", padx=3)
        snd = tk.Frame(self.win, bg=P["bg"]); snd.pack(pady=2)
        tk.Label(snd, text="Отправить:", bg=P["bg"], fg=P["sub"]).pack(side="left", padx=4)
        tw.btn(snd, "✉ E-mail", "#2b6cff", self.send_mail).pack(side="left", padx=3)
        tw.btn(snd, "Telegram", "#1e88c8", lambda: self.send_web("https://t.me/share/url?url=%20&text=")).pack(side="left", padx=3)
        tw.btn(snd, "WhatsApp", "#1fa463", lambda: self.send_web("https://wa.me/?text=")).pack(side="left", padx=3)
        tw.btn(snd, "Другой мессенджер", "neutral", lambda: (self.copy(self.get()), self.say("Текст скопирован — вставьте его в любой мессенджер."))).pack(side="left", padx=3)
        tr = tk.Frame(self.win, bg=P["bg"]); tr.pack(fill="x", padx=12, pady=(8, 0))
        tk.Label(tr, text="Перевести на:", bg=P["bg"], fg=P["text"]).pack(side="left")
        self.cb2 = ttk.Combobox(tr, values=names, state="readonly", style="T.TCombobox", width=22)
        self.cb2.set(names[tw.codes.index(self.to)]); self.cb2.pack(side="left", padx=8)
        self.cb2.bind("<<ComboboxSelected>>", lambda e: setattr(self, "to", tw.codes[self.cb2.current()]))
        tw.btn(tr, "🌐 Перевести", "main", self.translate, pady=3).pack(side="left", padx=3)
        tw.btn(tr, "🔊 Озвучить перевод", "deep", lambda: self.speak(self.out.get("1.0", "end").strip(), self.to), pady=3).pack(side="left", padx=3)
        tw.btn(tr, "⧉", "neutral", lambda: self.copy(self.out.get("1.0", "end").strip()), pady=3).pack(side="left", padx=3)
        self.out = tk.Text(self.win, bg=P["card"], fg=P["text"], insertbackground=P["text"], wrap="word", font=("Segoe UI", 13), bd=0,
                           padx=10, pady=8, height=6, undo=True, highlightthickness=2, highlightbackground=P["deep"], highlightcolor=P["main"])
        self.out.pack(fill="both", expand=True, padx=12, pady=(4, 10))
        self.saved_id = None
        if init_text:
            self.txt.insert("1.0", init_text)
            self.say("Текст открыт. Его можно править, копировать, дописывать голосом, переводить, озвучивать и отправлять.")

    # ---------------------------------------------------------------- служебное
    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False

    def say(self, s):
        self.api.ui(lambda: self.state.config(text=s) if self.alive() else None)

    def opt(self):
        self.cfg["online"] = bool(self.online.get()); self.api.save()

    def get(self):
        return self.txt.get("1.0", "end").strip()

    def copy(self, s):
        if s:
            self.win.clipboard_clear(); self.win.clipboard_append(s)
            self.say("Скопировано.")

    def new(self):
        if self.running:
            self.stop()
        self.txt.delete("1.0", "end"); self.out.delete("1.0", "end"); self.saved_id = None
        self.say("Новая запись. Нажмите «Запись».")

    def close(self):
        self.running = False
        self.finishing = True
        self.save_item()
        try:
            self.win.destroy()
        except Exception:
            pass

    # ---------------------------------------------------------------- запись
    def toggle(self):
        if self.running:                                          # пауза: текст остаётся, запись можно продолжить
            self.running = False
            self.b_go.config(text="● Продолжить")
            self.say("Пауза. Нажмите «Продолжить» — текст допишется дальше, или «Стоп» — сохранить.")
        else:
            self.start()

    def start(self):
        self.running = True; self.finishing = False
        self.b_go.config(text="⏸ Пауза")
        self.say("Слушаю… диктуйте. Паузу в речи диктофон переждёт.")
        threading.Thread(target=self.capture, daemon=True).start()
        if not getattr(self, "_proc", None) or not self._proc.is_alive():
            self._proc = threading.Thread(target=self.process, daemon=True); self._proc.start()

    def append_more(self):
        if not self.running:
            self.txt.mark_set("insert", "end-1c")
            self.start()

    def stop(self):
        was = self.running
        self.running = False; self.finishing = True
        self.b_go.config(text="● Запись")
        self.say("Дописываю последнее и сохраняю…" if (was or self.q or self.working) else "Остановлено.")
        threading.Thread(target=self._finalize, daemon=True).start()

    def _finalize(self):
        for _ in range(900):
            if not self.q and not self.working:
                break
            time.sleep(0.2)
        self.api.ui(self._done)

    def _done(self):
        if not self.alive():
            return
        self.save_item()
        self.say("Готово: текст сохранён. Его можно копировать, дописать, перевести, озвучить или отправить.")

    def capture(self):
        try:
            mic = Mic()
        except Exception as e:
            self.say("Микрофон недоступен: %s" % e); self.running = False
            self.api.ui(lambda: self.b_go.config(text="● Запись")); return
        try:
            buf, started, quiet_since, noise = [], False, None, []
            while self.running:
                x = mic.read()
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
                if started and (quiet_since and time.time() - quiet_since > 1.2 or sum(len(b) for b in buf) > mic.rate * 25):
                    self._push(buf, mic.rate); buf, started, quiet_since = [], False, None
            if started:                                            # пауза/стоп: не потерять недосказанное
                self._push(buf, mic.rate)
        finally:
            mic.close()

    def _push(self, buf, rate):
        seg = np.concatenate(buf)
        if len(seg) > rate * 0.5:
            self.q.append((self.api.to16k(seg, rate).astype(np.float32), self.lang))

    def process(self):
        self.api.com_init()
        while True:
            if not self.q:
                if not self.running and self.finishing:
                    return
                if not self.running and not self.finishing:
                    time.sleep(0.3)
                    if not self.q and not self.running:
                        return
                time.sleep(0.1)
                continue
            audio, lang = self.q.pop(0)
            self.working = 1
            try:
                text, _l = self.api.transcribe(audio, lang)
                text = clean(text)
                if text:
                    fixed = fix_text(text, lang, bool(self.online.get()))
                    self.api.ui(lambda t=fixed: self.add_text(t))
            except Exception as e:
                self.api.log("Диктофон: %s" % e)
                self.say("Ошибка распознавания: %s" % e)
            finally:
                self.working = 0

    def add_text(self, t):
        if not self.alive() or not t:
            return
        cur = self.txt.get("1.0", "end").rstrip("\n")
        self.txt.insert("end-1c", ("" if not cur or cur.endswith("\n") else " ") + t)
        self.txt.see("end")

    # ---------------------------------------------------------------- использование текста
    def save_item(self):
        t = self.get()
        if not t:
            return
        if self.on_save:
            self.on_save(t)
            return
        items = self.cfg["items"]
        if self.saved_id is not None and self.saved_id < len(items) and items[self.saved_id]["text"] is not None:
            items[self.saved_id].update(text=t, lang=self.lang)
        else:
            items.insert(0, {"t": time.strftime("%d.%m.%Y %H:%M"), "lang": self.lang, "text": t}); self.saved_id = 0
            del items[100:]
        self.api.save()

    def library(self):
        items = self.cfg["items"]
        if not items:
            self.say("Сохранённых записей пока нет."); return
        w = tk.Toplevel(self.win); w.title("Записи диктофона"); w.configure(bg=self.P["bg"]); w.geometry("520x380")
        lb = tk.Listbox(w, bg=self.P["card"], fg=self.P["text"], font=("Segoe UI", 11), activestyle="none", selectbackground=self.P["main"])
        lb.pack(fill="both", expand=True, padx=10, pady=10)
        for it in items:
            lb.insert("end", "%s — %s" % (it["t"], it["text"][:60].replace("\n", " ")))

        def pick(_=None):
            s = lb.curselection()
            if s:
                it = items[s[0]]
                self.txt.delete("1.0", "end"); self.txt.insert("1.0", it["text"]); self.saved_id = s[0]; w.destroy()
        lb.bind("<Double-Button-1>", pick)
        self.tw.btn(w, "Открыть выбранную", "main", pick).pack(pady=(0, 10))

    def save_file(self):
        t = self.get()
        if not t:
            return
        p = filedialog.asksaveasfilename(parent=self.win, defaultextension=".txt", initialfile="Диктовка.txt", filetypes=[("Текст", "*.txt")])
        if p:
            with open(p, "w", encoding="utf-8") as f:
                f.write(t + "\n")
            self.say("Сохранено: %s" % p)

    def translate(self):
        t = self.get()
        if not t:
            self.say("Нет текста для перевода."); return
        src, dst = self.lang, self.to
        self.say("Перевожу…")

        def work():
            try:
                r = self.api.translate(t, src, dst) if src != dst else t
            except Exception as e:
                self.say("Не удалось перевести: %s" % e); return

            def done():
                if self.alive():
                    self.out.delete("1.0", "end"); self.out.insert("1.0", r); self.say("Перевод готов.")
            self.api.ui(done)
        threading.Thread(target=work, daemon=True).start()

    def speak(self, t, lang):
        if not t:
            return
        self.say("Озвучиваю…")

        def work():
            try:
                self.api.com_init()
                self.api.new_tts().speak(t, lang, threading.Event(), 100)
                self.say("Готово.")
            except Exception as e:
                self.say("Озвучка не получилась: %s" % e)
        threading.Thread(target=work, daemon=True).start()

    def send_mail(self):
        t = self.get()
        if not t:
            return
        q = urllib.parse.quote(t)
        if len(q) > 1800:                                          # длинный текст в ссылку не помещается — через буфер
            self.copy(t); q = ""; self.say("Текст длинный: он скопирован — вставьте его в письмо (Ctrl+V).")
        webbrowser.open("mailto:?subject=%s&body=%s" % (urllib.parse.quote("Диктовка " + time.strftime("%d.%m.%Y")), q))

    def send_web(self, base):
        t = self.get()
        if not t:
            return
        q = urllib.parse.quote(t)
        if len(q) > 1800:
            self.copy(t); webbrowser.open(base.split("text=")[0] + "text=" + urllib.parse.quote("(вставьте скопированный текст)"))
            self.say("Текст длинный: он скопирован — вставьте его в сообщение (Ctrl+V).")
        else:
            webbrowser.open(base + q)
