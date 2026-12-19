"""Значок программы в области уведомлений (возле часов): окно прячется туда, программа всегда готова к F11."""
import sys
import threading
from pathlib import Path

from sv.config import APP_TITLE, log


def _icon_path():
    for base in (Path(getattr(sys, "_MEIPASS", "")) if getattr(sys, "_MEIPASS", None) else None,
                 Path(sys.executable).parent, Path(__file__).resolve().parent):
        if base is not None and (base / "icon.ico").exists():
            return base / "icon.ico"
    return None


class Tray:
    def __init__(self, on_show, on_toggle, on_quit, is_reading, hotkey_name):
        self.on_show, self.on_toggle, self.on_quit = on_show, on_toggle, on_quit
        self.is_reading, self.hotkey_name = is_reading, hotkey_name
        self.icon = None
        self.notified = False

    def start(self):
        try:
            import pystray
            from PIL import Image
            p = _icon_path()
            img = Image.open(p) if p else Image.new("RGBA", (64, 64), (200, 30, 40, 255))
            menu = pystray.Menu(
                pystray.MenuItem("Открыть окно", lambda i, it: self.on_show(), default=True),
                pystray.MenuItem(lambda it: ("Остановить озвучку" if self.is_reading() else "Начать озвучку") +
                                 f" ({self.hotkey_name()})", lambda i, it: self.on_toggle()),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem("Выход", lambda i, it: self.on_quit()))
            self.icon = pystray.Icon("SubtitleVoice", img, f"{APP_TITLE} — {self.hotkey_name()}", menu)
            self.icon.run_detached()
            return True
        except Exception as e:
            log(f"Значок в области уведомлений недоступен: {e}")
            self.icon = None
            return False

    def refresh(self):
        if self.icon is not None:
            try:
                self.icon.title = f"{APP_TITLE} — " + ("озвучка включена" if self.is_reading() else "готова") + f" ({self.hotkey_name()})"
                self.icon.update_menu()
            except Exception:
                pass

    def hint_once(self):
        if self.icon is not None and not self.notified:
            self.notified = True
            try:
                self.icon.notify(f"Программа работает в фоне. {self.hotkey_name()} — включить/выключить озвучку. "
                                 "Правый щелчок по значку — меню и выход.", APP_TITLE)
            except Exception:
                pass

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
