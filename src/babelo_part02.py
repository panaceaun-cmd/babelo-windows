        """В переводимом видео сейчас идёт реклама."""
        a = self.active()
        return bool(a and a[0].get("ad"))

    def snapshot(self):
        a = self.active()
        return (dict(a[0]), a[1]) if a else ({}, 0.0)

    def external_tabs(self):
        """Вкладки обычных браузеров пользователя (расширение Video Translation установлено в них): играющие первыми."""
        with self.lock:
            now = time.time()
            ks = [k for k, v in self.tabs.items() if not k.startswith("bi-") and now - v["t"] < 3.0]
            return sorted(ks, key=lambda k: (not self.tabs[k]["state"].get("playing"), -self.tabs[k]["t"]))

    def builtin_tabs(self):
        with self.lock:
            now = time.time()
            return [k for k, v in self.tabs.items() if k.startswith("bi-") and now - v["t"] < 3.0]

    def tab_state(self, tid):
        with self.lock:
            v = self.tabs.get(tid)
            return dict(v["state"]) if v else {}

    def pin_best(self, prefer=None):
        """Прикрепляемся к вкладке с играющим видео (или самой свежей): её и переводим."""
        with self.lock:
            now = time.time()
            k = prefer if (prefer in self.tabs and now - self.tabs[prefer]["t"] < 3.0) else self._best(now)
            self.pinned = k
            self.pinned_vkey = self.tabs[k]["state"].get("vkey") if k is not None else None
            return k

    def unpin(self):
        with self.lock:
            self.pinned = None
            self.pinned_vkey = None
            self.cmds = []

    def switch_candidate(self):
        """("video", вкладка) — в той же вкладке открыто другое видео; ("tab", вкладка) — заиграло видео в другой вкладке."""
        with self.lock:
            if self.pinned is None:
                return None
            now = time.time()
            p = self.tabs.get(self.pinned)
            pinned_fresh = p is not None and now - p["t"] < 1.5
            if pinned_fresh and p["state"].get("vkey") != self.pinned_vkey:
                return ("video", self.pinned)
            if pinned_fresh and p["state"].get("playing"):
                return None
            for k, v in self.tabs.items():
                if k != self.pinned and now - v["t"] < 1.5 and v["state"].get("playing"):
                    return ("tab", k)
            return None

    def playing_tab(self, prefix):
        """(вкладка, видео) играющей вкладки с таким началом номера — например "bi-" у встроенного браузера."""
        with self.lock:
            now = time.time()
            for k, v in self.tabs.items():
                if k.startswith(prefix) and now - v["t"] < 1.5 and v["state"].get("playing"):
                    return (k, v["state"].get("vkey"))
            return None

    def send(self, typ, t=None, extra=None):
        with self.lock:
            cid = self.next_id
            self.next_id += 1
            cmd = {"id": cid, "type": typ, "t": t, "tab": self.pinned if self.pinned is not None else self._best(time.time())}
            if extra:
                cmd.update(extra)
            self.cmds.append(cmd)
            return cid

    def put_result(self, cid, data):
        with self.lock:
            self.results[cid] = data

    def request(self, typ, payload=None, timeout=15.0):
        """Команда расширению с ответом (например, получить субтитры видео)."""
        cid = self.send(typ, None, payload or {})
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if cid in self.results:
                    return self.results.pop(cid)
            time.sleep(0.05)
        return None

    def wait_ack(self, cid, timeout):
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self.lock:
                if cid in self.done:
                    return True
            time.sleep(0.03)
        return False

BRIDGE = Bridge()

class MediaCtl:
    """Управление плеером Windows (YouTube в Chrome/Edge, Spotify и др.): позиция, пауза, перемотка."""
    def __init__(self):
        self.err = ""
        self.src = "win"
        self.seek_broken = False
        self.mgr = None
        self.state = None
        self.state_t = 0.0
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, daemon=True).start()
        threading.Thread(target=self._poll, daemon=True).start()

    def _run(self, coro, timeout=3.0):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(timeout)

    async def _session(self):
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionManager as M
        if self.mgr is None:
            self.mgr = await M.request_async()
        return self.mgr.get_current_session()

    async def _info(self):
        from winsdk.windows.media.control import GlobalSystemMediaTransportControlsSessionPlaybackStatus as PS
        s = await self._session()
        if s is None:
            return None
        pb = s.get_playback_info()
        tl = s.get_timeline_properties()
        playing = pb.playback_status == PS.PLAYING
        pos = tl.position.total_seconds()
        rate = float(pb.playback_rate or 1.0)
        try:
            if playing:
                pos += max(0.0, (datetime.datetime.now(datetime.timezone.utc) - tl.last_updated_time).total_seconds()) * rate
        except Exception:
            pass
        seek = bool(pb.controls.is_playback_position_enabled) and tl.end_time.total_seconds() > 0
        return {"pos": int(pos * 1000), "playing": playing, "seek": seek, "rate": rate}

    def refresh(self):
        if BRIDGE.fresh():                                   # расширение браузера: точная позиция и перемотка
            snap, t = BRIDGE.snapshot()
            self.state = {"pos": int(float(snap.get("pos", 0)) * 1000), "playing": bool(snap.get("playing")),
                          "seek": bool(snap.get("seek")), "rate": float(snap.get("rate") or 1.0), "ad": bool(snap.get("ad"))}
            self.state_t = t
            if self.src != "ext":
                self.src = "ext"
                self.seek_broken = False
            self.err = ""
            return
        self.src = "win"
        try:
            self.state = self._run(self._info())
            self.state_t = time.time()
            self.err = ""
        except Exception as e:
            self.state = None
            self.err = str(e)[:100]

    def _poll(self):
        while True:
            self.refresh()
            time.sleep(0.25)

    def info(self):
        return self.state

    def available(self):
        return self.state is not None

    def can_seek(self):
        return self.state is not None and self.state["seek"]

    def position_ms(self):
        st = self.state
        if st is None:
            return None
        pos = st["pos"]
        if st["playing"]:
            pos += int((time.time() - self.state_t) * 1000 * st["rate"])
        return pos

    def pause_system(self):
        """Пауза через Windows (мультимедиа-сеанс браузера) — работает и без расширения."""
        return self._call("try_pause_async", force_win=True)

    def _call(self, name, *args, force_win=False):
        if self.src == "ext" and BRIDGE.fresh() and not force_win:
            typ = {"try_play_async": "play", "try_pause_async": "pause",
                   "try_change_playback_position_async": "seek"}[name]
            cid = BRIDGE.send(typ, (args[0] / 1e7) if args else None)      # 100-нс тики -> секунды
            ok = BRIDGE.wait_ack(cid, 1.2)
            self.refresh()
            return ok

        async def go():
            s = await self._session()
            if s is None:
                return False
            return await getattr(s, name)(*args)
        try:
            ok = self._run(go())
        except Exception as e:
            log("плеер: %s" % e)
            ok = False
        self.refresh()
        return ok

    def play(self):
        return self._call("try_play_async")

    def pause(self):
        return self._call("try_pause_async")

    def seek(self, ms):
        return self._call("try_change_playback_position_async", int(ms) * 10000)

    def wait_near(self, ms, timeout=3.0, tol=None):
        """Ждёт, пока позиция плеера окажется рядом с ms (после перемотки). False — перемотка не сработала."""
        tol = tol if tol is not None else (700 if self.src == "ext" else 2500)
        t0 = time.time()
        while time.time() - t0 < timeout:
            p = self.position_ms()
            if p is not None and abs(p - ms) < tol:
                return True
            time.sleep(0.05)
            self.refresh()
        return False

# ---------------------------------------------------------------- движок перевода
def com_init():
    for mod in ("pythoncom", "comtypes"):
        try:
            __import__(mod).CoInitialize()
        except Exception:
            pass

SENT_END_RE = re.compile(r'[.!?…。！？]["\')»”]*\s*$')

class Phrase:
    def __init__(self, audio, t, prep, start, end):
        self.audio, self.t, self.prep, self.start, self.end = audio, t, prep, start, end

class AnyEvent:
    """Событие «остановить»: срабатывает, если сработало любое из переданных."""
    def __init__(self, *evts):
        self.evts = evts

    def is_set(self):
        return any(e.is_set() for e in self.evts)

class Restart(Exception):
    """Видео обновили, запустили заново или перемотали: подгрузка начинается с нового места."""

class Item:
    """Подготовленная фраза непрерывного перевода: когда она звучит в видео и что сказать."""
    def __init__(self, start, end, sub, speak, mp3, pct):
        self.start, self.end, self.sub, self.speak, self.mp3, self.pct = start, end, sub, speak, mp3, pct

class Engine:
    def __init__(self, app):
        self.app = app
        self.stop_evt = threading.Event()
        self.gate = False                  # True: свой голос играет, звук не слушаем
        self.phase = 0                     # 0 обычный, 1 подготовка блока, 2 показ блока с переводом
        self.ad_until = 0.0                # реклама в плеере: пока она идёт (и чуть после), «паузу» и «перемотку» не считаем
        self.slow_blocks = 0
        self.phrase_q = queue.Queue()
        self.speak_q = queue.Queue()
        self.hist = []
        self.items = []
        self.pending = 0
        self.plock = threading.Lock()
        self.loud_prep = 0
        self.stats = {"heard": 0, "recognised": 0, "translated": 0, "spoken": 0, "errors": 0}
        self.last_loud = 0.0
        self.listening = False
        self.guard_until = 0.0             # до этого момента свои команды плееру не считаем действиями пользователя
        self.spoken = set()
        self.silent_prep = False
        self.raw_on = False                # копим исходный стереозвук отрезка (для отделения голоса)
        self.raw = []
        self.raw_total = 0
        self.raw_sr = 48000
        self.bgp = None
        self.own_pause = False             # видео на паузе по команде самой программы (ждём распознавание) — это НЕ пауза пользователя
        self.hold = threading.Event()      # видео поставил на паузу пользователь: перевод ждёт
        self.halt = AnyEvent(self.stop_evt, self.hold)
        self.autoplay = True               # при включении перевода видео запускается само (один раз)

    def start(self):
        for fn in (self.capture, self.worker, self.speaker, self.controller, self.pause_watch):
            threading.Thread(target=fn, daemon=True).start()

    def stop(self):
        self.stop_evt.set()

    def wait(self, sec):
        t0 = time.time()
        while time.time() - t0 < sec and not self.halt.is_set():
            time.sleep(0.05)

    # --- пауза пользователя: перевод останавливается и ждёт, пока видео не включат снова
    def clear_queues(self):
        for q in (self.phrase_q, self.speak_q):
            try:
                while True:
                    q.get_nowait()
            except queue.Empty:
                pass

    def pause_watch(self):
        com_init()
        media = self.app.media
        was, off_since = None, None
        while not self.stop_evt.is_set():
            st = media.info()
            if st is not None:
                if st.get("ad"):                                       # реклама сама «заканчивается» — это не пауза пользователя
                    self.ad_until = time.time() + 2.5
                    was, off_since = None, None
                    time.sleep(0.12)
                    continue
                playing = st["playing"]
                if playing or self.own_pause or time.time() < self.guard_until or time.time() < self.ad_until:
                    off_since = None
                elif off_since is None:
                    off_since = time.time()
                paused_long = off_since is not None and time.time() - off_since >= 0.7          # короткие провалы не в счёт
                if was is True and not playing and not paused_long:
                    time.sleep(0.12)
                    continue
                if was is True and not playing and time.time() >= self.guard_until and not self.hold.is_set():
                    self.hold.set()                                   # пользователь поставил видео на паузу
                    self.clear_queues()
                    self.app.muter.restore()
                    self.app.master.set(False)
                    self.app.ui(self.app.subs.hide)
                    self.app.ui(self.app.banner.status, "Видео на паузе — перевод ждёт. Включите воспроизведение, и перевод продолжится.")
                    log("пользователь поставил видео на паузу — перевод ждёт")
                elif was is False and playing and self.hold.is_set():
                    self.hold.clear()                                 # пользователь продолжил просмотр
                    self.app.ui(self.app.banner.status, None)
                    log("видео снова идёт — перевод продолжается")
                was = playing
            time.sleep(0.12)

    # --- слушаем звук компьютера (WASAPI loopback) и режем на фразы
    def capture(self):
        p = None
        stream = None
        media = self.app.media
        try:
            import pyaudiowpatch as pa
            p = pa.PyAudio()
            wasapi = p.get_host_api_info_by_type(pa.paWASAPI)
            spk = p.get_device_info_by_index(wasapi["defaultOutputDevice"])
            if not spk.get("isLoopbackDevice"):
                for lb in p.get_loopback_device_info_generator():
                    if spk["name"] in lb["name"]:
                        spk = lb
                        break
                else:
                    raise RuntimeError("не найдено устройство захвата звука (loopback)")
            ch = int(spk["maxInputChannels"])
            sr = int(spk["defaultSampleRate"])
            self.raw_sr = sr
            raw_q = queue.Queue()

            def cb(in_data, frame_count, time_info, status):
                raw_q.put(in_data)
                return (None, pa.paContinue)

            stream = p.open(format=pa.paInt16, channels=ch, rate=sr, frames_per_buffer=int(sr * 0.1), input=True,
                            input_device_index=spk["index"], stream_callback=cb)
            stream.start_stream()
            self.listening = True
            log("слушаю: %s (%d Гц, %d кан.)" % (spk["name"], sr, ch))
            buf, n_samples, silent, start_pos = [], 0, 0, None
            while not self.stop_evt.is_set():
                try:
                    data = raw_q.get(timeout=0.15)
                except queue.Empty:
                    data = None                                   # тишина: Windows не присылает пакеты
                if data is None:
                    m = np.zeros(1600, dtype=np.float32)
                    if self.raw_on:                                   # тишина: пакетов нет, но время идёт
                        z = np.zeros((int(sr * 0.15), 2), np.float32)
                        self.raw.append(z)
                        self.raw_total += len(z)
                else:
                    a = np.frombuffer(data, dtype=np.int16)
                    a = a[: len(a) // ch * ch].reshape(-1, ch).astype(np.float32) / 32768.0
                    if self.raw_on:
                        st2 = a[:, :2] if ch >= 2 else np.repeat(a[:, :1], 2, axis=1)
                        self.raw.append(st2.copy())
                        self.raw_total += len(st2)
                    m = to16k(a.mean(axis=1), sr)
                if self.gate or self.hold.is_set() or BRIDGE.ad_active():      # свой голос, пауза или реклама
                    buf, n_samples, silent = [], 0, 0
                    continue
                loud = len(m) > 0 and float(np.abs(m).mean()) > 0.010
                if loud:
                    self.last_loud = time.time()
                    if self.phase == 1:
                        self.loud_prep += 1
                if loud and not buf:
                    pos = None if CFG["mode"] == "live" else media.position_ms()
                    start_pos = None if pos is None else max(0, pos - 150)
                silent = 0 if loud else silent + 1
                if loud or buf:
                    buf.append(m)
                    n_samples += len(m)
                if not buf:
                    continue
                prep = self.phase == 1
                max_sec = max(int(CFG["phrase_sec"]), 12) if (prep or CFG["mode"] == "interrupted") else int(CFG["phrase_sec"])
                pause_frames = max(1, int(CFG["pause_ms"] // 100))
                if silent < pause_frames and n_samples <= max_sec * 16000:
                    continue
                if prep and CFG["mode"] != "live" and (n_samples - silent * 1600) < 2.5 * 16000 and silent < pause_frames * 3 and n_samples <= max_sec * 16000:
                    continue                                          # не дробим речь на обрывки по 1–2 слова: каждый обрывок стоит целого прохода модели
                audio = np.concatenate(buf)
                trail = silent * 100
                buf, n_samples, silent = [], 0, 0
                if len(audio) < 6400:
                    continue
                end_pos = None
                if CFG["mode"] != "live":
                    pos = media.position_ms()
                    if pos is not None:
                        end_pos = max(pos - trail + 200, (start_pos or 0) + 500)
                self.stats["heard"] += 1
                if prep:
                    with self.plock:
                        self.pending += 1
                self.phrase_q.put(Phrase(audio, time.time(), prep, start_pos, end_pos))
                if CFG["mode"] == "live" and self.phase == 0:
                    while self.phrase_q.qsize() > 2:              # медленный ПК: держим только свежие фразы
                        try:
                            self.phrase_q.get_nowait()
                        except queue.Empty:
                            break
        except Exception as e:
            self.app.fail("захват звука", e)
        finally:
            try:
                if stream is not None:
                    stream.stop_stream(); stream.close()
                if p is not None:
                    p.terminate()
            except Exception:
                pass

    # --- общие шаги: понять фразу и перевести
    def understand(self, audio):
        secs = len(audio) / 16000.0
        target = CFG["target"]
        forced = None if CFG["source"] == "auto" else CFG["source"]
        if forced is None and secs < 4 and self.hist:                # короткие фразы: держимся языка предыдущих
            maj = max(set(self.hist), key=self.hist.count)
            if self.hist.count(maj) >= 2:
                forced = maj
        text, det = HUB.transcribe(audio, forced)
        frm = forced or det
        if forced is None:
            self.hist = (self.hist + [det])[-5:]
        if not text:
            return None
        text = collapse_repeats(text)                                # слабые модели зацикливаются: «gracias gracias gracias…»
        low, now = text.lower().strip(" .,!?¡¿"), time.time()
        last = getattr(self, "last_said", ("", 0.0))
        if low and low == last[0] and now - last[1] < 8:             # та же фраза подряд — второй раз не переводим
            log("[%s] «%s» — повтор, пропущено" % (frm, text[:50]))
            return None
        self.last_said = (low, now)
        if frm == target:
            log("[%s] %s — язык уже целевой" % (frm, text[:60]))
            return None
        if len(text) > secs * 25 + 40 or frm not in LANGS:
            log("[%s] «%s» — отброшено (мусор или язык не поддерживается)" % (frm, text[:60]))
            return None
        self.stats["recognised"] += 1
        return text, frm

    def make_sub(self, text, frm):
        target = CFG["target"]
        tr, pairs = HUB.translate_aligned(text, frm, target)
        speak = clean_text(tr)[:500]
        if not any(c.isalpha() for c in speak):
            return None
        self.stats["translated"] += 1
        log("[%s→%s] %s → %s" % (frm, target, text[:60], speak[:60]))
        return {"orig": text, "tr": tr, "pairs": pairs, "frm": frm, "to": target}, speak

    # --- распознавание и перевод в потоке
    def worker(self):
        com_init()
        tts = Tts()
        try:
            self.app.ui(self.app.subs.show, "Video Translation: загрузка моделей…")
            self.app.ui(self.app.banner.status, "⏳ Подождите: загружаю модели распознавания и перевода в память (первый раз — до минуты). Скоро начнётся перевод")
            HUB.load(CFG["whisper"], int(CFG["threads"]))
            self.app.ui(self.app.subs.hide)
            self.app.ui(self.app.banner.status, "✅ Модели загружены — сейчас начнётся подгрузка видео")
        except Exception as e:
            self.app.fail("загрузка моделей", e)
            return
        notified = False
        while not self.stop_evt.is_set():
            try:
                ph = self.phrase_q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                if self.hold.is_set():
                    pass
                elif ph.prep:
                    self.prepare(ph, tts)
                elif time.time() - ph.t > 25:
                    pass
                else:
                    mode = CFG["mode"]
                    if mode == "interrupted":
                        if self.app.media.available():
                            self.process_interrupted(ph, tts)
                        else:
                            if not notified:
                                notified = True
                                self.app.ui(self.app.subs.flash, "Прерывистый режим: плеер с управлением не найден, фразы озвучиваются по ходу без пауз видео", 5000)
                            self.process_live(ph)
                    elif mode == "live":
                        self.process_live(ph)
            except Exception as e:
                self.stats["errors"] += 1
                log("ошибка фразы: %s" % e)
                log(traceback.format_exc())
                self.app.ui(self.app.subs.flash, "⚠ " + str(e)[:80], 3500)
            finally:
                if ph.prep:
                    with self.plock:
                        self.pending -= 1
        tts.stop_now()

    # --- обычный режим: говорим, пока следующая фраза уже распознаётся
    def process_live(self, ph):
        res = self.understand(ph.audio)
        if not res:
            return
        made = self.make_sub(*res)
        if made:
            self.speak_q.put((made[0], made[1], time.time()))

    def speaker(self):
        com_init()
        tts = Tts()
        while not self.stop_evt.is_set():
            try:
                sub, text, t = self.speak_q.get(timeout=0.2)
            except queue.Empty:
                continue
            if time.time() - t > 20 or self.hold.is_set():
                continue
            try:
                self.gate = True
                if CFG["mute_original"]:
                    self.app.muter.mute()
                self.app.ui(self.app.subs.show_sub, sub, "tr")
                tts.speak(text, CFG["target"], self.halt)
                self.stats["spoken"] += 1
            except Exception as e:
                self.stats["errors"] += 1
                log("ошибка озвучки: %s" % e)
                self.app.ui(self.app.subs.flash, "⚠ озвучка: " + str(e)[:70], 3500)
            finally:
                if self.speak_q.empty():
                    self.app.muter.restore()
                    self.app.ui(self.app.subs.hide)
                    time.sleep(0.4)
                    if self.speak_q.empty() and self.phase == 0:
                        self.gate = False
        self.app.muter.restore()
        self.gate = False
        self.app.ui(self.app.subs.hide)
        tts.stop_now()

    # --- прерывистый режим: оригинал, потом тот же отрывок с переводом (повторы и паузы настраиваются)
    def notice(self, text, sec=9):
        self.app.ui(self.app.banner.status, text)
        t = threading.Timer(sec, lambda: self.app.ui(self.app.banner.status, None))
        t.daemon = True
        t.start()

    def seek_to(self, ms, tol=None):
        """Перемотка с проверкой: возвращает False, если плеер остался на прежнем месте."""
        media = self.app.media
        self.guard(3.0)
        media.seek(ms)
        ok = media.wait_near(ms, 3.0, tol)
        self.guard(1.5)
        if not ok:
            media.seek_broken = True
            log("перемотка не сработала (источник: %s)" % media.src)
            self.notice("Перемотка видео не сработала. Установите расширение Video Translation в браузер или откройте видео в проигрывателе Video Translation.")
        return ok

    def fragment(self, start, end, say, tts, mute_others):
        media = self.app.media
        if not self.seek_to(start, max(500, min(2500, int((end - start) * 0.45)))):
            return False
        if mute_others and CFG["mute_original"]:
            self.app.muter.mute()
        if say:
            try:
                tts.say_now(say[0], CFG["target"], int(CFG["speed"]), say[1])
            except Exception as e:
                log("озвучка отрывка: %s" % e)
        self.guard(1.5)
        media.play()
        t0 = time.time()
        limit = (end - start) / 1000.0 + 4
        while not self.halt.is_set() and time.time() - t0 < limit:
            pos = media.position_ms()
            if pos is not None and pos >= end:
                break
            time.sleep(0.03)
        self.guard(2.0)
        media.pause()
        if say:
            tts.wait_done(self.halt, 40)
        if mute_others:
            self.app.muter.restore()
        return True

    def fragment_full(self, start, end, say, tts, mute_others):
        """Отрывок с переводом; если пользователь поставил паузу — ждём «Пуск» и проходим отрывок заново целиком."""
        while True:
            ok = self.fragment(start, end, say, tts, mute_others)
            if not self.hold.is_set():
                return ok
            tts.stop_now()
            self.notice("Пауза. После «Пуск» отрывок с переводом прозвучит заново, целиком.", 30)
            while self.hold.is_set() and not self.stop_evt.is_set():
                time.sleep(0.1)
            if self.stop_evt.is_set():
                return False

    def process_interrupted(self, ph, tts):
        media = self.app.media
        target = CFG["target"]
        self.gate = True
        mp3 = None
        try:
            self.guard(3.0)
            media.pause()
            res = self.understand(ph.audio)
            if not res:
                return
            text0, frm0 = res
            carry = getattr(self, "carry", None)
            if carry and time.time() - carry["t"] > 8:
                carry = None
            full = (carry["text"] + " " + text0) if carry else text0
            if not SENT_END_RE.search(full.strip()) and len(full) < 220:   # предложение не закончено: ждём продолжение
                self.carry = {"text": full, "start": carry["start"] if carry else ph.start, "t": time.time()}
                return
            if carry:
                ph.start = carry["start"]                                    # отрывок для повтора — с начала предложения
            self.carry = None
            made = self.make_sub(full, frm0)
            if not made:
                return
            sub, speak = made
            n = max(1, int(CFG["repeats"]))
            gap = float(CFG["pause_s"])
            seek_ok = (media.can_seek() and not media.seek_broken and ph.start is not None and ph.end is not None
                       and ph.end > ph.start)
            if not seek_ok:
                self.notice("Нельзя перемотать видео назад (плеер: %s). Перевод звучит на паузе. Установите расширение Video Translation "
                            "в браузер или откройте файл в проигрывателе Video Translation." % ("расширение" if media.src == "ext" else "Windows"))
            mp3 = tts.prefile(speak, target, int(CFG["speed"]))
            for i in range(n):
                if self.halt.is_set():
                    break
                if seek_ok and i > 0:                            # оригинал ещё раз
                    self.app.ui(self.app.subs.show_sub, sub, "orig")
                    if not self.fragment_full(ph.start, ph.end, None, tts, False):
                        seek_ok = False
                self.wait(gap)                                   # пауза между фразой и переводом
                self.app.ui(self.app.subs.show_sub, sub, "tr")
                spoke = False
                if seek_ok:                                      # тот же отрывок, но с голосом перевода
                    spoke = self.fragment_full(ph.start, ph.end, (speak, mp3), tts, True)
                    if not spoke:
                        seek_ok = False
                if not spoke:                                    # перематывать нельзя: говорим на паузе
                    if CFG["mute_original"]:
                        self.app.muter.mute()
                    tts.speak(speak, target, self.halt)
                    self.app.muter.restore()
                self.stats["spoken"] += 1
                self.wait(gap)
            self.app.ui(self.app.subs.hide)
            if seek_ok and not self.hold.is_set():
                self.seek_to(ph.end, 1500)
        finally:
            self.app.muter.restore()
            if not self.hold.is_set():                           # на паузе пользователя видео не трогаем
                self.guard(2.0)
                media.play()
            if mp3:
                try:
                    os.remove(mp3)
                except Exception:
                    pass
            time.sleep(0.4)
            self.gate = False

    # --- непрерывный режим: отрезок подгружается вперёд, потом видео идёт только с переводом
    def prepare(self, ph, tts):
        res = self.understand(ph.audio)
        if not res or ph.start is None or ph.end is None:
            return
        made = self.make_sub(*res)
        if not made:
            return
        sub, speak = made
        win = max(1.0, (ph.end - ph.start) / 1000.0)
        pct = int(min(220, max(int(CFG["speed"]), len(speak) / (13.0 * win) * 100)))   # успеть за окном фразы
        mp3 = tts.prefile(speak, CFG["target"], pct)
        self.items.append(Item(ph.start, ph.end, sub, speak, mp3, pct))
        if self.phase == 1 and self.silent_prep:                        # беззвучная подгрузка: перевод хотя бы в субтитрах
            self.app.ui(self.app.subs.show_sub, sub, "tr")

    def controller(self):
        com_init()
        tts = Tts()
        while not self.stop_evt.is_set():
            if CFG["mode"] == "continuous":
                try:
                    self.continuous(tts)
                except Exception as e:
                    log("непрерывный режим: %s" % e)
                    log(traceback.format_exc())
                    CFG["mode_fallback_from"] = CFG.get("mode_fallback_from") or CFG["mode"]     # выбранный режим сохраняется
                    CFG["mode"] = "interrupted"
                    self.app.ui(self.app.sync_ui)
                    self.app.ui(self.app.subs.flash, "Непрерывный режим остановлен: %s" % str(e)[:80], 5000)
            else:
                time.sleep(0.3)
        tts.stop_now()

    def guard(self, sec=2.0):
        self.guard_until = time.time() + sec

    def make_watch(self):
        """Замечает, что видео обновили, запустили заново или перемотали (не считая наших собственных команд)."""
        media = self.app.media
        w = {"playing": None, "pos": None, "t": None, "lost": None}

        def watch():
            if self.hold.is_set():
                return "пауза"
            st = media.info()
            now = time.time()
            if st is None:
                if w["lost"] is None:
                    w["lost"] = now
                return None
            if w["lost"] is not None:
                gone = now - w["lost"]
                w["lost"] = None
                w["t"] = None
                if gone > 0.7:
                    return "страница или видео обновлены"
            pos = media.position_ms()
            if st.get("ad"):
                self.ad_until = now + 2.5
            if now < self.guard_until or now < self.ad_until:
                w.update(playing=st["playing"], pos=pos, t=None)
                return None
            reason = None
            if w["t"] is not None:
                if st["playing"] and not w["playing"]:
                    reason = "видео запущено"
                elif w["playing"] and pos is not None and w["pos"] is not None:
                    expected = w["pos"] + (now - w["t"]) * 1000 * st["rate"]
                    if abs(pos - expected) > 2500:
                        reason = "видео перемотано"
            w.update(playing=st["playing"], pos=pos, t=now)
            return reason
        return watch

    def _stop_bg(self):
        self.raw_on = False
        self.raw = []
        b, self.bgp = self.bgp, None
        if b is not None:
            b.stop()

    def continuous(self, tts):
        app = self.app
        media = app.media
        st = media.info()
        if st is None or not st["seek"]:
            app.ui(app.subs.flash, "Непрерывный режим: нужен плеер с перемоткой. Установите расширение Video Translation в Chrome или Edge "
                                   "(YouTube и другие сайты) либо откройте файл в проигрывателе Video Translation. Включён прерывистый режим.", 8000)
            CFG["mode_fallback_from"] = CFG.get("mode_fallback_from") or CFG["mode"]         # выбранный режим сохраняется
            CFG["mode"] = "interrupted"
            app.ui(app.sync_ui)
            return

        def alive():
            return not self.stop_evt.is_set() and CFG["mode"] == "continuous"
        first, next_start = True, None
        try:
            while alive():
                watch = self.make_watch()
                try:
                    next_start = self.cycle(tts, first, next_start, watch, alive)
                    first = False                                  # дальше отрезки идут подряд: оригинал больше не слышен
                except Restart as r:
                    log("непрерывный режим: %s — подгрузка начинается заново" % r)
                    self.own_pause = False
                    self._stop_bg()
                    first, next_start = True, None
                    tts.stop_now()
                    app.muter.restore()
                    app.master.set(False)
                    self.gate = False
                    self.phase = 0
                    app.ui(app.subs.hide)
                    if str(r) == "пауза":                            # ждём, пока пользователь сам включит видео
                        while not self.stop_evt.is_set() and CFG["mode"] == "continuous" and self.hold.is_set():
                            time.sleep(0.15)
                        self.wait(0.3)
                    else:
                        app.ui(app.banner.status, "🔄 %s — подгрузка начинается заново, подождите" % str(r).capitalize())
                        self.wait(0.3)
        finally:
            self.own_pause = False
            self._stop_bg()
            SEP.release()
            app.master.set(False)
            app.muter.restore()
            tts.stop_now()
            self.phase = 0
            self.gate = False
            self.silent_prep = False
            app.ui(app.banner_idle)
            for it in self.items:
                if it.mp3:
                    try:
                        os.remove(it.mp3)
                    except Exception:
                        pass

    def cycle(self, tts, first, start_at, watch, alive):
        """Один отрезок: подгрузка -> возврат на начало -> показ с переводом. Возвращает, откуда начнётся следующий."""
        app = self.app
        media = app.media
        target = CFG["target"]
        block = max(1, int(CFG["block_sec"])) * 1000
        if first:
            block = min(block, 20000)                              # первый отрезок короткий: перевод начинается примерно через 20 с, а не через минуту
        # --- 1. подгрузка. Первый отрезок идёт со слышимым оригиналом, следующие — без звука
        if start_at is not None:
            cur = media.position_ms()
            if cur is not None and abs(cur - start_at) > 800:
                if not self.seek_to(start_at, 1500):
                    raise RuntimeError("перемотка видео не сработала")
            p0 = start_at
        else:
            p0 = media.position_ms() or 0
        self.items = []
        self.spoken = set()
        self.loud_prep = 0
        self.gate = False
        self.silent_prep = not first
        self.phase = 1
        t_cycle0 = time.time()                                     # с этого момента идёт распознавание отрезка: по нему считается его скорость
        muted = False if first else app.master.set(True)
        if first and self.autoplay:
            self.autoplay = False
            self.guard(2.0)
            media.play()                                           # при включении перевода видео запускается само
        t_play, last, unmuted = 0.0, time.time(), False
        sep_on = bool(CFG.get("separate", False))
        if sep_on and not sep_ready():
            sep_on = False
            app.ui(app.subs.flash, "Отделение голоса выключено: модель ещё не скачана (она скачивается — следите за полосой загрузки).", 6000)
            app.ui(app.ensure_sep_model_async)
        marks = []
        if sep_on:
            self.raw, self.raw_total = [], 0
            self.raw_on = True
        while alive():
            now = time.time()
            st = media.info()
            if st and st["playing"]:
                t_play += now - last
            last = now
            r = watch()
            if r:
                raise Restart(r)
            pos = media.position_ms() or p0
            if sep_on and st and st["playing"] and abs(float(st.get("rate") or 1.0) - 1.0) < 0.02:
                marks.append((self.raw_total, pos))
            if pos >= p0 + block or t_play > block / 1000.0 * 2 + 30:
                break
            pct = max(0, min(100, int((pos - p0) * 100 / block)))
            left_s = max(0, int((p0 + block - pos) / 1000))
            app.ui(app.banner.status, "⏳ Подождите, скоро начнётся перевод · подгрузка %d %% · осталось ≈ %d с · %s" % (
                pct, left_s, "оригинал слышно один раз" if first else "видео идёт без звука"))
            if muted and not unmuted and pos - p0 > 6000 and self.loud_prep == 0:
                app.master.set(False)                              # без звука запись ничего не слышит — включаем
                unmuted = True
            time.sleep(0.15)
        self.raw_on = False
        if not alive():
            return None
        # --- отделение голоса от музыки и шума: считается в фоне, пока переводятся фразы
        sep_res = None
        if sep_on and len(marks) >= 10 and self.raw:
            raw = np.concatenate(self.raw)
            self.raw = []
            sr_ = self.raw_sr
            mp = np.array([m[1] for m in marks], dtype=np.float64)
            mi = np.array([m[0] for m in marks], dtype=np.float64)
            sep_res = {"done": False, "pct": 0.0, "bg": None, "a": float(np.median(mi - mp * sr_ / 1000.0))}

            def sep_job(res=sep_res, raw=raw, sr_=sr_):
                try:
                    SEP.load(int(CFG["threads"]))
                    t0s = time.time()
                    voc = SEP.vocals(raw, sr_, lambda f: res.__setitem__("pct", f), self.stop_evt)
                    res["bg"] = np.clip(raw - voc, -1.0, 1.0).astype(np.float32)
                    log("отделение голоса: отрезок %.0f с обработан за %.0f с" % (len(raw) / float(sr_), time.time() - t0s))
                except Exception as e:
                    log("отделение голоса не удалось: %s" % e)
                finally:
                    res["done"] = True
            threading.Thread(target=sep_job, daemon=True).start()
        else:
            self.raw = []
        # --- 2. ждём, пока ВЕСЬ отрезок будет распознан, переведён и озвучен заранее — иначе фразы пропадают. Видео на паузе
        t0 = time.time()
        limit = 1800.0                                             # без короткого лимита: модель любая, просто дольше
        held_wait = False
        hinted = False
        peak = 0
        while alive() and time.time() - t0 < limit:
            with self.plock:
                left = self.pending
            sep_busy = bool(sep_res) and not sep_res["done"]
            if left <= 0 and not sep_busy:
                break
            if CFG.get("early_start", True) and not sep_busy:      # распознавание медленнее речи: начинаем озвучку, не дожидаясь конца отрезка
                f_s = max(0.0, max([it.end for it in list(self.items)] + [p0]) - p0) / 1000.0        # сколько секунд отрезка уже готово
                r_ = min(1.0, f_s / max(1.0, time.time() - t_cycle0))                              # скорость распознавания (секунд речи за секунду)
                if r_ >= 0.25 and f_s >= 6.0 and f_s >= (block / 1000.0) * (1.0 - r_) + 3.0:
                    log("озвучка начинается раньше: готово %.0f из %.0f с отрезка, распознавание идёт со скоростью ×%.2f — остальное доделывается по ходу" % (f_s, block / 1000.0, r_))
                    break
            if not held_wait:
                held_wait = True
                self.guard(3.0)
                self.own_pause = True
                media.pause()
            r = watch()
            if r:
                raise Restart(r)
            peak = max(peak, left)
            done_pct = int((peak - left) * 100 / peak) if peak else 0
            extra = (" · отделяю голос от фона: %d %%" % int(sep_res["pct"] * 100)) if sep_busy else ""
            app.ui(app.banner.status, "⏸ Видео на паузе — так надо: перевожу отрезок · готово %d %% · осталось фраз: %d%s · подождите" % (done_pct, left, extra))
            if not hinted and time.time() - t0 > 20:               # распознавание медленнее речи: предлагаем другую модель (сами не меняем)
                hinted = True
                app.ui(app.show_model_help, True)
            time.sleep(0.2)
        app.master.set(False)
        self.phase = 2
        if app.master.info().find("ВЫКЛЮЧЕН") >= 0:                   # колонки остались выключенными (например, после сбоя) — озвучки не слышно, возвращаем звук
            try:
                app.master._endpoint().SetMute(0, None)
                log("общий звук был выключен — включил, чтобы было слышно озвучку")
            except Exception as e:
                log("не удалось включить общий звук: %s" % e)
        log("перед озвучкой отрезка: %s; голос: %s, громкость озвучки %s %%, скорость %s %%" % (app.master.info(), CFG.get("engine"), CFG.get("volume"), CFG.get("speed")))
        self.gate = True
        app.muter.mute()                                           # оригинал выключен, остаётся только голос перевода
        app.ui(app.subs.hide)
        if not self.seek_to(p0, 1500):
            raise RuntimeError("перемотка видео не сработала: вернуться к началу отрезка не удалось")
        if held_wait:
            self.guard(3.0)
            self.own_pause = False
            media.play()
        app.ui(app.banner.status, "▶ Подгрузка завершена — возвращаюсь к началу отрезка, сейчас пойдёт перевод")
        # --- 3. показ с переводом; фразы, которые ещё доделываются, берутся по мере готовности
        bgp, bg_a = None, 0.0
        if sep_res and sep_res.get("bg") is not None:
            try:
                bg_a = sep_res["a"]
                bgp = BgPlayer(sep_res["bg"], self.raw_sr)
                bgp.start(bg_a + p0 * self.raw_sr / 1000.0)
                self.bgp = bgp
                log("звук без голоса включён (фон отрезка)")
            except Exception as e:
                log("фон без голоса не включился (%s) — оставляю звуки видео между фразами" % e)
                bgp = None
        t_play, last, shown = 0.0, time.time(), None
        line, held, held_t = SpeechLine(app, tts), False, 0.0
        whold = False                                              # видео стоит, потому что следующие фразы ещё распознаются
        app.ui(app.banner.status, "▶ Идёт перевод (голос и субтитры)")
        atmo = bool(CFG.get("atmosphere", True)) and bgp is None   # звуки видео (музыка, шум) звучат, пока никто не говорит
        orig_off, toggled = True, 0.0                              # оригинал сейчас выключен (muter.mute() выше)
        while alive():
            now = time.time()
            st = media.info()
            if st and st["playing"]:
                t_play += now - last
            last = now
            r = watch()
            if r:
                raise Restart(r)
            pos = media.position_ms()
            if pos is None or pos >= p0 + block or t_play > block / 1000.0 * 2 + 30:
                break
            if bgp is not None:
                go = bool(st and st["playing"]) and not held
                bgp.playing = go
                if go:
                    bgp.sync(int(bg_a + pos * self.raw_sr / 1000.0))
            if atmo and now - toggled > 0.4:
                talking = line.busy() or any(it.start - 250 <= pos <= it.end + 250 for it in list(self.items))
                if talking and not orig_off:
                    app.muter.mute()                              # говорит человек в видео или голос перевода — оригинал выключен
                    orig_off, toggled = True, now
                    log("звуки видео: выключены (речь)")
                elif not talking and orig_off:
                    app.muter.restore()                           # пауза в речи — слышна атмосфера видео
                    orig_off, toggled = False, now
                    log("звуки видео: включены (пауза в речи)")
            for it in sorted(list(self.items), key=lambda x: x.start):
                if id(it) in self.spoken or pos < it.start - 250:
                    continue
                self.spoken.add(id(it))
                if pos <= it.end + 6000:                           # не слишком опоздавшие фразы (раньше 1,5 с — речь терялась молча)
                    line.add(it)
                else:
                    log("озвучка: фраза опоздала на %d с и пропущена (перевод готовился слишком долго)" % ((pos - it.end) // 1000))
            line.pump(pos)
            if CFG.get("early_start", True):                       # дошли до места, которое ещё не распознано: видео ждёт, ничего не пропускается
                with self.plock:
                    pend = self.pending
                fr_ = max([it.end for it in list(self.items)] + [p0])
                wait_ = pend > 0 and pos >= fr_ - 500 and pos < p0 + block - 500
                if wait_ and not whold:
                    whold = True
                    self.guard(2.0)
                    self.own_pause = True
                    media.pause()
                    app.ui(app.banner.status, "⏸ Видео ждёт распознавания следующих фраз — так ничего не пропустится")
                elif whold and not wait_:
                    whold = False
                    if not held:
                        self.guard(3.0)
                        self.own_pause = False
                        media.play()
                    app.ui(app.banner.status, "▶ Идёт перевод (голос и субтитры)")
            over = line.busy() and (bool(line.q) or (line.current is not None and pos > line.current.end + 200))
            if over and CFG.get("pause_speech"):                   # приостанавливаем видео, пока фраза не договорит
                if not held:
                    held, held_t = True, now
                    self.guard(2.0)
                    self.own_pause = True
                    media.pause()
                    app.ui(app.banner.status, "⏸ Короткая пауза: жду, пока договорит фразу перевода")
                elif now - held_t > 40:
                    tts.stop_now()
                    line.q.clear()
            elif held and not over:
                held = False
                if not whold:
                    self.guard(3.0)
                    self.own_pause = False
                    media.play()
                app.ui(app.banner.status, "▶ Идёт перевод (голос и субтитры)")
            if line.current is not None and not tts.busy() and not line.q and pos > line.current.end + 300:
                app.ui(app.subs.hide)
                line.current = None
            time.sleep(0.03)
        self.stats["spoken"] += len(self.spoken)
        if held or whold:
            self.guard(3.0)
            self.own_pause = False
            media.play()
        app.ui(app.banner.status, "✔ Отрезок переведён — договариваю, затем подгружаю следующий")
        if bgp is not None:
            self.bgp = None
            bgp.stop()
        if atmo and not orig_off:
            app.muter.mute()                                       # договаривающий голос перевода — без оригинала
        line.drain(self.halt, 25)                                  # договорить всё, что накопилось, пока видео идёт дальше
        app.ui(app.subs.hide)
        app.muter.restore()
        for it in self.items:
            if it.mp3:
                try:
                    os.remove(it.mp3)
                except Exception:
                    pass
        return p0 + block

# ---------------------------------------------------------------- окна
import tkinter.font as tkfont

BG = "#1c1c20"
TEXT_SRC = [("auto", "Авто: субтитры видео, а если их нет — распознавание звука"),
            ("captions", "Только субтитры видео (нужно расширение в браузере)"), ("sound", "Только распознавание звука")]
BR_MODES = [("full", "Полный браузер: вкладки, адресная строка, закладки, загрузки (как Chrome)"),
            ("app", "Компактное окно: только страница")]
BR_WHICH = [("auto", "Авто: любой найденный (Chrome, Edge, Brave, Opera, Vivaldi, Яндекс)"), ("chrome", "Google Chrome"), ("edge", "Microsoft Edge"),
            ("brave", "Brave"), ("opera", "Opera / Opera GX"), ("vivaldi", "Vivaldi"), ("yandex", "Яндекс.Браузер"), ("chromium", "Chromium")]
MODES = [("continuous", "Непрерывный: сначала подгрузка, потом только перевод"),
         ("interrupted", "Прерывистый: оригинал, потом тот же отрывок с переводом")]
SUBS = [("off", "Не показывать субтитры"), ("translated", "Переведённые субтитры"),
        ("original", "Субтитры на языке оригинала"), ("both", "Перевод и оригинал вместе")]

def label_of(pairs, key):
    return next((t for k, t in pairs if k == key), pairs[0][1])

def key_of(pairs, text):
    return next((k for k, t in pairs if t == text), pairs[0][0])

def make_scroll(parent, bg=None):
    """Прокручиваемая область: всё содержимое доступно колёсиком мыши, даже на маленьком экране."""
    kw = {"bg": bg} if bg else {}
    outer = tk.Frame(parent, **kw)
    canvas = tk.Canvas(outer, highlightthickness=0, **kw)
    sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
    inner = tk.Frame(canvas, **kw)
    win = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.configure(yscrollcommand=sb.set)
    inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>", lambda e: canvas.itemconfig(win, width=e.width))

    def wheel(e):
        canvas.yview_scroll(int(-e.delta / 120), "units")
    canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", wheel))
    canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
    sb.pack(side="right", fill="y")
    canvas.pack(side="left", fill="both", expand=True)
    return outer, inner, canvas

def add_slider(parent, dark, title, lo, hi, key):
    kw = dict(bg=BG, fg="white") if dark else {}
    lbl = tk.Label(parent, text="", anchor="w", justify="left", **kw)
    lbl.pack(fill="x", padx=12, pady=(6, 0))

    def upd(v):
        CFG[key] = int(float(v))
        lbl.config(text="%s: %d" % (title, CFG[key]))
    skw = dict(bg=BG, fg="white", troughcolor="#444", highlightthickness=0) if dark else {}
    sc = tk.Scale(parent, from_=lo, to=hi, orient="horizontal", showvalue=False, command=upd, sliderlength=18,
                  width=12, **skw)
    sc.set(int(CFG[key]))
    sc.bind("<ButtonRelease-1>", lambda e: save_settings())
    sc.pack(fill="x", padx=12)
    upd(CFG[key])
    return lambda: sc.set(int(CFG[key]))

def add_controls(parent, dark, app, basic=True, sliders=True):
    """Общий набор настроек для короткого и для главного меню. Возвращает функцию «обновить из настроек»."""
    kw = dict(bg=BG, fg="white") if dark else {}
    refresh = []

    def lab(text):
        tk.Label(parent, text=text, anchor="w", justify="left", **kw).pack(fill="x", padx=12, pady=(8, 0))

    if basic:
        lab("Режим перевода")
        cm = ttk.Combobox(parent, state="readonly", values=[t for _, t in MODES])
        cm.pack(fill="x", padx=12)

        def pick_mode(_=None):
            CFG["mode"] = key_of(MODES, cm.get())
            CFG.pop("mode_fallback_from", None)
            save_settings()
            app.on_mode_changed()
        cm.bind("<<ComboboxSelected>>", pick_mode)
        refresh.append(lambda: cm.set(label_of(MODES, CFG["mode"])))

        lab("Откуда брать текст для перевода")
        ct = ttk.Combobox(parent, state="readonly", values=[t for _, t in TEXT_SRC])
        ct.pack(fill="x", padx=12)

        def pick_text(_=None):
            CFG["text_src"] = key_of(TEXT_SRC, ct.get())
            save_settings()
        ct.bind("<<ComboboxSelected>>", pick_text)
        refresh.append(lambda: ct.set(label_of(TEXT_SRC, CFG["text_src"])))

        var = tk.BooleanVar()
        ckw = dict(selectcolor="#333", activebackground=BG, activeforeground="white", **kw) if dark else {}

        def chg():
            CFG["mute_original"] = bool(var.get())
            save_settings()
        tk.Checkbutton(parent, text="Заглушать оригинал на время перевода", variable=var, command=chg, anchor="w",
                       **ckw).pack(fill="x", padx=8, pady=(8, 0))
        refresh.append(lambda: var.set(bool(CFG["mute_original"])))

        lab("Субтитры")
        cs = ttk.Combobox(parent, state="readonly", values=[t for _, t in SUBS])
        cs.pack(fill="x", padx=12)

        def pick_subs(_=None):
            CFG["subs"] = key_of(SUBS, cs.get())
            save_settings()
        cs.bind("<<ComboboxSelected>>", pick_subs)
        refresh.append(lambda: cs.set(label_of(SUBS, CFG["subs"])))

    if sliders:
        refresh.append(add_slider(parent, dark, "Прерывистый: пауза между фразой и переводом, с", 0, 10, "pause_s"))
        refresh.append(add_slider(parent, dark, "Прерывистый: сколько раз повторить (оригинал и перевод)", 1, 10, "repeats"))
        refresh.append(add_slider(parent, dark, "Непрерывный: длина отрезка подгрузки вперёд, с (1–180)", 1, 180, "block_sec"))
        refresh.append(add_slider(parent, dark, "Слушать фразу не дольше, с", 2, 15, "phrase_sec"))
        refresh.append(add_slider(parent, dark, "Пауза конца фразы, мс", 200, 1000, "pause_ms"))
        refresh.append(add_slider(parent, dark, "Скорость озвучки, %", 70, 150, "speed"))
        refresh.append(add_slider(parent, dark, "Размер шрифта субтитров программы", 12, 60, "sub_size"))
        refresh.append(add_slider(parent, dark, "Громкость перевода, %", 10, 100, "volume"))
    for r in refresh:
        r()
    return lambda: [r() for r in refresh]

def exstyle(win, clickthrough):
    """Окно без фокуса; clickthrough=True — мышь проходит сквозь него."""
    try:
        u = ctypes.windll.user32
        hwnd = u.GetParent(win.winfo_id()) or win.winfo_id()
        style = u.GetWindowLongW(hwnd, -20) | 0x80 | 0x08000000
        style = (style | 0x20) if clickthrough else (style & ~0x20)
        u.SetWindowLongW(hwnd, -20, style)
    except Exception:
        pass

HINT = "Перевод включён · F10 — показать/убрать окно · Esc — выключить · дважды F10 — перезапуск программы"

class Banner:
    """Подсказка самого вверху экрана (всё время, пока идёт перевод) и под ней строка состояния."""
    def __init__(self, root):
        self.root = root
        self.win = None
        self.hint = None
        self.stat = None
        self.active = False
        self.stat_text = None
        self.mwin = None
        self.mbtn = None
        self.on_mode = None                                   # вызывается по нажатию кнопки режима (её ставит программа)
        self.cwin = None                                      # окошко с кнопками «Начать перевод» и «Стоп»
        self.on_start = None
        self.on_stop = None

    def _ensure_mode(self):
        """Кнопка «Режим перевода» теперь в общем окошке кнопок (см. _ensure_ctl)."""
        self._ensure_ctl()

    def _ensure_ctl(self):
        """Окошко кнопок: сверху «Начать перевод», «Стоп», ✕; под ними «Режим перевода». Таскается мышью, место запоминается."""
        if self.cwin is not None:
            return
        c = tk.Toplevel(self.root)
        c.overrideredirect(True)
        c.attributes("-topmost", True)
        c.configure(bg="black")
        f = ("Segoe UI", 12, "bold")
        row1 = tk.Frame(c, bg="black")
        row1.pack(fill="x")
        row2 = tk.Frame(c, bg="black")
        row2.pack(fill="x")
        drag = {"x": 0, "y": 0, "wx": 0, "wy": 0, "moved": False}

        def press(e):
            drag.update(x=e.x_root, y=e.y_root, wx=c.winfo_x(), wy=c.winfo_y(), moved=False)

        def motion(e):
            dx, dy = e.x_root - drag["x"], e.y_root - drag["y"]
            if not drag["moved"] and abs(dx) + abs(dy) < 5:
                return
            drag["moved"] = True
            sw, sh = c.winfo_screenwidth(), c.winfo_screenheight()
            nx = min(max(0, drag["wx"] + dx), max(0, sw - c.winfo_width()))
            ny = min(max(0, drag["wy"] + dy), max(0, sh - c.winfo_height()))
            c.geometry("+%d+%d" % (nx, ny))
            self.ctl_moved()

        def release(e):
            if drag["moved"]:
                try:
                    CFG["ctl_pos"] = [c.winfo_x(), c.winfo_y()]            # запоминаем место для следующего раза
                    save_settings()
                except Exception:
                    pass

        def mk(parent, text, kind, fn, minw=60):
            """Закруглённая глянцевая кнопка — как в меню Video Translation. Клик — действие, движение мышью — перенос окна."""
            def act():
                if not drag["moved"] and fn:
                    fn()
            try:
                from sv.launcher import PillBtn
                b = PillBtn(parent, text, act, kind, bg="black", h=38, minw=minw)
            except Exception:
                colors = {"green": "#1f6b3a", "red": "#a32020", "blue": "#34495e", "navy": "#555555", "gold": "#8a6d00"}
                b = tk.Label(parent, text=text, fg="white", bg=colors.get(kind, "#555555"), font=("Segoe UI", 11, "bold"), padx=12, pady=5, bd=2, relief="raised")
                b.bind("<ButtonRelease-1>", lambda e: act(), add="+")
                b.set_text = lambda t, _b=b: _b.config(text=t)
            b.bind("<ButtonPress-1>", press, add="+")
            b.bind("<B1-Motion>", motion, add="+")
            b.bind("<ButtonRelease-1>", release, add="+")
            return b

        grip = mk(row1, "⠿", "gold", None, minw=40)                      # ручка: за неё и за любую кнопку (с движением) окно переносится
        grip.config(cursor="fleur")
        grip.pack(side="left", padx=2, pady=2)
        mk(row1, "▶ Начать перевод", "green", lambda: self.on_start and self.on_start(), minw=170).pack(side="left", padx=2, pady=2)
        mk(row1, "■ Стоп", "red", lambda: self.on_stop and self.on_stop(), minw=90).pack(side="left", padx=2, pady=2)
        mk(row1, "✕", "navy", self.dismiss_ctl, minw=44).pack(side="left", padx=2, pady=2)
        self.mbtn = mk(row2, "Режим перевода: Непрерывный  ⇄", "blue", lambda: self.on_mode() if self.on_mode else None, minw=200)
        self.mbtn.pack(fill="x", padx=2, pady=2)
        c.withdraw()
        c.update_idletasks()
        exstyle(c, False)
        self.cwin = c
        self.mwin = c

    def dismiss_ctl(self):
        """Общий крестик: прячет все кнопки до следующего включения перевода."""
        self.ctl_dismissed = True
        self.hide_ctl()

    def show_ctl(self):
        if getattr(self, "ctl_dismissed", False):
            return
        try:
            self._ensure_ctl()
            self.refresh_mode()
            self.cwin.update_idletasks()
            cw, ch = self.cwin.winfo_reqwidth(), self.cwin.winfo_reqheight()
            if self.cwin.winfo_viewable():                                    # уже на экране: не двигаем (пользователь мог перетащить)
                self.cwin.lift()
                return
            sw, sh = self.cwin.winfo_screenwidth(), self.cwin.winfo_screenheight()
            pos = CFG.get("ctl_pos")
            if isinstance(pos, (list, tuple)) and len(pos) == 2:
                x = min(max(0, int(pos[0])), max(0, sw - cw))
                y = min(max(0, int(pos[1])), max(0, sh - ch))
            else:
                x, y = 8, 4                                                   # левый верхний угол, где кнопки и были
            self.cwin.geometry("+%d+%d" % (x, y))
            self.cwin.deiconify()
            self.cwin.lift()
            self.cwin.update_idletasks()
            if self.active and self.win is not None:
                self._place(ctl=False)                                        # подсказка подстраивается под панель
        except Exception:
            pass

    def hide_ctl(self):
        if self.cwin is not None:
            self.cwin.withdraw()

    def refresh_mode(self):
        if self.mbtn is not None:
            name = {"continuous": "Непрерывный", "interrupted": "Прерывистый", "live": "Живой"}.get(CFG.get("mode"), str(CFG.get("mode")))
            t = "Режим перевода: %s  ⇄" % name
            try:
                self.mbtn.set_text(t)
            except Exception:
                self.mbtn.config(text=t)

    def _ensure(self):
        if self.win is not None:
            return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 0.97)
        w.configure(bg="black")
        self.hint = tk.Label(w, text="", fg="white", bg="black", font=("Segoe UI", 14, "bold"), padx=18, pady=6)
        self.hint.pack()
        self.stat = tk.Label(w, text="", fg="#ffd400", bg="black", font=("Segoe UI", 12, "bold"), padx=18, pady=2,
                            wraplength=max(500, w.winfo_screenwidth() - 160), justify="center")
        w.withdraw()
        w.update_idletasks()
        exstyle(w, True)
        self.win = w

    def ctl_moved(self):
        """Панель кнопок перетащили: чёрная подсказка отодвигается/уменьшается, чтобы не прятаться под ней."""
        if self.active and self.win is not None:
            try:
                self._place(ctl=False)
            except Exception:
                pass

    def _place(self, ctl=True):
        w0 = self.win
        sw = w0.winfo_screenwidth()
        # прямоугольник панели кнопок (если она сейчас на экране): подсказка не должна лежать под ней
        pr = None
        try:
            if self.cwin is not None and self.cwin.winfo_viewable():
                pr = (self.cwin.winfo_x(), self.cwin.winfo_y(), self.cwin.winfo_x() + self.cwin.winfo_width() + 8,
                      self.cwin.winfo_y() + self.cwin.winfo_height() + 4)
        except Exception:
            pr = None
        x = y = 0
        for size in (14, 13, 12, 11, 10, 9, 8):                # уменьшаем шрифт, пока подсказка не перестанет заходить под панель
            self.hint.config(font=("Segoe UI", size, "bold"), padx=max(6, size + 2))
            self.stat.config(font=("Segoe UI", max(8, size - 2), "bold"),
                             wraplength=max(300, sw - 2 * ((pr[2] if pr else 0) + 8) - 40))
            w0.update_idletasks()
            w, h = w0.winfo_reqwidth(), w0.winfo_reqheight()
            x, y = max(0, (sw - w) // 2), 4
            if pr is None or x >= pr[2] or y >= pr[3] or x + w <= pr[0] or y + h <= pr[1]:
                break
        if pr is not None and x < pr[2] and 4 < pr[3] and x + w > pr[0] and 4 + h > pr[1]:
            x = min(pr[2], max(0, sw - w))                      # даже мелкий шрифт не помещается по центру — сдвигаем вправо от панели
        w0.geometry("%dx%d+%d+%d" % (w, h, x, y))
        w0.deiconify()
        w0.lift()
        if ctl:
            self.show_ctl()

    def on(self, text):
        """Включить подсказку: она видна, пока идёт перевод."""
        self._ensure()
        self.active = True
        self.ctl_dismissed = False
        self.hint.config(text=text)
        self.status(self.stat_text)

    WAIT_MARKS = ("⏳", "🔄", "Ищу", "Запускаю", "Загружаю", "Подготовка")

    def status(self, text):
        self.stat_text = text
        self.stat_t0 = time.time()
        if not self.active or self.win is None:
            return
        if text:
            self.stat.config(text=text)
            self.stat.pack()
        else:
            self.stat.pack_forget()
        self._place()
        if not getattr(self, "_tick_on", False):
            self._tick_on = True
            self.win.after(1000, self._tick)

    def _tick(self):
        """Пока идёт долгий этап (модели, подгрузка, поиск), к строке состояния добавляется секундомер — чтобы было видно: программа работает, ждите."""
        try:
            if not self.active or self.win is None or not self.win.winfo_exists():
                self._tick_on = False
                return
            t = self.stat_text
            if t and t.startswith(self.WAIT_MARKS):
                el = int(time.time() - getattr(self, "stat_t0", time.time()))
                if el >= 3:
                    self.stat.config(text="%s  ·  идёт %d с — программа работает, ничего не нажимайте" % (t, el))
            self.win.after(1000, self._tick)
        except Exception:
            self._tick_on = False

    def hide(self):
        self.active = False
        self.stat_text = None
        if self.win is not None:
            self.stat.pack_forget()
            self.win.withdraw()
        if self.mwin is not None:
            self.mwin.withdraw()
        self.hide_ctl()

class Subtitles:
    """Субтитры внизу экрана: белое на чёрном. Наведите мышь на слово перевода — сверху появится слово оригинала жёлтым."""
    def __init__(self, root):
        self.root = root
        self.win = None
        self.holder = None
        self.tip = None
        self.tip_lbl = None
        self.cur = None
        self.job = None
        self.wl = []                       # слова озвучиваемой строки: (метка, вес) — для подсветки читаемого слова
        self.kjob = None
        self.k_t0 = 0.0
        self.k_dur = 1.0
        self.k_cur = None

    def _size(self, delta=0):
        try:
            return max(10, int(CFG.get("sub_size", 22)) + delta)
        except Exception:
            return 22

    def _ensure(self):
        if self.win is not None:
            return
        w = tk.Toplevel(self.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.attributes("-alpha", 1.0)                                  # фон сплошной чёрный, не просвечивает
        w.configure(bg="black")
        self.holder = tk.Frame(w, bg="black")
        self.holder.pack(padx=28, pady=12)
        w.withdraw()
        w.update_idletasks()
        self.win = w

    def _begin(self):
        self._ensure()
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        self._hide_tip()
        self._kar_stop()
        self.wl = []
        self.k_cur = None
        for c in self.holder.winfo_children():
            c.destroy()

    def _kar_stop(self):
        if self.kjob:
            try:
                self.root.after_cancel(self.kjob)
            except Exception:
                pass
            self.kjob = None

    def _kar_start(self, text):
        """Подсветка слова, которое сейчас озвучивается: по времени, по длине слов и скорости озвучки."""
        if not self.wl:
            return
        cps = max(5.0, 14.0 * int(CFG.get("speed", 100)) / 100.0)          # знаков в секунду
        self.k_dur = max(0.8, len(text) / cps)
        self.k_t0 = time.time()
        self._kar_stop()
        self._kar_tick()

    def _kar_tick(self):
        self.kjob = None
        if not self.wl or self.win is None:
            return
        total = float(sum(w for _, w in self.wl)) or 1.0
        target = min(1.0, (time.time() - self.k_t0) / self.k_dur) * total
        acc, idx = 0.0, len(self.wl) - 1
        for i, (_, w) in enumerate(self.wl):
            acc += w
            if acc >= target:
                idx = i
                break
        lbl = self.wl[idx][0]
        if lbl is not self.k_cur:
            try:
                if self.k_cur is not None:
                    self.k_cur.config(bg="black", fg="white")
                lbl.config(bg="#ffd400", fg="black")
            except tk.TclError:
                return
            self.k_cur = lbl
        self.kjob = self.root.after(60, self._kar_tick)

    def _place(self, hover):
        exstyle(self.win, not hover)
        self.win.update_idletasks()
        w, h = self.win.winfo_reqwidth(), self.win.winfo_reqheight()
        sw, sh = self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        self.win.geometry("%dx%d+%d+%d" % (w, h, max(0, (sw - w) // 2), max(0, sh - h - 90)))
        self.win.deiconify()
        self.win.lift()

    def show(self, text):
        self._begin()
        sw = self.win.winfo_screenwidth()
        tk.Label(self.holder, text=text, fg="white", bg="black", font=("Segoe UI", self._size(), "bold"),
                 wraplength=int(sw * 0.8), justify="center").pack()
        self._place(False)

    def show_sub(self, sub, kind="tr"):
        mode = CFG.get("subs", "translated")
        if kind == "orig":
            lines = ["orig"] if mode in ("original", "both") else []
        else:
            lines = {"translated": ["tr"], "original": ["orig"], "both": ["orig", "tr"]}.get(mode, [])
        if not lines:
            self.hide()
            return
        self._begin()
        maxw = int(self.win.winfo_screenwidth() * 0.8)
        hover = False
        for ln in lines:
            if ln == "orig":
                two = len(lines) > 1
                tk.Label(self.holder, text=sub["orig"], fg="#dddddd" if two else "white", bg="black",
                         font=("Segoe UI", self._size(-4 if two else 0), "bold"), wraplength=maxw, justify="center").pack()
            elif sub.get("pairs"):
                self._flow(sub, maxw)
                hover = True
            else:
                self._flow({"pairs": [(w, "") for w in str(sub["tr"]).split()], "tr": sub["tr"]}, maxw, hover=False)
        self._place(hover)
        if kind != "orig" and self.wl:
            self._kar_start(" ".join(w for w, _ in (sub.get("pairs") or [(x, "") for x in str(sub["tr"]).split()])))

    def _flow(self, sub, maxw, hover=True):
        font = ("Segoe UI", self._size(), "bold")
        f = tkfont.Font(font=font)
        line, used = None, 0
        for tw, ow in sub["pairs"]:
            w = f.measure(tw + " ")
            if line is None or used + w > maxw:
                line = tk.Frame(self.holder, bg="black")
                line.pack(anchor="center")
                used = 0
            lbl = tk.Label(line, text=tw + " ", font=font, fg="white", bg="black", padx=0, pady=2)
            lbl.pack(side="left")
            self.wl.append((lbl, len(tw) + 2))
            if hover:
                lbl.bind("<Enter>", lambda e, l=lbl, o=ow, t=tw: self._enter(l, o, t, sub))
                lbl.bind("<Leave>", lambda e, l=lbl: self._leave(l))
            used += w

    def _enter(self, lbl, ow, tw, sub):
        try:
            lbl.config(bg="#333333")
        except tk.TclError:
            return
        self.cur = lbl
        if ow:
            self._tip(lbl, ow)
            return

