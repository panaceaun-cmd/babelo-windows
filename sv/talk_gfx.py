"""Объёмная графика для Talking Translator: глянцевые круглые кнопки с цветными значками и кнопки-«таблетки» (как на Android)."""
import os

from PIL import Image, ImageDraw, ImageFilter, ImageFont

_FONT_CACHE = {}


def _hex(c):
    if not isinstance(c, str):
        return tuple(c)
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def mix(a, b, t):
    pa, pb = _hex(a) if isinstance(a, str) else a, _hex(b) if isinstance(b, str) else b
    return tuple(int(x + (y - x) * t) for x, y in zip(pa, pb))


def _emoji_font(size):
    key = size
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    f = None
    for p in (os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "seguiemj.ttf"),
              "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"):
        try:
            if os.path.exists(p):
                f = ImageFont.truetype(p, size if "seguiemj" in p else 109)
                f._native = "seguiemj" in p
                break
        except Exception:
            f = None
    _FONT_CACHE[key] = f
    return f


def _glyph(d, text, size):
    """Цветной значок (эмодзи) в виде RGBA-картинки size×size; None, если шрифта нет."""
    f = _emoji_font(size)
    if f is None or not text:
        return None
    try:
        tmp = Image.new("RGBA", (size * 2, size * 2), (0, 0, 0, 0))
        ImageDraw.Draw(tmp).text((size // 2, size // 2), text, font=f, embedded_color=True)
        box = tmp.getbbox()
        if not box:
            return None
        g = tmp.crop(box)
        k = size / max(g.size)
        return g.resize((max(1, int(g.width * k)), max(1, int(g.height * k))), Image.LANCZOS)
    except Exception:
        return None


def _vgrad(w, h, top, bottom):
    g = Image.new("RGBA", (w, h))
    px = g.load()
    for y in range(h):
        c = mix(top, bottom, y / max(1, h - 1)) + (255,)
        for x in range(w):
            px[x, y] = c
    return g


def circle(d, base, glyph="", ring=None, glow=None, ss=3):
    """Глянцевая круглая кнопка диаметром d (с тенью, бликом и цветным значком)."""
    S = d * ss
    pad = int(S * 0.08)
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    sh = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(sh).ellipse([pad + S * 0.02, pad + S * 0.07, S - pad, S - pad + S * 0.05], fill=(0, 0, 0, 150))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(S * 0.035)))
    if glow:                                                     # свечение (кнопка активна)
        gl = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        ImageDraw.Draw(gl).ellipse([pad * 0.2, pad * 0.2, S - pad * 0.2, S - pad * 0.2], fill=_hex(glow) + (150,))
        img = Image.alpha_composite(img, gl.filter(ImageFilter.GaussianBlur(S * 0.05)))
    box = [pad, pad, S - pad - S * 0.02, S - pad - S * 0.02]
    bw, bh = int(box[2] - box[0]), int(box[3] - box[1])
    body = _vgrad(bw, bh, mix(base, "#ffffff", 0.35), mix(base, "#000000", 0.35))
    m = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(m).ellipse([0, 0, bw - 1, bh - 1], fill=255)
    img.paste(body, (int(box[0]), int(box[1])), m)
    dr = ImageDraw.Draw(img)
    dr.ellipse([box[0], box[1], box[2], box[3]], outline=_hex(ring or mix(base, "#ffffff", 0.5)) + (255,), width=max(2, int(S * 0.025)))
    hl = Image.new("RGBA", (S, S), (0, 0, 0, 0))                # блик сверху
    ImageDraw.Draw(hl).ellipse([S * 0.2, S * 0.1, S * 0.8, S * 0.5], fill=(255, 255, 255, 90))
    img = Image.alpha_composite(img, hl.filter(ImageFilter.GaussianBlur(S * 0.02)))
    g = _glyph(d, glyph, int(S * 0.5))
    if g is not None:
        img.alpha_composite(g, ((S - g.width) // 2, (S - g.height) // 2 - int(S * 0.01)))
    return img.resize((d, d), Image.LANCZOS)


def pill(w, h, base, hover=False, ss=3):
    """Глянцевая кнопка-«таблетка» w×h: градиент, блик, обводка и мягкая тень."""
    W, H = w * ss, h * ss
    base = mix(base, "#ffffff", 0.18) if hover else base
    pad = int(H * 0.08)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + H * 0.06, W - pad, H - pad + H * 0.04], radius=H // 2, fill=(0, 0, 0, 140))
    img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(H * 0.05)))
    bw, bh = W - 2 * pad, int(H - 2 * pad - H * 0.04)
    body = _vgrad(bw, bh, mix(base, "#ffffff", 0.24), mix(base, "#000000", 0.10))   # ярче: меньше затемнения внизу
    m = Image.new("L", (bw, bh), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, bw - 1, bh - 1], radius=bh // 2, fill=255)
    img.paste(body, (pad, pad), m)
    hl = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(hl).rounded_rectangle([pad + bh * 0.25, pad + bh * 0.06, W - pad - bh * 0.25, pad + bh * 0.5], radius=bh // 4, fill=(255, 255, 255, 80))
    img = Image.alpha_composite(img, hl.filter(ImageFilter.GaussianBlur(H * 0.012)))
    ImageDraw.Draw(img).rounded_rectangle([pad, pad, W - pad, pad + bh], radius=bh // 2, outline=mix(base, "#000000", 0.38) + (255,), width=max(2, int(H * 0.02)))
    return img.resize((w, h), Image.LANCZOS)
