# -*- coding: utf-8 -*-
"""Закладки-«таблетки» с картинками, как в Super Planner Calendar и на Android: крупные скруглённые кнопки в сетке на всю ширину,
выбранная — жёлтая. Заменяет ttk.Notebook в окне Subtitle Voice (те же вызовы add / select / pack)."""
from tkinter import ttk


class PillTabs(ttk.Frame):
    def __init__(self, master, cols=3, **kw):
        super().__init__(master, **kw)
        self.cols = cols
        self.bar = ttk.Frame(self)
        self.bar.pack(fill="x", pady=(2, 6))
        self.pages, self.btns, self.cur = [], [], None

    def add(self, child, text="", **kw):
        i = len(self.pages)
        self.pages.append(child)
        from sv.launcher import PillBtn
        try:
            bg = ttk.Style().lookup("TFrame", "background") or "#1b1f2e"
        except Exception:
            bg = "#1b1f2e"
        b = PillBtn(self.bar, text, lambda c=child: self.select(c), "navy", bg=bg, h=54, minw=200)   # глянцевые таблетки — как в остальных меню
        r, c = divmod(i, self.cols)
        b.grid(row=r, column=c, sticky="nsew", padx=3, pady=3)
        self.bar.columnconfigure(c, weight=1, uniform="pt")
        self.btns.append(b)
        if self.cur is None:
            self.select(child)

    def tabs(self):
        return list(self.pages)

    def index(self, what):
        if what == "current" and self.cur is not None:
            return self.pages.index(self.cur)
        return self.pages.index(what) if what in self.pages else 0

    def select(self, child=None):
        if child is None:
            return self.cur
        if isinstance(child, int):
            child = self.pages[child]
        for p, b in zip(self.pages, self.btns):
            if p is child:
                p.pack(fill="both", expand=True)
                b.set_kind("gold")
            else:
                p.pack_forget()
                b.set_kind("navy")
        self.cur = child
        try:
            self.event_generate("<<NotebookTabChanged>>")
        except Exception:
            pass
