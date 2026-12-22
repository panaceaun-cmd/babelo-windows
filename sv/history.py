"""Общий журнал переводов для всех программ (файл %LOCALAPPDATA%\\Babelo\\history.jsonl) и окно просмотра:
поиск, избранное ★, копирование, озвучка, экспорт в TXT / Word."""
import json
import os
import threading
import time

MAX_ITEMS = 5000
_lock = threading.Lock()


def path():
    d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Babelo")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "history.jsonl")


def add(app, src, dst, orig, tr):
    """app: 'talk' | 'screen' | 'quick' | ...; пустые и повторяющиеся подряд записи не пишутся."""
    orig, tr = (orig or "").strip(), (tr or "").strip()
    if not orig or not tr:
        return
    rec = {"t": time.strftime("%Y-%m-%d %H:%M:%S"), "app": app, "src": src or "", "dst": dst or "",
           "orig": orig[:3000], "tr": tr[:3000], "fav": False}
    with _lock:
        try:
            items = load()
            if items and items[-1]["orig"] == rec["orig"] and items[-1]["tr"] == rec["tr"]:
                return
            with open(path(), "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            if len(items) > MAX_ITEMS:
                save(items[-MAX_ITEMS // 2:] + [rec])
        except Exception:
            pass


def load():
    out = []
    try:
        with open(path(), encoding="utf-8") as f:
            for ln in f:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    pass
    except OSError:
        pass
    return out


def save(items):
    tmp = path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp, path())


APPS = {"talk": "Talking Translator", "screen": "ScreenTranslator", "quick": "Быстрый перевод", "video": "Video Translation", "subs": "Subtitle Voice"}


class HistoryWindow:
    def __init__(self, tk, root, speak=None):
        from tkinter import ttk
        self.tk, self.ttk, self.speak = tk, ttk, speak
        self.items = []
        win = self.win = tk.Toplevel(root)
        win.title("Журнал переводов — все программы")
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        win.geometry("%dx%d+%d+%d" % (min(1100, sw - 80), min(640, sh - 100), 40, 40))
        top = ttk.Frame(win)
        top.pack(fill="x", padx=8, pady=6)
        ttk.Label(top, text="Поиск:").pack(side="left")
        self.q = tk.StringVar()
        e = ttk.Entry(top, textvariable=self.q, width=34)
        e.pack(side="left", padx=6)
        self.q.trace_add("write", lambda *_: self.fill())
        self.only_fav = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="★ только избранное", variable=self.only_fav, command=self.fill).pack(side="left", padx=8)
        for text, cmd in (("★ В избранное", self.toggle_fav), ("Копировать перевод", self.copy_tr), ("Озвучить", self.say),
                          ("Экспорт TXT", lambda: self.export("txt")), ("Экспорт Word", lambda: self.export("docx")), ("Удалить", self.delete)):
            ttk.Button(top, text=text, command=cmd).pack(side="left", padx=2)
        cols = ("time", "app", "pair", "orig", "tr")
        tv = self.tv = ttk.Treeview(win, columns=cols, show="headings", selectmode="extended")
        for c, t, w in (("time", "Время", 130), ("app", "Программа", 130), ("pair", "Языки", 70), ("orig", "Оригинал", 330), ("tr", "Перевод", 330)):
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(win, command=tv.yview)
        tv.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", pady=(0, 8))
        tv.pack(fill="both", expand=True, padx=(8, 0), pady=(0, 8))
        self.detail = tk.Label(win, text="", anchor="w", justify="left", wraplength=1000, fg="#444")
        self.detail.pack(side="bottom", fill="x", padx=10, pady=(0, 6))
        tv.bind("<<TreeviewSelect>>", self.show_detail)
        win.bind("<Escape>", lambda e: win.destroy())
        self.reload()
        e.focus_set()

    def reload(self):
        self.items = load()
        self.fill()

    def fill(self):
        q = self.q.get().strip().lower()
        self.tv.delete(*self.tv.get_children())
        self.rows = {}
        for i in range(len(self.items) - 1, -1, -1):
            it = self.items[i]
            if self.only_fav.get() and not it.get("fav"):
                continue
            if q and q not in (it["orig"] + " " + it["tr"]).lower():
                continue
            iid = self.tv.insert("", "end", values=(it["t"], ("★ " if it.get("fav") else "") + APPS.get(it["app"], it["app"]),
                                                    (it.get("src", "") + "→" + it.get("dst", "")).strip("→"),
                                                    it["orig"].replace("\n", " ")[:200], it["tr"].replace("\n", " ")[:200]))
            self.rows[iid] = i

    def chosen(self):
        return [self.items[self.rows[i]] for i in self.tv.selection() if i in self.rows]

    def show_detail(self, _e=None):
        ch = self.chosen()
        self.detail.config(text=("%s\n%s" % (ch[0]["orig"], ch[0]["tr"]))[:900] if ch else "")

    def toggle_fav(self):
        ch = self.chosen()
        if ch:
            new = not all(c.get("fav") for c in ch)
            for c in ch:
                c["fav"] = new
            save(self.items)
            self.fill()

    def copy_tr(self):
        ch = self.chosen()
        if ch:
            self.win.clipboard_clear()
            self.win.clipboard_append("\n".join(c["tr"] for c in ch))

    def say(self):
        ch = self.chosen()
        if ch and self.speak:
            c = ch[0]
            threading.Thread(target=lambda: self.speak(c["tr"], c.get("dst") or "en"), daemon=True).start()

    def delete(self):
        from tkinter import messagebox
        ch = self.chosen()
        if ch and messagebox.askyesno("Журнал", "Удалить выбранные записи (%d)?" % len(ch), parent=self.win):
            ids = {id(c) for c in ch}
            self.items = [i for i in self.items if id(i) not in ids]
            save(self.items)
            self.fill()

    def export(self, kind):
        from tkinter import filedialog
        ch = self.chosen() or [self.items[i] for i in sorted(self.rows.values())]
        if not ch:
            return
        p = filedialog.asksaveasfilename(parent=self.win, defaultextension="." + kind, initialfile="translations-%s.%s" % (time.strftime("%Y-%m-%d"), kind))
        if not p:
            return
        if kind == "txt":
            with open(p, "w", encoding="utf-8-sig") as f:
                for c in ch:
                    f.write("[%s] %s %s→%s\n%s\n%s\n\n" % (c["t"], APPS.get(c["app"], c["app"]), c.get("src", ""), c.get("dst", ""), c["orig"], c["tr"]))
        else:
            from xml.sax.saxutils import escape
            import zipfile
            body = "".join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % escape(line)
                           for c in ch for line in ("[%s] %s" % (c["t"], APPS.get(c["app"], c["app"])), c["orig"], c["tr"], ""))
            doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   '<w:body>%s</w:body></w:document>' % body)
            ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                  '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                  '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
            rl = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                  '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
            with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("[Content_Types].xml", ct)
                z.writestr("_rels/.rels", rl)
                z.writestr("word/document.xml", doc)
