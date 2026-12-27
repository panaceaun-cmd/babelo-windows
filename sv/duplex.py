# -*- coding: utf-8 -*-
"""Режим «собеседник» в Talking Translator: программа сама слушает комнату, по голосу и языку понимает, кто сейчас говорит (я или собеседник),
переводит сказанное тому, кому оно нужно, и (если есть два наушника) отправляет перевод в нужное ухо.

Голос сравнивается по «отпечатку» (MFCC + высота голоса), который запоминается один раз: я нажимаю свой микрофон и говорю фразу,
собеседник нажимает свой и говорит фразу. Только numpy, без дополнительных моделей."""
import os
import json
import wave
import threading
import time
import queue

import numpy as np

SR = 16000


# ------------------------------------------------------------------ голосовой отпечаток
def _mel_fb(n_mels=26, n_fft=512, sr=SR, fmin=80.0, fmax=7600.0):
    def hz2mel(h): return 2595.0 * np.log10(1.0 + h / 700.0)
    def mel2hz(m): return 700.0 * (10.0 ** (m / 2595.0) - 1.0)
    pts = mel2hz(np.linspace(hz2mel(fmin), hz2mel(fmax), n_mels + 2))
    bins = np.floor((n_fft + 1) * pts / sr).astype(int)
    fb = np.zeros((n_mels, n_fft // 2 + 1), dtype=np.float32)
    for i in range(1, n_mels + 1):
        l, c, r = bins[i - 1], bins[i], bins[i + 1]
        for k in range(l, c):
            fb[i - 1, k] = (k - l) / max(1, c - l)
        for k in range(c, r):
            fb[i - 1, k] = (r - k) / max(1, r - c)
    return fb


_FB = None
_DCT = None


def _tables():
    global _FB, _DCT
    if _FB is None:
        _FB = _mel_fb()
        n = 26
        k = np.arange(20)[:, None]
        _DCT = np.cos(np.pi * k * (2 * np.arange(n)[None, :] + 1) / (2 * n)).astype(np.float32)
    return _FB, _DCT


def _f0(frame, sr=SR):
    """Высота голоса кадра по автокорреляции (Гц) или 0, если кадр не звонкий."""
    x = frame - frame.mean()
    if np.max(np.abs(x)) < 1e-4:
        return 0.0
    ac = np.correlate(x, x, "full")[len(x) - 1:]
    lo, hi = int(sr / 400), int(sr / 70)
    if hi >= len(ac):
        return 0.0
    seg = ac[lo:hi]
    k = int(np.argmax(seg))
    if ac[0] <= 0 or seg[k] / ac[0] < 0.30:
        return 0.0
    return sr / (lo + k)


def voiceprint(audio):
    """Вектор признаков голоса: средние и разброс MFCC по звонким кадрам + медианная высота голоса. None, если речи слишком мало."""
    x = np.asarray(audio, dtype=np.float32)
    if len(x) < SR // 2:
        return None
    x = np.append(x[0], x[1:] - 0.97 * x[:-1])
    fl, hop = 400, 160
    n = 1 + (len(x) - fl) // hop
    if n < 10:
        return None
    idx = np.arange(fl)[None, :] + hop * np.arange(n)[:, None]
    fr = x[idx] * np.hamming(fl).astype(np.float32)
    en = (fr ** 2).mean(axis=1)
    keep = en > np.percentile(en, 40)                              # только громкие кадры (речь), без пауз
    if keep.sum() < 8:
        return None
    fb, dct = _tables()
    spec = np.abs(np.fft.rfft(fr[keep], 512, axis=1)) ** 2
    mel = np.log(spec @ fb.T + 1e-8)
    mf = mel @ dct.T                                               # (кадры, 20)
    m = mf[:, 1:]
    f0s = [_f0(f) for f in (x[idx[keep]][:60])]
    f0s = [v for v in f0s if v > 0]
    f0 = float(np.median(f0s)) if len(f0s) >= 4 else 0.0
    return {"m": m.mean(axis=0), "s": m.std(axis=0), "f0": f0}


def distance(a, b):
    """Чем меньше, тем голоса похожи сильнее."""
    if a is None or b is None:
        return 9.9
    dm = float(np.linalg.norm(a["m"] - b["m"]) / 6.0)
    ds = float(np.linalg.norm(a["s"] - b["s"]) / 6.0)
    if a["f0"] > 0 and b["f0"] > 0:
        df = abs(np.log(a["f0"] / b["f0"])) * 2.5
    else:
        df = 0.4
    return dm + 0.5 * ds + df


def blend(old, new, k=0.2):
    if old is None:
        return new
    if new is None:
        return old
    f0 = new["f0"] if old["f0"] <= 0 else (old["f0"] if new["f0"] <= 0 else float(np.exp((1 - k) * np.log(old["f0"]) + k * np.log(new["f0"]))))
    return {"m": (1 - k) * old["m"] + k * new["m"], "s": (1 - k) * old["s"] + k * new["s"], "f0": f0}


# ------------------------------------------------------------------ режим
class Duplex:
    """Слушает микрофон непрерывно, режет речь на фразы, определяет говорящего, переводит и озвучивает."""
    def __init__(self, tw):
        self.tw = tw
        self.vp = [None, None]                                     # отпечатки: 0 — я, 1 — собеседник
        self.running = False
        self.enrolling = True
        self.q = queue.Queue()
        self.stop_evt = threading.Event()
        self.speaking = False
        self.last_warn = 0.0
        self.t_busy = 0.0
        self.dir = None
        self.n = 0

    def session_dir(self):
        """Папка записи разговора: Документы\\Super Translation Panacea\\Conversations\\conv_ДАТА_ВРЕМЯ."""
        if self.dir is None:
            base = os.path.join(os.path.expanduser("~"), "Documents")
            if not os.path.isdir(base):
                base = os.path.expanduser("~")
            self.dir = os.path.join(base, "Super Translation Panacea", "Conversations", "conv_" + time.strftime("%Y%m%d_%H%M%S"))
            os.makedirs(self.dir, exist_ok=True)
        return self.dir

    def save_phrase(self, audio, side, src, dst, text, tr):
        """Сохраняет оригинал речи (wav), текст оригинала и перевод (txt + jsonl)."""
        try:
            d = self.session_dir()
            self.n += 1
            who = "ya" if side == 0 else "sobesednik"
            name = "%03d_%s_%s.wav" % (self.n, time.strftime("%H%M%S"), who)
            pcm = (np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes()
            with wave.open(os.path.join(d, name), "wb") as wf:
                wf.setnchannels(1)
                wf.setsampwidth(2)
                wf.setframerate(SR)
                wf.writeframes(pcm)
            stamp = time.strftime("%d.%m.%Y %H:%M:%S")
            with open(os.path.join(d, "razgovor.txt"), "a", encoding="utf-8") as f:
                f.write("[%s] %s (%s → %s)  аудио: %s\n  Оригинал: %s\n  Перевод:  %s\n\n" % (
                    stamp, "Я" if side == 0 else "Собеседник", src, dst, name, text, tr))
            with open(os.path.join(d, "razgovor.jsonl"), "a", encoding="utf-8") as f:
                f.write(json.dumps({"time": stamp, "speaker": "me" if side == 0 else "partner", "src": src, "dst": dst,
                                    "original": text, "translation": tr, "audio": name}, ensure_ascii=False) + "\n")
        except Exception as e:
            self.tw.api.log("Собеседник: не сохранилось: %s" % e)

    # --- запоминание голосов
    def enroll(self, side, audio16k):
        vp = voiceprint(audio16k)
        if vp is None:
            return False
        self.vp[side] = vp
        return True

    def ready(self):
        return self.vp[0] is not None and self.vp[1] is not None

    def start(self):
        if self.running:
            return
        self.running = True
        self.dir, self.n = None, 0                                   # новый разговор — новая папка
        self.enrolling = False
        self.stop_evt.clear()
        threading.Thread(target=self._capture, daemon=True).start()
        threading.Thread(target=self._worker, daemon=True).start()

    def stop(self):
        self.running = False
        self.stop_evt.set()
        try:
            self.q.put_nowait(None)
        except Exception:
            pass

    # --- захват и нарезка на фразы
    def _capture(self):
        tw = self.tw
        try:
            tw.api.com_init()
            from sv import lecrec
            from sv.talk import Mic
            mic = Mic()
        except Exception as e:
            tw.api.log("Собеседник: микрофон не открылся: %s" % e)
            tw.say("Микрофон не открылся: %s" % e)
            self.running = False
            return
        agc = lecrec.Agc(0.0)
        agc.MAX_GAIN = tw.mic_max_gain()
        rate = mic.rate
        pre, buf = [], []
        speech = False
        quiet_chunks = 0
        noise = 0.01
        t_chunk = 1024.0 / rate
        try:
            while self.running and not self.stop_evt.is_set():
                x, _g = agc.apply(mic.read())
                if self.speaking and not tw.cfg.get("dup_phones", False):   # без наушников: не слушаем собственную озвучку перевода
                    pre, buf, speech, quiet_chunks = [], [], False, 0
                    continue
                rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
                tw.level = rms
                thr = max(0.012, 3.0 * noise)
                if not speech:
                    noise = 0.97 * noise + 0.03 * rms
                    pre.append(x)
                    pre = pre[-5:]
                    if rms > thr:
                        speech, buf, quiet_chunks = True, list(pre), 0
                    continue
                buf.append(x)
                quiet_chunks = quiet_chunks + 1 if rms <= thr else 0
                dur = len(buf) * t_chunk
                if quiet_chunks * t_chunk >= 0.9 or dur >= 14.0:
                    audio = np.concatenate(buf)
                    speech, buf, pre, quiet_chunks = False, [], [], 0
                    if dur - quiet_chunks * t_chunk >= 0.5:
                        self.q.put((tw.api.to16k(audio, rate).astype(np.float32), time.time(), dur))
        finally:
            mic.close()
            tw.level = 0.0

    # --- обработка фраз
    def _decide(self, audio):
        """(сторона 0/1, текст, язык): по голосу и по языку речи."""
        tw = self.tw
        vp = voiceprint(audio)
        d0, d1 = distance(vp, self.vp[0]), distance(vp, self.vp[1])
        voice_side = 0 if d0 <= d1 else 1
        margin = abs(d0 - d1) / (d0 + d1 + 1e-6)
        text, lang = "", None
        if margin < 0.25 and tw.src != tw.dst:
            try:
                text, lang = tw.api.transcribe(audio, None)               # язык определяет сама модель
            except Exception:
                text, lang = "", None
        side = voice_side
        if lang == tw.src and lang != tw.dst:
            side = 0
        elif lang == tw.dst and lang != tw.src:
            side = 1
        want = tw.src if side == 0 else tw.dst
        if not text or lang != want:                                      # язык не совпал с выбранной стороной: распознаём заново на её языке
            text, lang = tw.api.transcribe(audio, want)
        # если голос явно чужой, но язык совпал — доверяем языку; иначе голос уточняем (память подстраивается под говорящего)
        if margin > 0.15 and side == voice_side:
            self.vp[side] = blend(self.vp[side], vp)
        return side, text, want, margin

    def _worker(self):
        tw = self.tw
        tw.api.com_init()
        while self.running:
            item = self.q.get()
            if item is None or not self.running:
                break
            audio, t_end, dur = item
            try:
                self._handle(audio, t_end, dur)
            except Exception as e:
                tw.api.log("Собеседник: %s" % e)
                tw.say("Ошибка: %s" % e)

    def _handle(self, audio, t_end, dur):
        tw = self.tw
        from sv.talk import clean
        late = time.time() - t_end
        backlog = self.q.qsize()
        t0 = time.time()
        tw.say("Распознаю…")
        side, text, lang, margin = self._decide(audio)
        text = clean(text)
        if not text:
            return
        who = "я" if side == 0 else "собеседник"
        src, dst = (tw.src, tw.dst) if side == 0 else (tw.dst, tw.src)
        tr = tw.api.translate(text, src, dst)
        tw.set_result(text, tr, side)
        tw.add_hist(text, tr, src, dst)
        self.save_phrase(audio, side, src, dst, text, tr)
        tw.say("Говорит: %s. Перевожу и озвучиваю…" % who)
        # отстаём от речи — просим говорить медленнее (на языке говорящего, в его ухо)
        slow = backlog >= 1 or late > max(10.0, 3.0 * dur)
        if slow and time.time() - self.last_warn > 25:
            self.last_warn = time.time()
            tw.say("Не успеваю переводить — говорите помедленнее.")
            try:
                warn = tw.api.translate("Говорите помедленнее.", "ru", src) if src != "ru" else "Говорите помедленнее."
                self._speak(warn, src, side)
            except Exception:
                pass
        self._speak(tr, dst, 1 - side)                                    # перевод — тому, кто его слушает: «я» → в ухо собеседника и наоборот
        tw.say("Слушаю…")

    # --- озвучка с выбором уха
    def _speak(self, text, lang, ear_side):
        """ear_side: 0 — слушатель я (моё ухо), 1 — слушатель собеседник. Без двух наушников говорит обычно (в оба)."""
        tw = self.tw
        self.speaking = True
        try:
            phones = bool(tw.cfg.get("dup_phones", False))
            tts = tw.api.new_tts()
            if not phones:
                tts.speak(text, lang, threading.Event(), None)
                return
            left_is_me = tw.cfg.get("dup_my_ear", "left") == "left"
            to_left = (ear_side == 0) == left_is_me
            path = None
            try:
                path = tts.prefile(text, lang, int(tw.api.cfg.get("speed", 100)))
            except Exception:
                path = None
            if not path or not self._play_pan(path, 1.0 if to_left else 0.0, 0.0 if to_left else 1.0):
                tts.speak(text, lang, threading.Event(), None)            # нет файла или нет pygame — обычный голос в оба уха
        finally:
            time.sleep(0.4 if not tw.cfg.get("dup_phones", False) else 0.05)
            self.speaking = False

    def _play_pan(self, path, left, right):
        try:
            import os
            import pygame
            if not pygame.mixer.get_init():
                pygame.mixer.init()
            snd = pygame.mixer.Sound(path)
            vol = max(0.0, min(1.5, float(self.tw.api.cfg.get("volume", 100)) / 100.0))
            snd.set_volume(min(1.0, vol))
            ch = snd.play()
            if ch is None:
                return False
            ch.set_volume(left, right)
            while ch.get_busy() and self.running:
                time.sleep(0.04)
            try:
                os.remove(path)
            except Exception:
                pass
            return True
        except Exception as e:
            self.tw.api.log("Собеседник: стерео-озвучка недоступна (%s)" % e)
            return False


# ------------------------------------------------------------------ окно режима
def open_window(tw):
    """Окно «Собеседник»: запомнить два голоса, выбрать наушники, запустить/остановить."""
    import tkinter as tk
    P = tw.P
    old = getattr(tw, "dup_win", None)
    try:
        if old is not None and old.winfo_exists():
            old.lift()
            return
    except Exception:
        pass
    if getattr(tw, "dup", None) is None:
        tw.dup = Duplex(tw)
    D = tw.dup
    w = tk.Toplevel(tw.win)
    tw.dup_win = w
    w.title("Режим «Собеседник»")
    w.configure(bg=P["bg"])
    w.transient(tw.win)
    w.geometry("+%d+%d" % (tw.win.winfo_rootx() + 40, tw.win.winfo_rooty() + 60))
    L = lambda t, **k: tk.Label(w, text=t, bg=P["bg"], fg=P["text"], justify="left", wraplength=470, anchor="w", **k)
    L("Программа сама определяет, кто говорит: я или собеседник — по голосу и языку, и переводит сказанное тому, кому нужно.",
      font=("Segoe UI", 10)).pack(fill="x", padx=16, pady=(14, 6))
    L("Шаг 1. Один раз запомните голоса: нажмите кнопку и скажите любую фразу (3–5 секунд).", font=("Segoe UI", 10, "bold")).pack(fill="x", padx=16, pady=(6, 4))
    st = [tk.StringVar(), tk.StringVar()]

    def paint():
        for i in (0, 1):
            st[i].set("✔ голос запомнен" if D.vp[i] is not None else "— не записан")
    paint()

    def enroll(side):
        if D.running or tw.busy:
            tw.say("Сначала остановите перевод")
            return
        tw.busy, tw.active = True, side
        tw.stop_evt.clear()

        def job():
            try:
                tw.api.com_init()
                tw.say("Говорите (%s)…" % ("я" if side == 0 else "собеседник"))
                a = tw.record(10)
                if a is None or len(a) < 8000 or not D.enroll(side, a):
                    tw.say("Голос не записался: говорите дольше и громче")
                else:
                    tw.say("Голос запомнен")
                    if D.ready() and not D.running:
                        tw.api.ui(toggle)                           # оба голоса записаны — слушаем сразу, без лишних нажатий
            except Exception as e:
                tw.say("Ошибка: %s" % e)
            finally:
                tw.busy = False
                tw.api.ui(paint)
        threading.Thread(target=job, daemon=True).start()

    for i, name in ((0, "🎙 Мой голос"), (1, "🎙 Голос собеседника")):
        row = tk.Frame(w, bg=P["bg"])
        row.pack(fill="x", padx=16, pady=3)
        tw.btn(row, name, "main", lambda s=i: enroll(s), pady=3).pack(side="left")
        tk.Label(row, textvariable=st[i], bg=P["bg"], fg=P["text"], font=("Segoe UI", 10)).pack(side="left", padx=12)

    L("Шаг 2. Наушники.", font=("Segoe UI", 10, "bold")).pack(fill="x", padx=16, pady=(10, 2))
    v_ph = tk.BooleanVar(value=bool(tw.cfg.get("dup_phones", False)))
    v_ear = tk.StringVar(value=tw.cfg.get("dup_my_ear", "left"))

    def save_opts():
        tw.cfg["dup_phones"] = bool(v_ph.get())
        tw.cfg["dup_my_ear"] = v_ear.get()
        tw.api.save()
    tk.Checkbutton(w, text="У меня два наушника: один я, другой отдаю собеседнику", variable=v_ph, command=save_opts, bg=P["bg"], fg=P["text"],
                   selectcolor=P["card"], activebackground=P["bg"], font=("Segoe UI", 10), anchor="w").pack(fill="x", padx=16)
    fr = tk.Frame(w, bg=P["bg"])
    fr.pack(fill="x", padx=36, pady=2)
    tk.Label(fr, text="Мой наушник:", bg=P["bg"], fg=P["text"], font=("Segoe UI", 10)).pack(side="left")
    for val, t in (("left", "левый"), ("right", "правый")):
        tk.Radiobutton(fr, text=t, value=val, variable=v_ear, command=save_opts, bg=P["bg"], fg=P["text"], selectcolor=P["card"],
                       activebackground=P["bg"], font=("Segoe UI", 10)).pack(side="left", padx=8)
    L("В мой наушник идёт перевод слов собеседника, в наушник собеседника — перевод моих слов. Без наушников каждый перевод звучит из динамиков "
      "сразу после фразы (мои слова — на языке собеседника, его слова — на моём), в это время микрофон не слушает.", font=("Segoe UI", 9)).pack(fill="x", padx=16, pady=(2, 8))

    run_txt = tk.StringVar(value="▶ Начать")

    def toggle():
        if D.running:
            D.stop()
            run_txt.set("▶ Начать")
            tw.say("Режим «Собеседник» остановлен")
            return
        if not D.ready():
            tw.say("Сначала запишите оба голоса (шаг 1)")
            return
        if tw.busy:
            tw.say("Подождите: микрофон занят")
            return
        save_opts()
        D.start()
        run_txt.set("■ Остановить")
        tw.say("Слушаю…")
    row = tk.Frame(w, bg=P["bg"])
    row.pack(fill="x", padx=16, pady=(4, 14))
    b = tw.btn(row, "■ Остановить", "orange", toggle, minw=190)
    b.config(textvariable=run_txt)
    b.pack(side="left")

    def open_dir():
        try:
            d = D.dir or os.path.dirname(D.session_dir())
            os.startfile(d)
        except Exception as e:
            tw.say("Папка не открылась: %s" % e)
    tw.btn(row, "📂 Записи", "neutral", open_dir).pack(side="left", padx=10)

    def on_close():
        if D.running:
            D.stop()
        tw.dup_win = None
        w.destroy()
    w.protocol("WM_DELETE_WINDOW", on_close)
