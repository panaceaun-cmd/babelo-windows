"""Чёрная плашка с переведёнными субтитрами поверх оригинала.

Окно невидимо для захвата экрана (SetWindowDisplayAffinity), поэтому распознавание продолжает
видеть оригинальные субтитры под плашкой и не читает наш собственный перевод.
Работает в играх в режиме «Окно без рамки» (в настоящем полноэкранном режиме поверх игры не рисуется).
"""
import ctypes
import tkinter as tk
from tkinter import font as tkfont

from sv.config import log

GWL_EXSTYLE = -20
GA_ROOT = 2
WS_EX_TRANSPARENT = 0x00000020
WS_EX_NOACTIVATE = 0x08000000
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_LAYERED = 0x00080000
WDA_EXCLUDEFROMCAPTURE = 0x00000011


class TranslationOverlay:
    def __init__(self, master):
        self.master = master
        self.win = None
        self.canvas = None
        self.supported = True      # False, если Windows не умеет скрывать окно от захвата экрана
        self.visible = False

    def _create(self):
        w = tk.Toplevel(self.master)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg="black")
        self.canvas = tk.Canvas(w, bg="black", highlightthickness=0, bd=0)
        self.canvas.pack(fill="both", expand=True)
        self.win = w
        w.geometry("10x10+0+0")
        w.update_idletasks()
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.GetAncestor(w.winfo_id(), GA_ROOT) or w.winfo_id()
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style |= WS_EX_TRANSPARENT | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_LAYERED
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
            if not user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE):
                self.supported = False
        except Exception:
            self.supported = False
        if not self.supported:
            log("Эта версия Windows не умеет скрывать плашку от захвата экрана: "
                "замена субтитров на экране отключена (озвучка работает).")
            w.destroy()
            self.win = None

    @staticmethod
    def _wrap(fnt, text, max_w):
        lines = []
        for para in text.split("\n"):
            cur = ""
            for word in para.split(" "):
                trial = (cur + " " + word).strip()
                if cur and fnt.measure(trial) > max_w:
                    lines.append(cur)
                    cur = word
                else:
                    cur = trial
            lines.append(cur)
        return lines

    def show(self, rect, region, text, pad=10, font_pct=100):
        """rect/region: (left, top, width, height) на экране. Плашка закрывает rect, а при длинном
        переводе растёт в пределах region. font_pct: 100 = размер шрифта как у оригинала."""
        if not self.supported:
            return
        if self.win is None:
            self._create()
            if self.win is None:
                return
        rl, rt, rw, rh = rect
        gl, gt, gw, gh = region
        width = max(80, min(gw, rw))
        left = max(gl, min(rl + (rw - width) // 2, gl + gw - width))

        # базовый размер = высота строки оригинала; потом масштаб из настроек; при нехватке места уменьшаем
        base = max(10, int((rh - 2 * pad) * 0.8))
        size = max(8, int(base * max(30, min(400, int(font_pct))) / 100))
        inner = max(40, width - 2 * pad)
        while True:
            fnt = tkfont.Font(family="Segoe UI", size=-size, weight="bold")
            lines = self._wrap(fnt, text, inner)
            line_h = fnt.metrics("linespace")
            text_h = line_h * len(lines)
            if text_h + 2 * pad <= gh or size <= 8:
                break
            size -= 2
        height = min(gh, max(rh, text_h + 2 * pad))
        cy = rt + rh // 2
        top = max(gt, min(cy - height // 2, gt + gh - height))

        self.win.geometry(f"{int(width)}x{int(height)}+{int(left)}+{int(top)}")
        self._fnt, self._lines, self._w, self._h, self._line_h = fnt, lines, width, height, line_h
        self._hl = -1
        self._draw()
        if not self.visible:
            self.win.deiconify()
            self.visible = True
        self.win.attributes("-topmost", True)

    def words(self):
        return [w for ln in getattr(self, "_lines", []) for w in ln.split(" ") if w]

    def _draw(self):
        """Рисует слова по одному: белые, а озвучиваемое слово - жёлтое."""
        c = self.canvas
        c.delete("all")
        fnt, lines = self._fnt, self._lines
        y = (self._h - self._line_h * len(lines)) / 2
        idx = 0
        space = fnt.measure(" ")
        for ln in lines:
            ws = [w for w in ln.split(" ") if w]
            total = sum(fnt.measure(w) for w in ws) + space * max(0, len(ws) - 1)
            x = (self._w - total) / 2
            for w in ws:
                col = "#FFD600" if idx == self._hl else "white"
                c.create_text(x, y, text=w, fill=col, font=fnt, anchor="nw")
                x += fnt.measure(w) + space
                idx += 1
            y += self._line_h

    def highlight(self, idx):
        """Подсветить слово с номером idx (-1 = без подсветки)."""
        if self.win is None or not self.visible or idx == getattr(self, "_hl", -1):
            return
        self._hl = idx
        try:
            self._draw()
        except Exception:
            pass

    def hide(self):
        if self.win is not None and self.visible:
            self.win.withdraw()
        self.visible = False

    def destroy(self):
        if self.win is not None:
            try:
                self.win.destroy()
            except Exception:
                pass
            self.win = None
        self.visible = False
