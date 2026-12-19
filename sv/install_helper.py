"""Вспомогательные действия установщика: ярлыки, значок, автозапуск."""
import os
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent
APP_PY = APP_DIR / "app.py"
ICON = APP_DIR / "icon.ico"
LNK_NAME = "Subtitle Voice.lnk"
OLD_LNK_NAME = "Озвучка субтитров.lnk"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "SubtitleVoice"


def pythonw_path():
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    return str(w if w.exists() else exe)


def make_icon():
    if ICON.exists():  # готовая иконка программы лежит рядом
        return
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, 248, 248), radius=48, fill=(32, 36, 48, 255))
    green = (80, 200, 120, 255)
    d.polygon([(48, 74), (84, 74), (120, 44), (120, 128), (84, 98), (48, 98)], fill=green)
    d.arc((104, 52, 172, 120), -55, 55, fill=green, width=11)
    d.arc((122, 30, 208, 142), -55, 55, fill=green, width=11)
    d.rounded_rectangle((40, 160, 216, 184), radius=10, fill=(255, 255, 255, 255))
    d.rounded_rectangle((72, 198, 184, 220), radius=10, fill=(255, 255, 255, 255))
    img.save(ICON, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])


def _folders():
    import win32com.client
    shell = win32com.client.Dispatch("WScript.Shell")
    return shell, [shell.SpecialFolders("Desktop"), shell.SpecialFolders("Programs")]


def create_shortcuts():
    """Создаёт ярлыки. Имя только из латиницы: русские имена ломают WScript.Shell на части систем."""
    try:
        make_icon()
    except Exception as e:
        print("Icon not created:", e)
    shell, folders = _folders()
    created = 0
    for folder in folders:
        if not folder:
            continue
        path = os.path.join(folder, LNK_NAME)
        try:
            lnk = shell.CreateShortCut(path)
            lnk.TargetPath = pythonw_path()
            lnk.Arguments = f'"{APP_PY}"'
            lnk.WorkingDirectory = str(APP_DIR)
            lnk.Description = "Subtitle Voice"
            if ICON.exists():
                lnk.IconLocation = str(ICON)
            lnk.save()
            created += 1
            print("Shortcut created:", path)
        except Exception as e:
            print("Shortcut failed:", path, "-", e)
    if created == 0:
        sys.exit(1)


def remove_shortcuts():
    try:
        _, folders = _folders()
    except Exception:
        return
    for folder in folders:
        for name in (LNK_NAME, OLD_LNK_NAME):
            p = os.path.join(folder, name) if folder else ""
            if p and os.path.exists(p):
                try:
                    os.remove(p)
                    print("Shortcut removed:", p)
                except Exception as e:
                    print("Could not remove shortcut:", e)


def set_autostart(enabled):
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            if getattr(sys, "frozen", False):      # собранная версия (.exe)
                cmd = f'"{sys.executable}" --minimized'
            else:
                cmd = f'"{pythonw_path()}" "{APP_PY}" --minimized'
            winreg.SetValueEx(key, RUN_NAME, 0, winreg.REG_SZ, cmd)
        else:
            try:
                winreg.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "make-icon":
        make_icon()
        print("Значок создан:", ICON)
    elif action == "create-shortcuts":
        create_shortcuts()
    elif action == "remove-all":
        remove_shortcuts()
        try:
            set_autostart(False)
        except Exception as e:
            print("Автозапуск не снят:", e)
    else:
        print("Использование: install_helper.py create-shortcuts | remove-all")


if __name__ == "__main__":
    main()
