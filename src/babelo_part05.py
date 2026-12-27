
def icon_image(size=64):
    """Значок Video Translation (картинка зашита в программу: трей, окно, ярлыки). Запасной вариант — нарисованный значок."""
    from PIL import Image
    try:
        import io, base64
        im = Image.open(io.BytesIO(base64.b64decode("".join(ICON_PNG_B64)))).convert("RGBA")
        return im.resize((size, size), Image.LANCZOS)
    except Exception as e:
        log("значок из картинки: %s" % e)
        return icon_image_drawn(size)

def icon_image_drawn(size=64):
    """Запасной значок: синий скруглённый квадрат с буквой B."""

    from PIL import Image, ImageDraw, ImageFont
    S = size * 4
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([S * 0.04, S * 0.04, S * 0.96, S * 0.96], radius=S * 0.22, fill=(28, 112, 240, 255))
    d.ellipse([S * 0.58, S * 0.10, S * 0.92, S * 0.44], fill=(255, 196, 40, 255))
    font = None
    for name in ("arialbd.ttf", "segoeuib.ttf", "DejaVuSans-Bold.ttf"):
        try:
            font = ImageFont.truetype(name, int(S * 0.62))
            break
        except Exception:
            pass
    if font is None:
        font = ImageFont.load_default()
    box = d.textbbox((0, 0), "B", font=font)
    d.text(((S - (box[2] - box[0])) / 2 - box[0] - S * 0.04, (S - (box[3] - box[1])) / 2 - box[1] + S * 0.04), "B", font=font,
           fill=(255, 255, 255, 255))
    return im.resize((size, size), Image.LANCZOS)

def autostart_command():
    if getattr(sys, "frozen", False):
        return '"%s" --autostart' % sys.executable
    return '"%s" "%s" --autostart' % (sys.executable.replace("python.exe", "pythonw.exe"), os.path.abspath(__file__))

def set_autostart(on):
    """Запуск вместе с Windows (раздел «Автозагрузка» текущего пользователя, права администратора не нужны)."""
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, "SuperTranslationPanacea", 0, winreg.REG_SZ, autostart_command())
        for old in (("Babelo",) if on else ("Babelo", "SuperTranslationPanacea")):
            try:
                winreg.DeleteValue(k, old)
            except FileNotFoundError:
                pass

def create_shortcuts():
    """Ярлыки Super Translation Panacea: рабочий стол, меню «Пуск» и (если есть) папка «Быстрый запуск»."""
    if getattr(sys, "frozen", False):
        exe, wd = sys.executable, os.path.dirname(sys.executable)
    else:
        return False
    q = lambda x: x.replace("'", "''")
    ps = ("$sh = New-Object -ComObject WScript.Shell; $exe = '%s'; $wd = '%s'; "
          "$dirs = @([Environment]::GetFolderPath('Desktop'), (Join-Path $env:APPDATA 'Microsoft\\Windows\\Start Menu\\Programs'), "
          "(Join-Path $env:APPDATA 'Microsoft\\Internet Explorer\\Quick Launch')); "
          "foreach ($d in $dirs) { if (Test-Path $d) { foreach ($o in 'Babelo.lnk','Video Translation.lnk') { Remove-Item -LiteralPath (Join-Path $d $o) -ErrorAction SilentlyContinue }; $l = $sh.CreateShortcut((Join-Path $d 'Super Translation Panacea.lnk')); $l.TargetPath = $exe; "
          "$l.WorkingDirectory = $wd; $l.IconLocation = $exe + ',0'; $l.Description = 'Super Translation Panacea'; $l.Save() } }" % (q(exe), q(wd)))
    subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps], creationflags=0x08000000, timeout=40)
    return True

def start_tray(app):
    """Значок у часов (область уведомлений): левая кнопка — окно, правая — меню."""
    try:
        import pystray
        menu = pystray.Menu(
            pystray.MenuItem("Открыть Super Translation Panacea", lambda: app.ui(app.show_launcher_front), default=True),
            pystray.MenuItem("Главное окно Video Translation", lambda: app.ui(app.show_main)),
            pystray.MenuItem("Меню Super Translation", lambda: app.ui(app.show_launcher)),
            pystray.MenuItem("Subtitle Voice — перевод субтитров", lambda: app.ui(app.open_subtitle_voice)),
            pystray.MenuItem("ScreenTranslator — перевод экрана (F8 / F9)", lambda: app.ui(app.open_screen)),
            pystray.MenuItem("Окно настроек (F10)", lambda: app.ui(app.menu.show)),
            pystray.MenuItem("Включить / выключить перевод", lambda: app.ui(app.toggle_translation)),
            pystray.MenuItem("Открыть встроенный браузер", lambda: app.ui(app.browser_open, "")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Запускать вместе с Windows", lambda: app.ui(app.toggle_autostart),
                             checked=lambda item: bool(CFG.get("autostart"))),
            pystray.MenuItem("Создать ярлыки (рабочий стол, «Пуск»)", lambda: app.ui(app.make_shortcuts)),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Перезапустить программу", lambda: app.ui(app.restart_program)),
            pystray.MenuItem("Закрыть программу", lambda: app.ui(app.full_close)))
        icon = pystray.Icon("Babelo", icon_image(64), "Super Translation Panacea — перевод видео, субтитров, речи и экрана", menu)
        icon.run_detached()
        return icon
    except Exception as e:
        log("значок в трее недоступен: %s" % e)
        return None

# ---------------------------------------------------------------- закладки и панель встроенного браузера
class Bookmarks:
    """Закладки встроенного браузера Video Translation (файл bookmarks.json рядом с настройками)."""
    def __init__(self):
        self.path = os.path.join(DATA, "bookmarks.json")
        self.items = []
        try:
            with open(self.path, encoding="utf-8") as f:
                self.items = [x for x in json.load(f) if isinstance(x, dict) and x.get("url")]
        except Exception:
            pass

    def save(self):
        try:
            os.makedirs(DATA, exist_ok=True)
            with open(self.path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(self.items, f, ensure_ascii=False, indent=1)
            os.replace(self.path + ".tmp", self.path)
        except Exception as e:
            log("закладки не сохранены: %s" % e)

    def has(self, url):
        return any(x["url"] == url for x in self.items)

    def toggle(self, url, title):
        if self.has(url):
            self.items = [x for x in self.items if x["url"] != url]
        else:
            self.items.append({"title": (title or url)[:80], "url": url})
        self.save()
        return self.has(url)

BOOKMARKS = Bookmarks()

class BrowserBar:
    """Панель Video Translation над окном браузера: назад, вперёд, обновить, домой, адресная строка, закладки, новая вкладка."""
    def __init__(self, app):
        self.app = app
        self.win = None
        self.dismissed = False
        self.url = ""
        self.stop_evt = threading.Event()

    def show(self):
        if self.win is not None:
            if self.win.state() == "withdrawn" and not self.dismissed:
                self.win.deiconify()
            return
        root, br = self.app.root, self.app.browser
        w = tk.Toplevel(root)
        self.win = w
        w.title("Video Translation — браузер")
        w.attributes("-topmost", True)
        restore_geom("bar", w, "%dx44+0+0" % min(1700, root.winfo_screenwidth()))
        track_geom("bar", w)
        f = ttk.Frame(w)
        f.pack(fill="both", expand=True, padx=6, pady=5)

        def btn(text, cmd, width=3):
            b = ttk.Button(f, text=text, width=width, command=cmd)
            b.pack(side="left", padx=1)
            return b
        guard = lambda fn: (lambda: self._safe(fn))
        btn("◀", guard(lambda: br.js("history.back()")))
        btn("▶", guard(lambda: br.js("history.forward()")))
        btn("⟳", guard(lambda: br.js("location.reload()")))
        btn("⌂", guard(lambda: br.go(normalize_url(CFG.get("br_home", "https://www.google.com")))))
