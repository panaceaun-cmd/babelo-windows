"""ScreenTranslator: editing the recognised text and saving it (TXT, Word, PDF, JPEG, PNG) or sending it.

The text keeps its place, size and colour: the picture is re-rendered by the same code that draws the
translation (render_translation), and the Word file puts every paragraph in a frame at the exact
position of the original text (real, editable text — not a picture of it)."""
import io
import os
import re
import time
import zipfile
from xml.sax.saxutils import escape

SEP = "─" * 14

TEXTS = {
    "ru": {"title": "Распознанный текст — правка и сохранение", "copy": "Копировать всё", "paste": "Вставить", "undo": "Отменить",
           "preview": "Обновить вид", "txt": "TXT (блокнот)", "docx": "Word (.docx)", "pdf": "PDF", "jpg": "JPEG", "png": "PNG",
           "send": "Отправить ▾", "mail": "По почте (текст)", "folder": "Показать файл в папке", "img": "Картинку — в буфер обмена",
           "saved": "Сохранено: %s", "copied": "Скопировано", "hint": "Правьте текст справа: блоки разделены линией. Картинка слева обновляется "
           "сама и показывает, как текст ляжет на прежние места тем же размером.", "fail": "Не удалось: %s", "saveas": "Сохранить как", "edit_btn": "✎ Правка и сохранение  (Ctrl+E)"},
    "en": {"title": "Recognised text — edit and save", "copy": "Copy all", "paste": "Paste", "undo": "Undo",
           "preview": "Refresh view", "txt": "TXT (Notepad)", "docx": "Word (.docx)", "pdf": "PDF", "jpg": "JPEG", "png": "PNG",
           "send": "Send ▾", "mail": "By e-mail (text)", "folder": "Show file in folder", "img": "Picture to clipboard",
           "saved": "Saved: %s", "copied": "Copied", "hint": "Edit the text on the right: blocks are separated by a line. The picture on the left "
           "refreshes by itself and shows the text on its old places at the same size.", "fail": "Failed: %s", "saveas": "Save as", "edit_btn": "✎ Edit and save  (Ctrl+E)"},
}


def label(lang):
    return TEXTS.get(lang) or TEXTS["en"]


# ---------------------------------------------------------------- text <-> editor
def texts_to_editor(texts):
    return ("\n" + SEP + "\n").join(t.strip("\n") for t in texts)


def editor_to_texts(raw, n):
    """Edited text back to one string per block; extra pieces join the last block, missing ones are empty."""
    parts = re.split(r"\n?" + SEP + r"\n?", raw.replace("\r\n", "\n"))
    if len(parts) > n and n > 0:
        parts = parts[:n - 1] + ["\n".join(parts[n - 1:])]
    return (parts + [""] * n)[:n]


def build_txt(texts):
    return "\n\n".join(t.strip() for t in texts if t.strip()) + "\n"


# ---------------------------------------------------------------- Word without extra libraries
def _hex(c):
    try:
        return "%02X%02X%02X" % tuple(int(v) for v in c[:3])
    except Exception:
        return "000000"


def build_docx(path, items, texts, size, plate=None):
    """items: [{x, y, w, h, size_px, line_h, fg, bold}] in picture pixels; plate: PIL picture of the page without
    its text (placed behind the text, so tables, lines and drawings stay where they were)."""
    W, H = size
    k = min(1.0, 2000.0 / max(W, H, 1))                       # Word pages are at most 22 in (2112 px at 96 dpi)
    tw = lambda px: int(round(px * k * 15))                   # px (96 dpi) -> twips
    body = []
    drawing = ""
    media = b""
    if plate is not None:
        buf = io.BytesIO()
        plate.convert("RGB").save(buf, "PNG")
        media = buf.getvalue()
        emu = lambda px: int(round(px * k * 9525))
        drawing = (
            '<w:p><w:pPr><w:spacing w:before="0" w:after="0" w:line="20" w:lineRule="exact"/></w:pPr><w:r><w:drawing>'
            '<wp:anchor distT="0" distB="0" distL="0" distR="0" simplePos="0" relativeHeight="0" behindDoc="1" locked="0" layoutInCell="1" allowOverlap="1">'
            '<wp:simplePos x="0" y="0"/><wp:positionH relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionH>'
            '<wp:positionV relativeFrom="page"><wp:posOffset>0</wp:posOffset></wp:positionV>'
            '<wp:extent cx="%d" cy="%d"/><wp:wrapNone/><wp:docPr id="1" name="page"/>'
            '<a:graphic xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture">'
            '<pic:pic xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:nvPicPr><pic:cNvPr id="0" name="page.png"/><pic:cNvPicPr/></pic:nvPicPr>'
            '<pic:blipFill><a:blip r:embed="rId9"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill>'
            '<pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm><a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic>'
            '</a:graphicData></a:graphic></wp:anchor></w:drawing></w:r></w:p>' % (emu(W), emu(H), emu(W), emu(H)))
        body.append(drawing)
    for it, text in zip(items, texts):
        if not text.strip():
            continue
        half_pt = max(2, int(round(it["size_px"] * k * 0.75 * 2)))
        line = max(tw(it["line_h"]), tw(it["size_px"]) + 1)
        runs = []
        for i, ln in enumerate(text.strip("\n").split("\n")):
            if i:
                runs.append("<w:r><w:br/></w:r>")
            runs.append('<w:r><w:rPr><w:rFonts w:ascii="Segoe UI" w:hAnsi="Segoe UI" w:cs="Segoe UI" w:eastAsia="Segoe UI"/>%s<w:color w:val="%s"/>'
                        '<w:sz w:val="%d"/><w:szCs w:val="%d"/></w:rPr><w:t xml:space="preserve">%s</w:t></w:r>'
                        % ("<w:b/>" if it.get("bold") else "", _hex(it.get("fg", (0, 0, 0))), half_pt, half_pt, escape(ln)))
        longest = max((len(x) for x in text.split("\n")), default=1)
        need = longest * it["size_px"] * 0.64 + 12                 # wide enough that Word does not wrap a line that fitted before
        width = tw(min(max(it["w"] * 1.12 + 8, need), max(40, W - it["x"] - 2)))
        body.append('<w:p><w:pPr><w:framePr w:w="%d" w:hSpace="0" w:vSpace="0" w:wrap="around" w:vAnchor="page" w:hAnchor="page" w:x="%d" w:y="%d"/>'
                    '<w:spacing w:before="0" w:after="0" w:line="%d" w:lineRule="exact"/><w:ind w:left="0" w:right="0"/></w:pPr>%s</w:p>'
                    % (width, tw(it["x"]), tw(it["y"]), line, "".join(runs)))
    ns = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
          'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing"')
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document %s><w:body>%s<w:p/>'
           '<w:sectPr><w:pgSz w:w="%d" w:h="%d"/><w:pgMar w:top="0" w:right="0" w:bottom="0" w:left="0" w:header="0" w:footer="0" w:gutter="0"/></w:sectPr>'
           '</w:body></w:document>' % (ns, "".join(body), tw(W), tw(H)))
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + ('<Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/image" Target="media/page.png"/>' if media else "")
            + '</Relationships>')
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("word/document.xml", doc)
        z.writestr("word/_rels/document.xml.rels", rels)
        if media:
            z.writestr("word/media/page.png", media)


def save_picture(path, picture, fmt):
    pic = picture.convert("RGB")
    if fmt == "pdf":
        pic.save(path, "PDF", resolution=150.0)
    elif fmt == "jpg":
        pic.save(path, "JPEG", quality=95, subsampling=0)
    else:
        pic.save(path, "PNG")


def default_name(ext):
    return "ScreenTranslator-%s.%s" % (time.strftime("%Y-%m-%d_%H-%M-%S"), ext)


# ---------------------------------------------------------------- window
class EditorWindow:
    """items/blocks/texts are parallel lists (one per paragraph); render(texts) -> PIL picture of the page with those texts;
    plate() -> the page without its text; clipboard_image(img) puts a picture into the clipboard."""

    def __init__(self, tk, root, ui_lang, items, texts, size, render, plate, clipboard_image=None, on_toast=None):
        from tkinter import ttk
        from PIL import ImageTk
        self.tk, self.ttk, self.ImageTk = tk, ttk, ImageTk
        self.L = label(ui_lang)
        self.items, self.size, self.render, self.plate = items, size, render, plate
        self.clipboard_image, self.toast = clipboard_image, on_toast
        self.n = len(items)
        self.last_path = None
        self._after = None
        self._photo = None
        win = self.win = tk.Toplevel(root)
        win.title(self.L["title"])
        sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
        w, h = min(1280, sw - 80), min(780, sh - 100)
        win.geometry("%dx%d+%d+%d" % (w, h, (sw - w) // 2, max(0, (sh - h) // 3)))
        win.minsize(760, 480)
        bar = ttk.Frame(win)
        bar.pack(side="top", fill="x", padx=8, pady=(8, 2))
        for key, cmd in (("copy", self.copy_all), ("paste", self.paste), ("undo", self.undo), ("preview", self.refresh)):
            ttk.Button(bar, text=self.L[key], command=cmd).pack(side="left", padx=2)
        self.msg = tk.StringVar(value=self.L["hint"])
        bar2 = ttk.Frame(win)
        bar2.pack(side="top", fill="x", padx=8, pady=2)
        ttk.Label(bar2, text=self.L["saveas"] + ":").pack(side="left", padx=(0, 4))
        for key in ("txt", "docx", "pdf", "jpg", "png"):
            ttk.Button(bar2, text=self.L[key], command=lambda k=key: self.save(k)).pack(side="left", padx=2)
        mb = ttk.Menubutton(bar2, text=self.L["send"])
        menu = tk.Menu(mb, tearoff=0)
        menu.add_command(label=self.L["mail"], command=self.mail)
        menu.add_command(label=self.L["img"], command=self.image_to_clip)
        menu.add_command(label=self.L["folder"], command=self.show_folder)
        mb["menu"] = menu
        mb.pack(side="left", padx=8)
        tk.Label(win, textvariable=self.msg, anchor="w", justify="left", wraplength=1100, fg="#444").pack(side="bottom", fill="x", padx=10, pady=4)
        paned = ttk.PanedWindow(win, orient="horizontal")
        paned.pack(fill="both", expand=True, padx=8, pady=4)
        left = ttk.Frame(paned)
        right = ttk.Frame(paned)
        paned.add(left, weight=3)
        paned.add(right, weight=2)
        self.canvas = tk.Canvas(left, bg="#2b2b2b", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.draw_preview())
        self.text = tk.Text(right, wrap="word", undo=True, font=("Segoe UI", 11), padx=8, pady=6)
        sb = ttk.Scrollbar(right, command=self.text.yview)
        self.text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.text.pack(side="left", fill="both", expand=True)
        self.text.insert("1.0", texts_to_editor(texts))
        self.text.edit_reset()
        self.text.bind("<<Modified>>", self._modified)
        self.text.edit_modified(False)
        self.current = list(texts)
        self.picture = render(texts)
        win.bind("<Escape>", lambda e: win.destroy())
        win.after(60, self.draw_preview)
        win.lift()
        win.focus_force()

    # --- text
    def texts(self):
        return editor_to_texts(self.text.get("1.0", "end-1c"), self.n)

    def _modified(self, _e=None):
        if not self.text.edit_modified():
            return
        self.text.edit_modified(False)
        if self._after:
            self.win.after_cancel(self._after)
        self._after = self.win.after(700, self.refresh)

    def refresh(self):
        self._after = None
        self.current = self.texts()
        try:
            self.picture = self.render(self.current)
        except Exception as exc:  # noqa: BLE001
            self.msg.set(self.L["fail"] % exc)
            return
        self.draw_preview()

    def draw_preview(self):
        c = self.canvas
        cw, ch = max(50, c.winfo_width()), max(50, c.winfo_height())
        pic = self.picture
        k = min(cw / pic.width, ch / pic.height, 1.0)
        view = pic.resize((max(1, int(pic.width * k)), max(1, int(pic.height * k))))
        self._photo = self.ImageTk.PhotoImage(view)
        c.delete("all")
        c.create_image(cw // 2, ch // 2, image=self._photo, anchor="center")

    def copy_all(self):
        self.win.clipboard_clear()
        self.win.clipboard_append(build_txt(self.texts()))
        self.msg.set(self.L["copied"])

    def paste(self):
        try:
            self.text.insert("insert", self.win.clipboard_get())
        except Exception:
            pass

    def undo(self):
        try:
            self.text.edit_undo()
        except Exception:
            pass

    # --- saving
    def save(self, kind):
        from tkinter import filedialog
        names = {"txt": ("Text", "*.txt"), "docx": ("Word", "*.docx"), "pdf": ("PDF", "*.pdf"), "jpg": ("JPEG", "*.jpg"), "png": ("PNG", "*.png")}
        path = filedialog.asksaveasfilename(parent=self.win, defaultextension="." + kind, initialfile=default_name(kind),
                                            filetypes=[names[kind], ("*", "*.*")])
        if not path:
            return
        try:
            self.write(path, kind)
        except Exception as exc:  # noqa: BLE001
            self.msg.set(self.L["fail"] % exc)
            return
        self.last_path = path
        self.msg.set(self.L["saved"] % path)

    def write(self, path, kind):
        texts = self.texts()
        if kind == "txt":
            with open(path, "w", encoding="utf-8-sig") as f:
                f.write(build_txt(texts))
        elif kind == "docx":
            build_docx(path, self.items, texts, self.size, self.plate())
        else:
            save_picture(path, self.render(texts), kind)

    # --- sending
    def mail(self):
        import urllib.parse
        import webbrowser
        body = build_txt(self.texts())
        webbrowser.open("mailto:?subject=%s&body=%s" % (urllib.parse.quote("ScreenTranslator"), urllib.parse.quote(body[:1800])))

    def image_to_clip(self):
        ok = False
        try:
            ok = bool(self.clipboard_image and self.clipboard_image(self.render(self.texts())))
        except Exception:
            ok = False
        self.msg.set(self.L["copied"] if ok else self.L["fail"] % "clipboard")

    def show_folder(self):
        import subprocess
        import tempfile
        path = self.last_path
        if not path or not os.path.exists(path):
            path = os.path.join(tempfile.gettempdir(), default_name("docx"))
            try:
                self.write(path, "docx")
            except Exception as exc:  # noqa: BLE001
                self.msg.set(self.L["fail"] % exc)
                return
            self.last_path = path
        try:
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
        except Exception as exc:  # noqa: BLE001
            self.msg.set(self.L["fail"] % exc)
