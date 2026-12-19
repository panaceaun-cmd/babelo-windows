"""
Голосовые движки и очередь озвучки.
  piper - офлайн нейроголоса Piper (Денис, Руслан, Дмитрий, Ирина), без интернета и почти без задержек
  edge  - онлайн нейроголоса Microsoft Edge (нужен интернет)
  sapi  - системные голоса Windows (офлайн)
Все строки встают в очередь и звучат по порядку, без обрывов.
"""
import asyncio
import os
import queue
import shutil
import tempfile
import threading
import time
import urllib.request
import wave

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame  # noqa: E402

from sv.config import log  # noqa: E402
from sv.translate import LANGS  # noqa: E402
from sv import host  # noqa: E402
from sv.voices import (  # noqa: E402,F401
    download_piper_voice,
    get_voice,
    list_sapi_voices,
    piper_available,
)

# ---------- движки ----------
class PiperEngine:
    """Нейроголоса Piper через общий движок Super Translation (sherpa-onnx): те же файлы голосов, что в Video Translation."""
    def __init__(self):
        self.lock = threading.Lock()

    def synth(self, text, key, speed_percent, out_wav):
        with self.lock:
            host.neural_synth(key, text, speed_percent, out_wav)


class EdgeEngine:
    def synth(self, text, voice, speed_percent, out_mp3):
        import edge_tts
        rate = f"{int(speed_percent):+d}%"
        asyncio.run(edge_tts.Communicate(text, voice, rate=rate).save(out_mp3))


class SapiEngine:
    def synth(self, text, voice_name, speed_percent, out_wav, lang="ru"):
        import win32com.client
        sp = win32com.client.Dispatch("SAPI.SpVoice")
        voices = sp.GetVoices()
        chosen = None
        want = (voice_name or "").lower()
        for i in range(voices.Count):
            low = voices.Item(i).GetDescription().lower()
            if want and want in low:
                chosen = i
                break
        if chosen is None:
            en = LANGS[lang]["name_en"].lower()
            loc = LANGS[lang]["edge"].split("-")[0].lower() + "-"
            for i in range(voices.Count):
                low = voices.Item(i).GetDescription().lower()
                if en in low or loc in low:
                    chosen = i
                    break
        if chosen is not None:
            sp.Voice = voices.Item(chosen)
        sp.Rate = max(-10, min(10, round(float(speed_percent) / 10)))
        stream = win32com.client.Dispatch("SAPI.SpFileStream")
        stream.Open(out_wav, 3, False)  # 3 = создать файл для записи
        sp.AudioOutputStream = stream
        sp.Speak(text, 0)
        stream.Close()


def _drain(q):
    try:
        while True:
            q.get_nowait()
    except queue.Empty:
        pass


class Speaker:
    """
    Очередь озвучки. Два потока:
      генератор - заранее превращает текст в аудиофайл, пока играет предыдущая фраза;
      проигрыватель - играет фразы строго по порядку.
    """

    def __init__(self, cfg):
        self.cfg = cfg
        self.epoch = 0
        self.counter = 0
        self.text_q = queue.Queue()
        self.audio_q = queue.Queue()
        self.tmpdir = tempfile.mkdtemp(prefix="subvoice_")
        self.piper = PiperEngine()
        self.edge = EdgeEngine()
        self.sapi = SapiEngine()
        self.edge_block_until = 0.0
        self.paused = False
        self.on_unit = None
        self.on_start = None          # on_start(tag) / on_end(tag): вызываются из потока воспроизведения (чтение документов)
        self.on_end = None
        self.on_play = None           # on_play(секунды) - началась озвучка обычной фразы (для подсветки слов)
        self.last_err = ""
        self.audio_ok = True
        try:
            pygame.mixer.init()
        except Exception as e:
            self.audio_ok = False
            log(f"Не удалось включить звук: {e}")
        threading.Thread(target=self._generator, daemon=True).start()
        threading.Thread(target=self._player, daemon=True).start()

    # --- управление ---
    def say(self, text, lang=None, tag=None, translate=None):
        """Добавить текст в конец очереди озвучки.
        lang - язык голоса (по умолчанию язык озвучки из настроек); tag - метка для on_start/on_end;
        translate - (язык_из, язык_в): перевести текст перед озвучкой."""
        mq = int(self.cfg["max_queue"])
        if mq > 0 and tag is None:
            while self.text_q.qsize() + self.audio_q.qsize() >= mq:
                try:
                    self.text_q.get_nowait()
                except queue.Empty:
                    try:
                        item = self.audio_q.get_nowait()
                        self._remove(item[1])
                    except queue.Empty:
                        break
        self.text_q.put((self.epoch, text, lang, tag, translate))

    def backlog(self):
        """Сколько фраз ждёт озвучки (очередь + играющая сейчас)."""
        try:
            playing = 1 if pygame.mixer.music.get_busy() else 0
        except Exception:
            playing = 0
        return self.text_q.qsize() + self.audio_q.qsize() + playing

    def pause(self):
        self.paused = True
        try:
            pygame.mixer.music.pause()
        except Exception:
            pass

    def resume(self):
        self.paused = False
        try:
            pygame.mixer.music.unpause()
        except Exception:
            pass

    def stop(self):
        self.paused = False
        self.epoch += 1
        _drain(self.text_q)
        _drain(self.audio_q)
        try:
            pygame.mixer.music.stop()
        except Exception:
            pass

    def apply_volume(self):
        try:
            pygame.mixer.music.set_volume(max(0.0, min(1.0, self.cfg["volume_percent"] / 100.0)))
        except Exception:
            pass

    def warmup(self):
        """Заранее загрузить выбранный голос Piper (чтобы первая фраза не тормозила)."""
        def work():
            try:
                key = get_voice(self.cfg, "piper")
                if self.cfg["engine"] == "piper" and key and piper_available(key):
                    self.piper.load(key)
                    log("Голос Piper загружен, готов к работе без интернета.")
            except Exception as e:
                log(f"Не удалось загрузить голос Piper: {e}")
        threading.Thread(target=work, daemon=True).start()

    def close(self):
        self.stop()
        try:
            pygame.mixer.quit()
        except Exception:
            pass
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    # --- внутреннее ---
    def _synthesize(self, text, voice_lang=None):
        cfg = self.cfg
        order = {
            "piper": ["piper", "edge", "sapi"],
            "edge": ["edge", "piper", "sapi"],
            "sapi": ["sapi", "piper", "edge"],
        }.get(cfg["engine"], ["piper", "edge", "sapi"])
        lang = voice_lang or cfg["target_lang"]
        lang = lang if lang in LANGS else "ru"
        self.counter += 1
        base = os.path.join(self.tmpdir, str(self.counter))
        for name in order:
            try:
                if name == "piper":
                    key = get_voice(cfg, "piper", lang)
                    if not key or not piper_available(key):
                        raise RuntimeError("голос Piper для этого языка не скачан")
                    path = base + ".wav"
                    self.piper.synth(text, key, cfg["speed_percent"], path)
                elif name == "edge":
                    if time.time() < self.edge_block_until:
                        raise RuntimeError("нет интернета")
                    path = base + ".mp3"
                    self.edge.synth(text, get_voice(cfg, "edge", lang), cfg["speed_percent"], path)
                else:
                    path = base + ".wav"
                    self.sapi.synth(text, get_voice(cfg, "sapi", lang), cfg["speed_percent"], path, lang)
                if os.path.exists(path) and os.path.getsize(path) > 100:
                    return path
                raise RuntimeError("пустой результат")
            except Exception as e:
                if name == "edge":
                    self.edge_block_until = time.time() + 30
                msg = f"Голос «{name}» не сработал: {e}"
                if msg != self.last_err:
                    log(msg)
                    self.last_err = msg
        return None

    def _generator(self):
        try:
            import pythoncom
            pythoncom.CoInitialize()
        except Exception:
            pass
        while True:
            epoch, text, vlang, tag, trans = self.text_q.get()
            if epoch != self.epoch:
                continue
            path = None
            try:
                if trans:
                    from sv.translate import translate as _tr
                    text = _tr(text, trans[0], trans[1]) or text
                path = self._synthesize(text, vlang)
            except Exception as e:
                log(f"Ошибка озвучки: {e}")
                path = None
            if path or tag is not None:        # для документа метку передаём и при неудаче, чтобы чтение не застряло
                self.audio_q.put((epoch, path, tag))

    def _fire_unit(self, kind, tag):
        """Метки ("sv", ...) от режимов «оригинал, затем перевод» на экране: сообщаем читателю, какой кусок звучит."""
        if self.on_unit is not None and isinstance(tag, tuple) and tag and tag[0] == "sv":
            try:
                self.on_unit(kind, tag)
            except Exception:
                pass

    def _fire(self, cb, tag):
        if cb is not None and tag is not None:
            try:
                cb(tag)
            except Exception:
                pass

    def _player(self):
        while True:
            epoch, path, tag = self.audio_q.get()
            if epoch != self.epoch:
                self._remove(path)
                continue
            if not path or not self.audio_ok:
                self._remove(path)
                self._fire(self.on_start, tag)
                self._fire(self.on_end, tag)
                self._fire_unit("end", tag)
                continue
            try:
                pygame.mixer.music.load(path)
                self.apply_volume()
                pygame.mixer.music.play()
            except Exception as e:
                log(f"Ошибка воспроизведения: {e}")
                self._remove(path)
                self._fire(self.on_start, tag)
                self._fire(self.on_end, tag)
                self._fire_unit("end", tag)
                continue
            self._fire(self.on_start, tag)
            self._fire_unit("start", tag)
            if (tag is None or (isinstance(tag, tuple) and tag and tag[0] == "sv")) and self.on_play is not None:
                try:
                    dur = pygame.mixer.Sound(path).get_length()
                except Exception:
                    dur = 0.0
                try:
                    self.on_play(dur)
                except Exception:
                    pass
            while (pygame.mixer.music.get_busy() or self.paused) and epoch == self.epoch:
                time.sleep(0.03)
            try:
                pygame.mixer.music.stop()
                pygame.mixer.music.unload()
            except Exception:
                pass
            self._remove(path)
            if epoch == self.epoch:
                self._fire(self.on_end, tag)
                self._fire_unit("end", tag)

    @staticmethod
    def _remove(path):
        if path:
            try:
                os.remove(path)
            except Exception:
                pass
