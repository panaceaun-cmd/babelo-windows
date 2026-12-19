"""Какое окно сейчас активно: имя программы и заголовок (для профилей по программам)."""
import ctypes
import os
from ctypes import wintypes


def foreground_info():
    """(pid, имя exe в нижнем регистре, заголовок окна) или None."""
    try:
        u, k = ctypes.windll.user32, ctypes.windll.kernel32
        h = u.GetForegroundWindow()
        if not h:
            return None
        buf = ctypes.create_unicode_buffer(300)
        u.GetWindowTextW(h, buf, 299)
        title = buf.value
        pid = wintypes.DWORD(0)
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        exe = ""
        hp = k.OpenProcess(0x1000, False, pid.value)       # PROCESS_QUERY_LIMITED_INFORMATION
        if hp:
            try:
                size = wintypes.DWORD(600)
                pb = ctypes.create_unicode_buffer(600)
                if k.QueryFullProcessImageNameW(hp, 0, pb, ctypes.byref(size)):
                    exe = os.path.basename(pb.value).lower()
            finally:
                k.CloseHandle(hp)
        return pid.value, exe, title
    except Exception:
        return None
