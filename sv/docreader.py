"""Чтение документов (PDF, Word, Excel, PowerPoint, TXT) вслух с подсветкой читаемого предложения."""
import re
import threading
import time
from pathlib import Path

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from sv import translate as tr
from sv.config import log

EXTS = (".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".txt", ".md", ".epub", ".fb2", ".zip", ".rtf", ".html", ".htm", ".odt", ".ods", ".odp", ".djvu", ".djv")
MAX_ROWS = 5000
MAX_SENT = 400

import html as _html
import os
import shutil
import subprocess
import zipfile
from html.parser import HTMLParser

_BLOCK = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "title", "text:p", "text:h", "table:table-row"}


class _Strip(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style", "head"):
            self.skip += 1
        if tag in _BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in ("script", "style", "head"):
            self.skip = max(0, self.skip - 1)
        if tag in _BLOCK:
            self.out.append("\n")

    def handle_data(self, d):
        if not self.skip:
            self.out.append(d)


def _clean(t):
    t = re.sub(r"[ \t\u00a0]+", " ", t)
    return "\n".join(l.strip() for l in t.split("\n") if l.strip())


def html_to_text(raw):
    if isinstance(raw, bytes):
        m = re.search(rb"charset=[\"']?([\w-]+)", raw[:2000])
        enc = m.group(1).decode() if m else "utf-8"
        try:
            raw = raw.decode(enc)
        except Exception:
            raw = raw.decode("utf-8", "replace")
    p = _Strip()
    p.feed(raw)
    return _clean("".join(p.out))


def _xml_text(raw):
    """Текст из XML (fb2, odf): абзацы - по концам тегов."""
    if isinstance(raw, bytes):
        m = re.match(rb"\s*<\?xml[^>]*encoding=[\"']([\w-]+)", raw)
        try:
            raw = raw.decode(m.group(1).decode() if m else "utf-8")
        except Exception:
            raw = raw.decode("utf-8", "replace")
    raw = re.sub(r"<binary[^>]*>.*?</binary>", "", raw, flags=re.S)       # картинки fb2 в base64
    raw = re.sub(r"</(p|title|subtitle|v|text:p|text:h|table:table-row|stanza|section|cite|epigraph)>", "\n", raw)
    raw = re.sub(r"<(empty-line|text:line-break)\s*/>", "\n", raw)
    raw = re.sub(r"<[^>]+>", "", raw)
    return _clean(_html.unescape(raw))


def _rtf_text(raw):
    t = raw.decode("latin-1") if isinstance(raw, bytes) else raw
    m = re.search(r"\\ansicpg(\d+)", t)
    cp = "cp" + m.group(1) if m else "cp1251"
    for grp in ("fonttbl", "colortbl", "stylesheet", "info"):          # служебные группы целиком
        while True:
            i = t.find("{\\" + grp)
            if i < 0:
                break
            depth, j = 0, i
            while j < len(t):
                depth += (t[j] == "{") - (t[j] == "}")
                j += 1
                if depth == 0:
                    break
            t = t[:i] + t[j:]
    def hx(m):
        try:
            return bytes([int(m.group(1), 16)]).decode(cp)
        except Exception:
            return "?"
    t = re.sub(r"\\'([0-9a-fA-F]{2})", hx, t)
    t = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), t)
    t = re.sub(r"\\(par|line|row)\b ?", "\n", t)
    t = re.sub(r"\{\\\*[^{}]*\}", "", t)
    t = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", t)
    t = re.sub(r"[{}]", "", t)
    return _clean(t)


def _find_djvutxt():
    p = shutil.which("djvutxt")
    if p:
        return p
    for base in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""), os.environ.get("LOCALAPPDATA", "") + r"\Programs"):
        for d in ("DjVuLibre", "DjVuLibre-3.5"):
            c = os.path.join(base, d, "djvutxt.exe")
            if base and os.path.exists(c):
                return c
    return None


def _djvu(path):
    exe = _find_djvutxt()
    if not exe:
        raise RuntimeError("Для DjVu нужна бесплатная программа DjVuLibre.\nУстановите её командой в командной строке:\nwinget install DjVuLibre.DjVuLibre\nи откройте файл снова.")
    flags = 0x08000000 if os.name == "nt" else 0
    r = subprocess.run([exe, str(path), "-"], capture_output=True, creationflags=flags, timeout=300)
    txt = r.stdout.decode("utf-8", "replace")
    pages = [t.strip() for t in txt.split("\x0c")]
    out = [(f"Страница {i}", re.sub(r"[ \t]*\n[ \t]*", "\n", t)) for i, t in enumerate(pages, 1) if t]
    if not out:
        raise RuntimeError("В DjVu-файле нет текстового слоя (это скан-картинки). Распознавание сканов не поддерживается.")
    return out


def _read_text_file(path):
    raw = Path(path).read_bytes()
    for enc in ("utf-8-sig", "cp1251", "utf-16"):
        try:
            return raw.decode(enc)
        except Exception:
            pass
    return raw.decode("utf-8", "replace")


def extract(path):
    """Возвращает список блоков (заголовок, текст). Заголовок - 'Страница 3', 'Слайд 2' и т.п. (читается вслух не будет)."""
    ext = Path(path).suffix.lower()
    blocks = []
    if ext == ".pdf":
        from pypdf import PdfReader
        r = PdfReader(str(path))
        if r.is_encrypted:
            try:
                r.decrypt("")
            except Exception:
                raise RuntimeError("PDF защищён паролем")
        for i, page in enumerate(r.pages, 1):
            t = (page.extract_text() or "").strip()
            if t:
                blocks.append((f"Страница {i}", t))
    elif ext == ".docx":
        import docx
        d = docx.Document(str(path))
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        parts = []
        for el in d.element.body.iterchildren():
            tag = el.tag.rsplit("}", 1)[-1]
            if tag == "p":
                t = Paragraph(el, d).text.strip()
                if t:
                    parts.append(t)
            elif tag == "tbl":
                for row in Table(el, d).rows:
                    cells = []
                    for c in row.cells:
                        ct = c.text.strip()
                        if ct and (not cells or cells[-1] != ct):
                            cells.append(ct)
                    if cells:
                        parts.append(". ".join(cells))
        if parts:
            blocks.append(("", "\n".join(parts)))
    elif ext in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
        for ws in wb.worksheets:
            lines = []
            for n, row in enumerate(ws.iter_rows(values_only=True), 1):
                if n > MAX_ROWS:
                    lines.append("(остальные строки пропущены)")
                    break
                vals = [str(v).strip() for v in row if v is not None and str(v).strip()]
                if vals:
                    lines.append(f"Строка {n}: " + ", ".join(vals) + ".")
            if lines:
                blocks.append((f"Лист {ws.title}", "\n".join(lines)))
        wb.close()
    elif ext == ".pptx":
        from pptx import Presentation
        prs = Presentation(str(path))

        def shape_texts(shapes, out):
            for sh in shapes:
                try:
                    if sh.shape_type == 6:            # группа
                        shape_texts(sh.shapes, out)
                        continue
                    if getattr(sh, "has_table", False) and sh.has_table:
                        for row in sh.table.rows:
                            cells = [c.text.strip() for c in row.cells if c.text.strip()]
                            if cells:
                                out.append(". ".join(cells))
                    elif sh.has_text_frame:
                        for p in sh.text_frame.paragraphs:
                            t = "".join(r.text for r in p.runs).strip() or p.text.strip()
                            if t:
                                out.append(t)
                except Exception:
                    continue

        for i, slide in enumerate(prs.slides, 1):
            out = []
            shape_texts(slide.shapes, out)
            try:
                if slide.has_notes_slide:
                    nt = slide.notes_slide.notes_text_frame.text.strip()
                    if nt:
                        out.append("Заметки: " + nt)
            except Exception:
                pass
            if out:
                blocks.append((f"Слайд {i}", "\n".join(out)))
    elif ext in (".djvu", ".djv"):
        blocks = _djvu(path)
    elif ext == ".epub":
        z = zipfile.ZipFile(str(path))
        names = z.namelist()
        order = []
        try:
            opf = next(n for n in names if n.lower().endswith(".opf"))
            base = opf.rpartition("/")[0]
            x = z.read(opf).decode("utf-8", "replace")
            man = dict(re.findall(r'<(?:\w+:)?item[^>]*?id="([^"]+)"[^>]*?href="([^"]+)"', x))
            man.update({a: b for b, a in re.findall(r'<(?:\w+:)?item[^>]*?href="([^"]+)"[^>]*?id="([^"]+)"', x)})
            from urllib.parse import unquote
            for idref in re.findall(r'<(?:\w+:)?itemref[^>]*?idref="([^"]+)"', x):
                if idref in man:
                    order.append((base + "/" if base else "") + unquote(man[idref]))
        except Exception:
            pass
        if not order:
            order = sorted(n for n in names if n.lower().endswith((".xhtml", ".html", ".htm")))
        for i, n in enumerate(order, 1):
            try:
                t = html_to_text(z.read(n))
            except Exception:
                continue
            if t:
                blocks.append((f"Часть {i}", t))
    elif ext in (".fb2", ".zip"):
        if ext == ".zip":
            z = zipfile.ZipFile(str(path))
            fn = next((n for n in z.namelist() if n.lower().endswith(".fb2")), None)
            if not fn:
                raise RuntimeError("В ZIP-архиве нет файла .fb2")
            raw = z.read(fn)
        else:
            raw = Path(path).read_bytes()
        t = _xml_text(raw)
        if t:
            blocks.append(("", t))
    elif ext in (".odt", ".ods", ".odp"):
        t = _xml_text(zipfile.ZipFile(str(path)).read("content.xml"))
        if t:
            blocks.append(("", t))
    elif ext == ".rtf":
        t = _rtf_text(Path(path).read_bytes())
        if t:
            blocks.append(("", t))
    elif ext in (".html", ".htm"):
        t = html_to_text(Path(path).read_bytes())
        if t:
            blocks.append(("", t))
    elif ext in (".txt", ".md"):
        t = _read_text_file(path).strip()
        if t:
            blocks.append(("", t))
    else:
        raise RuntimeError("Неподдерживаемый формат: " + ext + "\nПоддерживаются: PDF, DOCX, XLSX, PPTX, EPUB, FB2 (и .fb2.zip), RTF, HTML, ODT/ODS/ODP, DjVu, TXT.\nСтарые .doc/.xls/.ppt и MOBI сохраните в другом формате (например, EPUB).")
    return blocks


_SPLIT = re.compile(r"(?<=[.!?…])[\"'»)\]]*\s+|\n+")


def split_sentences(text):
    """Список (начало, конец) предложений в text."""
    spans = []
    pos = 0
    for m in _SPLIT.finditer(text):
        spans.append((pos, m.start() + len(m.group(0).rstrip())))
        pos = m.end()
    spans.append((pos, len(text)))
    out = []
    for a, b in spans:
        while b - a > MAX_SENT:                       # слишком длинные режем по пробелу
            cut = text.rfind(" ", a, a + MAX_SENT)
            if cut <= a:
                cut = a + MAX_SENT
            out.append((a, cut))
            a = cut + 1
        if text[a:b].strip() and re.search(r"\w", text[a:b]):
            out.append((a, b))
    return out


MODES = [
    ("orig", "Читать оригинал на языке оригинала"),
    ("keep", "Читать перевод, оригинал оставить"),
    ("replace", "Читать перевод, заменить оригинал переводом на тех же местах"),
    ("word", "Оригинал, затем перевод: по одному слову"),
    ("phrase", "Оригинал, затем перевод: по фразам"),
    ("sent", "Оригинал, затем перевод: по предложениям"),
    ("all", "Оригинал, затем перевод: весь текст"),
]
_PHRASE = re.compile(r"[,;:—–]\s+")
_WORD = re.compile(r"\w+(?:['’\-]\w+)*", re.U)


def split_phrases(text, a0):
    """Фразы внутри предложения: [(начало, конец)] в абсолютных смещениях (a0 - начало предложения)."""
    cuts, pos = [], 0
    for m in _PHRASE.finditer(text):
        end = m.start() + 1
        if end - pos >= 12:
            cuts.append((pos, end))
            pos = m.end()
    cuts.append((pos, len(text)))
    if len(cuts) > 1 and cuts[-1][1] - cuts[-1][0] < 12:      # короткий хвост присоединяем к предыдущей фразе
        a, _ = cuts[-2]
        cuts = cuts[:-2] + [(a, len(text))]
    return [(a0 + a, a0 + b) for a, b in cuts if text[a:b].strip()]


class DocWindow:
    AHEAD = 3

    def __init__(self, app):
        self.app = app
        self.sp = app.speaker
        self.blocks = []
        self.sents = []           # (start, end, текст предложения)
        self.items = []           # план чтения: dict(i, kind 'o'|'t', a, b, src)
        self.resolved = {}
        self.trc = {}
        self.replaced = set()
        self.idx = 0
        self.fed = 0
        self.gen = 0
        self.playing = False
        self.paused = False
        self.doc_lang = None
        self.size = 13
        self.win = tk.Toplevel(app.root)
        self.win.title("Чтение документа")
        self.win.geometry("860x700")
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        bar = ttk.Frame(self.win)
        bar.pack(fill="x", padx=8, pady=6)
        ttk.Button(bar, text="📂 Открыть…", command=self.open_file, style="Purple.TButton").pack(side="left")
        ttk.Button(bar, text="⏮", width=3, command=lambda: self.jump(-1)).pack(side="left", padx=(10, 0))
        self.play_btn = ttk.Button(bar, text="▶ Читать", command=self.toggle, style="Green.TButton")
        self.play_btn.pack(side="left", padx=2)
        ttk.Button(bar, text="⏭", width=3, command=lambda: self.jump(1)).pack(side="left")
        ttk.Button(bar, text="■ Стоп", command=self.stop, style="Red.TButton").pack(side="left", padx=2)
        ttk.Button(bar, text="A−", width=3, command=lambda: self.font(-1)).pack(side="right")
        ttk.Button(bar, text="A+", width=3, command=lambda: self.font(1)).pack(side="right", padx=2)
        bar2 = ttk.Frame(self.win)
        bar2.pack(fill="x", padx=8)
        ttk.Label(bar2, text="Режим чтения:").pack(side="left")
        self.mode = tk.StringVar(value=MODES[0][1])
        self.mode_cb = ttk.Combobox(bar2, textvariable=self.mode, state="readonly", width=62,
                                    values=[m[1] for m in MODES])
        self.mode_cb.pack(side="left", padx=6)
        self.mode_cb.bind("<<ComboboxSelected>>", lambda e: self.on_mode())
        self.info = tk.StringVar(value="Откройте файл: PDF, Word, Excel, PowerPoint, книгу (EPUB, FB2, DjVu) или TXT. Двойной щелчок по тексту - читать с этого места.")
        ttk.Label(self.win, textvariable=self.info, wraplength=830, justify="left").pack(fill="x", padx=8, pady=4)
        self.cur_var = tk.StringVar(value="")
        ttk.Label(self.win, textvariable=self.cur_var, wraplength=830, justify="left",
                  font=("Segoe UI", 11, "bold"), foreground="#14288c").pack(fill="x", padx=8)
        fr = ttk.Frame(self.win)
        fr.pack(fill="both", expand=True, padx=8, pady=(4, 8))
        self.text = tk.Text(fr, wrap="word", font=("Segoe UI", self.size), padx=10, pady=8, spacing3=4)
        sb = ttk.Scrollbar(fr, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.tag_configure("cur", background="#ffe14d", foreground="#000000")
        self.text.tag_configure("head", foreground="#777777", font=("Segoe UI", self.size - 2, "bold"))
        self.text.bind("<Double-Button-1>", self.on_dbl)
        self.text.bind("<Key>", lambda e: "break" if e.state & 4 == 0 and e.keysym not in ("Up", "Down", "Prior", "Next") else None)
        self.sp.on_start = self._on_start
        self.sp.on_end = self._on_end

    def mode_key(self):
        v = self.mode.get()
        return next((k for k, t in MODES if t == v), "orig")

    # ---- загрузка ----
    def open_file(self, path=None):
        if not path:
            path = filedialog.askopenfilename(parent=self.win, title="Выберите документ",
                filetypes=[("Документы и книги", "*.pdf *.docx *.xlsx *.xlsm *.pptx *.epub *.fb2 *.zip *.rtf *.html *.htm *.odt *.ods *.odp *.djvu *.djv *.txt *.md"), ("Все файлы", "*.*")])
        if not path:
            return
        self.stop()
        self.info.set("Загрузка файла: " + Path(path).name + " …")

        def work():
            try:
                blocks = extract(path)
                err = None
            except Exception as e:
                blocks, err = None, str(e)
                log(f"Чтение документа: {e}")
            self.app.ui_q.put(lambda: self._loaded(path, blocks, err))
        threading.Thread(target=work, daemon=True).start()

    def _render(self):
        """Выводит исходный текст; каждое предложение получает свою метку s<номер>, чтобы его можно было заменить переводом."""
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.sents = []
        self.replaced = set()
        full = ""
        for head, body in self.blocks:
            if head:
                full += head + "\n"
                self.text.insert("end", head + "\n", "head")
            base = len(full)
            full += body + "\n\n"
            pos = 0
            for a, b in split_sentences(body):
                if a > pos:
                    self.text.insert("end", body[pos:a])
                self.text.insert("end", body[a:b], (f"s{len(self.sents)}",))
                self.sents.append((base + a, base + b, body[a:b].strip()))
                pos = b
            self.text.insert("end", body[pos:] + "\n\n")

    def _loaded(self, path, blocks, err):
        if not self.win.winfo_exists():
            return
        if err or not blocks:
            self.info.set("Не удалось прочитать текст из файла.")
            messagebox.showwarning("Чтение документа", err or "В файле не найден текст.\nЕсли это скан (картинки) - распознавание сканов не поддерживается.", parent=self.win)
            return
        self.blocks = blocks
        self.trc = {}
        self._render()
        self.idx = 0
        sample = " ".join(s[2] for s in self.sents[:40])[:2000]
        self.doc_lang, _ = tr.detect(sample)
        nm = tr.LANGS.get(self.doc_lang, {}).get("name", "не определён") if self.doc_lang else "не определён"
        self.info.set(f"{Path(path).name} — предложений: {len(self.sents)}. Язык документа: {nm}. "
                      f"Перевод на: {tr.LANGS[self.app.target_lang()]['name']} (меняется на вкладке «Язык и перевод»).")
        self.text.see("1.0")
        self.text.focus_set()
        self.items = self._build_items()

    # ---- план чтения по режиму ----
    def _same_lang(self):
        return (not self.doc_lang) or tr.same_language(self.doc_lang, self.app.target_lang())

    def _build_items(self):
        mode = self.mode_key()
        if self._same_lang():
            mode = "orig"                     # язык документа совпадает с языком озвучки - переводить нечего
        items = []
        S = self.sents
        if mode == "orig":
            items = [dict(i=i, kind="o", a=None, b=None, src=t) for i, (_, _, t) in enumerate(S)]
        elif mode in ("keep", "replace"):
            items = [dict(i=i, kind="t", a=None, b=None, src=t) for i, (_, _, t) in enumerate(S)]
        elif mode == "sent":
            for i, (_, _, t) in enumerate(S):
                items.append(dict(i=i, kind="o", a=None, b=None, src=t))
                items.append(dict(i=i, kind="t", a=None, b=None, src=t))
        elif mode == "all":
            items = [dict(i=i, kind="o", a=None, b=None, src=t) for i, (_, _, t) in enumerate(S)]
            items += [dict(i=i, kind="t", a=None, b=None, src=t) for i, (_, _, t) in enumerate(S)]
        elif mode == "phrase":
            for i, (a, b, t) in enumerate(S):
                for pa, pb in split_phrases(t, a):
                    seg = t[pa - a:pb - a].strip()
                    for kind in ("o", "t"):
                        items.append(dict(i=i, kind=kind, a=pa, b=pb, src=seg))
        elif mode == "word":
            for i, (a, b, t) in enumerate(S):
                for m in _WORD.finditer(t):
                    w = m.group(0)
                    if not any(c.isalpha() for c in w):
                        continue
                    for kind in ("o", "t"):
                        items.append(dict(i=i, kind=kind, a=a + m.start(), b=a + m.end(), src=w))
        return items

    def on_mode(self):
        was_playing = self.playing
        cur = self.items[self.idx]["i"] if self.items and self.idx < len(self.items) else 0
        self.stop()
        if self.replaced and self.mode_key() != "replace":
            self._render()                     # возвращаем оригинальный текст на экран
        self.items = self._build_items()
        self.idx = next((k for k, it in enumerate(self.items) if it["i"] >= cur), 0)
        self.cur_var.set("")
        if was_playing:
            self.start(self.idx)

    # ---- чтение ----
    def _translate(self, text):
        if text in self.trc:
            return self.trc[text]
        out = None
        try:
            out = tr.translate(text, self.doc_lang, self.app.target_lang())
        except Exception as e:
            log(f"Перевод документа: {e}")
        self.trc[text] = out
        return out

    def _resolve(self, it):
        """(текст для озвучки, язык голоса). Перевод берётся на язык из «Язык и перевод», голос - из «Голос»."""
        tgt = self.app.target_lang()
        if it["kind"] == "t":
            t = self._translate(it["src"])
            if t:
                return t, tgt
            return it["src"], (self.doc_lang or None)       # перевод недоступен - читаем оригинал
        return it["src"], (self.doc_lang or None)

    def toggle(self):
        if not self.sents:
            self.open_file()
            return
        if self.playing and not self.paused:
            self.paused = True
            self.sp.pause()
            self.play_btn.configure(text="▶ Продолжить")
        elif self.playing and self.paused:
            self.paused = False
            self.sp.resume()
            self.play_btn.configure(text="⏸ Пауза")
        else:
            self.start(self.idx)

    def start(self, k):
        key = (self.mode_key(), self.doc_lang, self.app.target_lang())
        if not self.items or (not self.playing and key != getattr(self, "items_key", None)):
            cur = self.items[min(k, len(self.items) - 1)]["i"] if self.items else 0
            self.items = self._build_items()
            k = next((n for n, it in enumerate(self.items) if it["i"] >= cur), 0)
        self.items_key = key
        if not self.items:
            return
        self.sp.stop()
        self.gen += 1
        self.idx = max(0, min(k, len(self.items) - 1))
        self.fed = self.idx
        self.resolved = {}
        self.playing, self.paused = True, False
        self.play_btn.configure(text="⏸ Пауза")
        self._show(self.idx)
        threading.Thread(target=self._feeder, args=(self.gen,), daemon=True).start()

    def _feeder(self, gen):
        """Фоновый поток: переводит и ставит в очередь озвучки несколько пунктов плана вперёд."""
        while self.playing and self.gen == gen:
            if self.fed < len(self.items) and self.fed - self.idx < self.AHEAD:
                k = self.fed
                text, lang = self._resolve(self.items[k])
                if self.gen != gen:
                    return
                self.resolved[k] = text
                self.sp.say(text, lang, tag=(gen, k))
                self.fed += 1
            else:
                time.sleep(0.08)

    def stop(self):
        self.gen += 1
        self.playing = self.paused = False
        try:
            self.sp.stop()
        except Exception:
            pass
        try:
            self.play_btn.configure(text="▶ Читать")
        except Exception:
            pass

    def jump(self, d):
        """Переход на предыдущее/следующее предложение."""
        if not self.items:
            return
        cur = self.items[min(self.idx, len(self.items) - 1)]["i"]
        target = cur + d
        k = next((n for n, it in enumerate(self.items) if it["i"] >= target and it["kind"] == "o"), None)
        if k is None:
            k = next((n for n, it in enumerate(self.items) if it["i"] >= target), len(self.items) - 1)
        if self.playing:
            self.start(k)
        else:
            self.idx = k
            self._show(k)

    def on_dbl(self, e):
        if not self.sents:
            return
        pos = self.text.index(f"@{e.x},{e.y}")
        i = None
        for nm in self.text.tag_names(pos):
            if re.fullmatch(r"s\d+", nm):
                i = int(nm[1:])
                break
        if i is None:                                   # щелчок между предложениями - ближайшее следующее
            for n in range(len(self.sents)):
                rng = self.text.tag_ranges(f"s{n}")
                if rng and self.text.compare(rng[0], ">=", pos):
                    i = n
                    break
        if i is None:
            return
        k = next((n for n, it in enumerate(self.items) if it["i"] >= i), 0)
        self.win.after(10, lambda k=k: self.start(k))

    def _show(self, k):
        if not self.items:
            return
        it = self.items[k]
        self.text.tag_remove("cur", "1.0", "end")
        try:
            if it["a"] is None:
                rng = self.text.tag_ranges(f"s{it['i']}")
                if rng:
                    self.text.tag_add("cur", rng[0], rng[1])
                    self.text.see(rng[0])
            else:
                self.text.tag_add("cur", f"1.0+{it['a']}c", f"1.0+{it['b']}c")
                self.text.see(f"1.0+{it['a']}c")
        except Exception:
            pass

    # вызываются из потока воспроизведения
    def _on_start(self, tag):
        self.app.ui_q.put(lambda: self._ui_start(tag))

    def _on_end(self, tag):
        self.app.ui_q.put(lambda: self._ui_end(tag))

    def _ui_start(self, tag):
        if not self.playing or tag[0] != self.gen or not self.win.winfo_exists():
            return
        self.idx = tag[1]
        it = self.items[self.idx]
        spoken = self.resolved.get(self.idx, "")
        if it["kind"] == "t":
            self.cur_var.set("Перевод: " + spoken)
            if self.mode_key() == "replace" and it["i"] not in self.replaced and spoken and spoken != it["src"]:
                self._replace(it["i"], spoken)
        else:
            self.cur_var.set("")
        self._show(self.idx)

    def _replace(self, i, new_text):
        """Заменяет предложение на экране переводом, на том же месте."""
        rng = self.text.tag_ranges(f"s{i}")
        if not rng:
            return
        self.text.replace(rng[0], rng[1], new_text, (f"s{i}",))
        self.replaced.add(i)

    def _ui_end(self, tag):
        if not self.playing or tag[0] != self.gen or not self.win.winfo_exists():
            return
        self.idx = tag[1] + 1
        if self.idx >= len(self.items):
            self.idx = 0
            self.stop()
            self.cur_var.set("")
            self.info.set("Чтение закончено.")
            return

    def font(self, d):
        self.size = max(8, min(36, self.size + d))
        self.text.configure(font=("Segoe UI", self.size))
        self.text.tag_configure("head", font=("Segoe UI", self.size - 2, "bold"))

    def close(self):
        self.stop()
        self.sp.on_start = self.sp.on_end = None
        self.app.doc_win = None
        self.win.destroy()
