"""Перевод файлов целиком с сохранением оформления: Word (.docx), PowerPoint (.pptx), Excel (.xlsx), субтитры (.srt/.vtt),
текст (.txt/.md/.csv) и PDF (текст страниц -> новый .docx).

Word/PowerPoint/Excel правятся на уровне XML: меняется только текст абзацев, а шрифты, таблицы, картинки, колонтитулы,
стили и формулы остаются как были. Внутри абзаца с несколькими кусками форматирования весь перевод ложится в первый кусок."""
import os
import re
import zipfile
from html import unescape
from xml.sax.saxutils import escape

EXTS = (".docx", ".pptx", ".xlsx", ".srt", ".vtt", ".txt", ".md", ".csv", ".pdf")
HAS_LETTERS = re.compile(r"[^\W\d_]", re.UNICODE)


class Translator:
    """Обёртка: кэш повторов, счётчик для полосы прогресса, словарь задан самим переводчиком."""

    def __init__(self, fn, progress=None):
        self.fn, self.progress, self.cache, self.done = fn, progress, {}, 0
        self.stop = False

    def __call__(self, text):
        key = text.strip()
        if not key or not HAS_LETTERS.search(key):
            return text
        if key not in self.cache:
            if self.stop:
                raise InterruptedError("cancelled")
            lead = text[:len(text) - len(text.lstrip())]
            tail = text[len(text.rstrip()):]
            self.cache[key] = lead + self.fn(key) + tail
            self.done += 1
            if self.progress:
                self.progress(self.done)
        return self.cache[key]


def _paragraphs(xml, p_tag, t_tag, tr):
    """Заменяет текст каждого абзаца <p_tag> (куски <t_tag>) переводом."""
    p_re = re.compile(r"<%s(?: [^>]*)?>(.*?)</%s>" % (p_tag, p_tag), re.S)
    t_re = re.compile(r"<%s(?: [^>]*)?>(.*?)</%s>" % (t_tag, t_tag), re.S)

    def fix_p(m):
        inner = m.group(1)
        pieces = list(t_re.finditer(inner))
        if not pieces:
            return m.group(0)
        text = "".join(unescape(p.group(1)) for p in pieces)
        if not HAS_LETTERS.search(text):
            return m.group(0)
        new = escape(tr(text))
        first = [True]

        def fix_t(tm):
            if first[0]:
                first[0] = False
                return '<%s xml:space="preserve">%s</%s>' % (t_tag, new, t_tag)
            return "<%s></%s>" % (t_tag, t_tag)

        inner2 = t_re.sub(fix_t, inner)
        return m.group(0)[:m.start(1) - m.start(0)] + inner2 + m.group(0)[m.end(1) - m.start(0):]

    return p_re.sub(fix_p, xml)


def _zip_translate(src, dst, rules, tr):
    with zipfile.ZipFile(src) as zi, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in zi.infolist():
            data = zi.read(item.filename)
            for pattern, p_tag, t_tag in rules:
                if re.fullmatch(pattern, item.filename):
                    xml = data.decode("utf-8")
                    data = _paragraphs(xml, p_tag, t_tag, tr).encode("utf-8")
                    break
            zo.writestr(item, data)


def count_units(src):
    """Грубая оценка числа кусков текста — для полосы прогресса."""
    ext = os.path.splitext(src)[1].lower()
    try:
        if ext in (".docx", ".pptx", ".xlsx"):
            n = 0
            with zipfile.ZipFile(src) as z:
                for name in z.namelist():
                    if name.endswith(".xml"):
                        n += len(re.findall(r"<(?:w:t|a:t|t)[ >]", z.read(name).decode("utf-8", "ignore")))
            return max(1, n)
        with open(src, encoding="utf-8", errors="ignore") as f:
            return max(1, sum(1 for ln in f if ln.strip()))
    except Exception:
        return 100


def translate_file(src, dst, tr):
    """Переводит файл src в dst функцией tr(str)->str (обычно Translator). Возвращает путь результата."""
    ext = os.path.splitext(src)[1].lower()
    if ext == ".docx":
        _zip_translate(src, dst, [(r"word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml", "w:p", "w:t")], tr)
    elif ext == ".pptx":
        _zip_translate(src, dst, [(r"ppt/(slides|notesSlides)/[^/]+\.xml", "a:p", "a:t"),
                                  (r"ppt/charts/[^/]+\.xml", "a:p", "a:t")], tr)
    elif ext == ".xlsx":
        _zip_translate(src, dst, [(r"xl/sharedStrings\.xml", "si", "t")], tr)
    elif ext in (".srt", ".vtt"):
        out = []
        with open(src, encoding="utf-8-sig", errors="replace") as f:
            for ln in f.read().splitlines():
                bare = ln.strip()
                keep = (not bare or bare.isdigit() or "-->" in bare or bare.upper().startswith("WEBVTT"))
                out.append(ln if keep else tr(ln))
        with open(dst, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(out) + "\n")
    elif ext in (".txt", ".md", ".csv"):
        with open(src, encoding="utf-8-sig", errors="replace") as f:
            lines = f.read().splitlines()
        with open(dst, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(tr(ln) if ln.strip() else ln for ln in lines) + "\n")
    elif ext == ".pdf":
        dst = os.path.splitext(dst)[0] + ".docx"
        _pdf_to_docx(src, dst, tr)
    else:
        raise ValueError("Формат %s не поддерживается" % ext)
    return dst


def _pdf_to_docx(src, dst, tr):
    from pypdf import PdfReader
    paras = []
    for page in PdfReader(src).pages:
        text = page.extract_text() or ""
        for block in re.split(r"\n\s*\n", text):
            block = " ".join(block.split())
            if block:
                paras.append(tr(block))
        paras.append(None)                                        # разрыв страницы
    body = []
    for p in paras:
        if p is None:
            body.append('<w:p><w:r><w:br w:type="page"/></w:r></w:p>')
        else:
            body.append('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % escape(p))
    doc = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           '<w:body>%s</w:body></w:document>' % "".join(body))
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
    with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", doc)


def guess_language(sample, langs):
    """Код языка из словаря langs по образцу текста; None — не удалось."""
    sample = sample[:4000]
    try:
        import langdetect
        langdetect.DetectorFactory.seed = 0
        code = langdetect.detect(sample)
    except Exception:
        return None
    code = {"zh-cn": "zh", "zh-tw": "zh", "he": "iw"}.get(code, code)
    return code if code in langs else None


def sample_text(src):
    ext = os.path.splitext(src)[1].lower()
    grabbed = []

    class _Grab:
        def __call__(self, t):
            if sum(map(len, grabbed)) < 4000:
                grabbed.append(t)
            return t
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            return " ".join((p.extract_text() or "") for p in PdfReader(src).pages[:3])
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            translate_file(src, os.path.join(d, "x" + ext), _Grab())
    except Exception:
        pass
    return " ".join(grabbed)
