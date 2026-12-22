"""Общий словарь для всех направлений: слова «не переводить» и свои замены.

Файл %LOCALAPPDATA%\\Babelo\\glossary.txt, по одной строке:
    Super Panacea            — оставить как есть
    Taxi = такси             — после перевода всегда писать так
Строки с # — комментарии."""
import os
import re

HEAD = ("# Словарь переводчика (общий для всех программ).\n"
        "# Одна строка — одно правило. Строки с # игнорируются.\n"
        "#   Имя Бренд          -> слово не переводится, остаётся как есть\n"
        "#   Taxi = такси       -> слово всегда будет переведено именно так\n"
        "# Сохраните файл и закройте блокнот — правила начнут работать сразу.\n\n")


def path():
    d = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Babelo")
    os.makedirs(d, exist_ok=True)
    return os.path.join(d, "glossary.txt")


def ensure():
    p = path()
    if not os.path.exists(p):
        with open(p, "w", encoding="utf-8-sig") as f:
            f.write(HEAD)
    return p


_cache = [None, None]


def rules():
    """[(term, forced_translation_or_None)] — перечитывается при изменении файла."""
    p = path()
    try:
        m = os.path.getmtime(p)
    except OSError:
        return []
    if _cache[0] != m:
        out = []
        try:
            for ln in open(p, encoding="utf-8-sig").read().splitlines():
                ln = ln.strip()
                if not ln or ln.startswith("#"):
                    continue
                if "=" in ln:
                    a, b = ln.split("=", 1)
                    if a.strip():
                        out.append((a.strip(), b.strip() or None))
                else:
                    out.append((ln, None))
        except OSError:
            pass
        out.sort(key=lambda r: -len(r[0]))
        _cache[0], _cache[1] = m, out
    return _cache[1] or []


def protect(text):
    """Прячет термины за метками, чтобы переводчик их не тронул. -> (text, {метка: итоговый_текст})"""
    found = {}
    for i, (term, forced) in enumerate(rules()):
        pat = re.compile(r"(?<!\w)" + re.escape(term) + r"(?!\w)", re.IGNORECASE)
        tag = "QZ%dX" % (900 + i)

        def sub(m, tag=tag, term=term, forced=forced):
            found[tag] = forced if forced else m.group(0)
            return tag
        text = pat.sub(sub, text)
    return text, found


def restore(text, found):
    for tag, val in found.items():
        text = re.sub(re.escape(tag), lambda _m, v=val: v, text, flags=re.IGNORECASE)
    return text
