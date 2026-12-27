# -*- coding: utf-8 -*-
"""Значки активных программ возле часов: пока Video Translation, Talking Translator, Subtitle Voice или ScreenTranslator работают,
у каждой есть свой значок в области уведомлений — щелчок открывает меню именно этой программы. Закрылась программа — значок исчезает."""
import threading

PROGS = [
    ("video", "tray_vt.png", "Video Translation"),
    ("talk", "tray_tt.png", "Talking Translator"),
    ("subs", "tray_sv.png", "Subtitle Voice"),
    ("screen", "tray_st.png", "ScreenTranslator"),
]


class ProgTray:
    def __init__(self, app, alive, opener, log=print):
        self.app, self.alive, self.opener, self.log = app, alive, opener, log
        self.icons = {}
        self.lock = threading.Lock()
        self.stopped = False

    def _image(self, fname):
        from PIL import Image
        from sv.launcher import _asset
        p = _asset(fname)
        im = Image.open(p).convert("RGBA")
        return im.resize((64, 64), Image.LANCZOS)

    def _add(self, key, fname, title):
        import pystray
        menu = pystray.Menu(pystray.MenuItem("Открыть " + title, lambda: self.opener(key), default=True),
                            pystray.MenuItem("Меню 4 программ", lambda: self.opener("launcher")))
        ic = pystray.Icon("STP_" + key, self._image(fname), title + " — открыть меню", menu)
        ic.run_detached()
        self.icons[key] = ic

    def _remove(self, key):
        ic = self.icons.pop(key, None)
        if ic is not None:
            try:
                ic.stop()
            except Exception:
                pass

    def tick(self):
        """Вызывается из главного потока каждые 2 секунды: добавляет значки работающих программ и убирает значки закрытых."""
        if self.stopped:
            return
        with self.lock:
            for key, fname, title in PROGS:
                try:
                    on = bool(self.alive(key))
                except Exception:
                    on = False
                if on and key not in self.icons:
                    try:
                        self._add(key, fname, title)
                    except Exception as e:
                        self.log("значок %s у часов: %s" % (title, e))
                        self.icons[key] = None if False else self.icons.get(key)
                elif not on and key in self.icons:
                    self._remove(key)

    def stop(self):
        self.stopped = True
        with self.lock:
            for key in list(self.icons):
                self._remove(key)
