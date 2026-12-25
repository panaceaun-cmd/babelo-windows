"""Оформление окна: стили в оттенках баннера Subtitle Voice, тёмный режим, яркие кнопки и закладки."""
from tkinter import ttk

# Стили: head - цвет шапки, accent - заголовки/выбранная закладка, light - фон окна (светлая тема)
STYLES = {
    "banner": {"name": "Баннер (жёлтый и синий)", "head": "#fed405", "accent": "#1747b8", "light": "#fff7d1", "tab": "#ffe98a", "line": "#e0b800"},
    "ocean":  {"name": "Океан (голубой)", "head": "#8fc7ff", "accent": "#1747b8", "light": "#e6f2fd", "tab": "#c4dcf5", "line": "#7aa7d6"},
    "forest": {"name": "Лес (зелёный)", "head": "#8fe0b0", "accent": "#0f7a47", "light": "#e7f6ec", "tab": "#c3e8d1", "line": "#6fb98a"},
    "violet": {"name": "Фиалка (фиолетовый)", "head": "#c9b0ff", "accent": "#5532a8", "light": "#f0eafc", "tab": "#ddd0f7", "line": "#a58ee0"},
    "sunset": {"name": "Закат (оранжевый)", "head": "#ffb066", "accent": "#b34a00", "light": "#fff0e2", "tab": "#ffd9b5", "line": "#e09a55"},
}
DEFAULT_STYLE = "banner"

P = {}                 # текущая палитра (заполняется в apply)
BG = NAVY = GOLD = RED_BAR = ""

COLORS = {
    "Green": ("#1fa463", "#3fc582", "#14774a"),
    "Orange": ("#f07814", "#ff9a40", "#b85a08"),
    "Purple": ("#7a4fe0", "#9a76f0", "#5532a8"),
    "Red": ("#d62839", "#f0505d", "#9c1220"),
    "Navy": ("#14288c", "#2f4cc4", "#0b1858"),
    "Blue": ("#2b6cff", "#5a90ff", "#1a47b3"),
    "Soft": ("#cfe3f7", "#ffffff", "#7fa9d6"),          # светлые скруглённые кнопки, как «Прогноз погоды» в Super Planner Calendar
    "TabOn": ("#ffd21f", "#ffee7a", "#c79a00"),         # выбранная закладка
    "TabOff": ("#cfe3f7", "#f4f9ff", "#7fa9d6"),        # остальные закладки
}


def palette(style, dark):
    s = STYLES.get(style, STYLES[DEFAULT_STYLE])
    if not dark:
        return {"bg": s["light"], "fg": "#14213d", "heading": s["accent"], "head": s["head"], "head_fg": "#0b2a6f",
                "head_fg2": "#7a1a00", "head_hint": "#3a3a3a", "border": s["accent"], "tab": s["tab"], "tab_fg": "#2a3350",
                "sel": s["accent"], "sel_fg": "#ffffff", "input": "#ffffff", "input_fg": "#111111", "line": s["line"],
                "trough": s["tab"], "check_off": "#ffffff", "check_on": s["accent"], "select": "#cfe0ff"}
    return {"bg": "#1b1f2e", "fg": "#eef1fa", "heading": s["head"], "head": "#12162a", "head_fg": "#ffe066",
            "head_fg2": "#9fd0ff", "head_hint": "#c9cfe3", "border": s["head"], "tab": "#2b3150", "tab_fg": "#dfe5f7",
            "sel": s["head"], "sel_fg": "#101010", "input": "#2a3047", "input_fg": "#f3f5fb", "line": "#444c70",
            "trough": "#3a4266", "check_off": "#2a3047", "check_on": "#3d7bff", "select": "#3a4a86"}


def _indicators(root, st):
    """Галочки: выключено - пустая белая клетка, включено - синяя клетка с белой галочкой (чтобы состояние было видно сразу)."""
    import tkinter as tk
    size = 20

    def make(on):
        img = tk.PhotoImage(master=root, width=size, height=size)
        border, fill = P["heading"], (P["check_on"] if on else P["check_off"])
        img.put(border, to=(1, 1, size - 1, size - 1))
        img.put(fill, to=(3, 3, size - 3, size - 3))
        if on:       # белая галочка
            pts = [(5, 10), (6, 11), (7, 12), (8, 13), (9, 14), (10, 13), (11, 12), (12, 11), (13, 10), (14, 9), (15, 8)]
            for x, y in pts:
                img.put("#ffffff", to=(x, y, x + 2, y + 3))
        return img

    root._ind = (make(False), make(True))
    off, on = root._ind
    try:
        st.element_create("Check.indicator", "image", off, ("selected", on))
        st.layout("TCheckbutton", [("Checkbutton.padding", {"sticky": "nswe", "children": [
            ("Check.indicator", {"side": "left", "sticky": ""}),
            ("Checkbutton.focus", {"side": "left", "sticky": "w", "children": [("Checkbutton.label", {"sticky": "nswe"})]})]})])
    except Exception:
        pass


# ---------- закруглённые кнопки и закладки (картинки, как в Video Translation и Super Planner Calendar) ----------
def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def pill_pil(base, light, dark_, state="normal", w=64, h=36):
    """Кнопка-«таблетка»: градиент, тёмная кромка, блик. state: normal / active / pressed / disabled."""
    from PIL import Image, ImageDraw, ImageChops
    S = 4
    b, l, d = _hex(base), _hex(light), _hex(dark_)
    if state == "disabled":
        top, bot, edge = (200, 208, 220), (170, 180, 194), (140, 150, 165)
    elif state == "active":
        top, bot, edge = _mix(l, (255, 255, 255), 0.25), l, d
    elif state == "pressed":
        top, bot, edge = d, _mix(b, d, 0.5), d
    else:
        top, bot, edge = l, b, d
    W, H = w * S, h * S
    R = int(H * 0.36)                                  # скруглённый прямоугольник, как кнопки Super Planner Calendar (не полная «таблетка»)
    g = Image.new("RGB", (1, H))
    for y in range(H):
        g.putpixel((0, y), _mix(top, bot, y / (H - 1)))
    g = g.resize((W, H))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H - 1], radius=R, fill=255)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.paste(g, (0, 0), mask)
    dr = ImageDraw.Draw(img)
    dr.rounded_rectangle([0, 0, W - 1, H - 1], radius=R, outline=edge + (255,), width=S + 2)          # тёмная кромка
    if state != "disabled":
        dr.rounded_rectangle([S * 3, S * 3, W - 1 - S * 3, H - 1 - S * 3], radius=max(2, R - S * 3), outline=(255, 255, 255, 150 if state != "pressed" else 70), width=S)   # светлая внутренняя линия
    if state != "pressed":
        gl = Image.new("L", (W, H), 0)
        ImageDraw.Draw(gl).rounded_rectangle([S * 5, S * 4, W - S * 5, int(H * 0.50)], radius=max(2, R - S * 4), fill=95)   # блик в верхней половине
        gl = ImageChops.multiply(gl, mask)
        img.alpha_composite(Image.merge("RGBA", (Image.new("L", (W, H), 255),) * 3 + (gl,)))
    return img.resize((w, h), Image.LANCZOS)


def ind_pil(kind, on, size=22):
    """Скруглённые переключатели: радиокнопка — круг, галочка — квадрат со скруглёнными углами."""
    from PIL import Image, ImageDraw
    S = 6
    W = size * S
    img = Image.new("RGBA", (W, W), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    border, fill = _hex(P["heading"]), _hex(P["check_on"] if on else P["check_off"])
    box = [S, S, W - S - 1, W - S - 1]
    if kind == "radio":
        d.ellipse(box, fill=border + (255,))
        d.ellipse([S * 3, S * 3, W - S * 3 - 1, W - S * 3 - 1], fill=fill + (255,))
        if on:
            d.ellipse([W // 2 - S * 3, W // 2 - S * 3, W // 2 + S * 3, W // 2 + S * 3], fill=(255, 255, 255, 255))
    else:
        d.rounded_rectangle(box, radius=S * 5, fill=border + (255,))
        d.rounded_rectangle([S * 3, S * 3, W - S * 3 - 1, W - S * 3 - 1], radius=S * 3, fill=fill + (255,))
        if on:
            d.line([(W * 0.28, W * 0.52), (W * 0.45, W * 0.68), (W * 0.73, W * 0.33)], fill=(255, 255, 255, 255), width=S * 3, joint="curve")
    return img.resize((size, size), Image.LANCZOS)


def tab_pil(top_col, bot_col, edge_col, w=60, h=40, r=16):
    """Закладка со скруглёнными верхними углами (выбранная — жёлтая, остальные — светлые)."""
    from PIL import Image, ImageDraw
    S = 4
    W, H = w * S, h * S
    t, b = _hex(top_col), _hex(bot_col)
    g = Image.new("RGB", (1, H))
    for y in range(H):
        g.putpixel((0, y), _mix(t, b, y / (H - 1)))
    g = g.resize((W, H))
    mask = Image.new("L", (W, H), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, H + r * S], radius=r * S, fill=255)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.paste(g, (0, 0), mask)
    ImageDraw.Draw(img).rounded_rectangle([0, 0, W - 1, H + r * S], radius=r * S, outline=_hex(edge_col) + (255,), width=S + 2)
    return img.resize((w, h), Image.LANCZOS)


_GEN = [0]


def _round_widgets(root, st, dark):
    """Подключает картинки к стилям ttk: все кнопки — таблетки, закладки — со скруглёнными углами."""
    from PIL import ImageTk
    _GEN[0] += 1                                          # новое имя элемента при каждой смене стиля (ttk не даёт пересоздать)
    g = _GEN[0]
    keep = []
    names = {"TButton": COLORS["Soft"]}
    for n, v in COLORS.items():
        names[n + ".TButton"] = v
    for name, (b, l, d) in names.items():
        el = "Pill%d.%s" % (g, name)
        ims = {k: ImageTk.PhotoImage(pill_pil(b, l, d, k), master=root) for k in ("normal", "active", "pressed", "disabled")}
        keep.append(ims)
        try:
            st.element_create(el, "image", ims["normal"], ("disabled", ims["disabled"]), ("pressed", ims["pressed"]),
                              ("active", ims["active"]), border=(18, 17, 18, 17), sticky="nswe")
        except Exception:
            continue
        st.layout(name, [(el, {"sticky": "nswe", "children": [("Button.padding", {"sticky": "nswe", "children": [
            ("Button.label", {"sticky": "nswe"})]})]})])
        st.configure(name, padding=(22, 14), anchor="center", foreground="white", font=("Segoe UI", 12, "bold"))
    for nm_ in ("TButton", "Soft.TButton", "TabOn.TButton", "TabOff.TButton"):       # светлые кнопки и закладки — тёмный текст
        st.configure(nm_, foreground="#14213d")
    st.configure("TabOn.TButton", padding=(10, 18), font=("Segoe UI", 14, "bold"))
    st.configure("TabOff.TButton", padding=(10, 18), font=("Segoe UI", 14, "bold"))
    sel_top, sel_bot = ("#ffe45c", "#ffc800") if not dark else (P["sel"], P["sel"])
    if not dark:
        sel_top, sel_bot = _mix(_hex(P["head"]), (255, 255, 255), 0.35), P["head"]
        sel_top = "#%02x%02x%02x" % sel_top
    tabs = {"n": tab_pil(*(("#e9f2fb", "#b9cde3", "#8fb4dd") if not dark else (P["tab"], P["tab"], P["line"]))),
            "a": tab_pil(*(("#f4f9ff", "#cfe0f3", "#6fa3dc") if not dark else (P["select"], P["select"], P["line"]))),
            "s": tab_pil(sel_top, sel_bot, "#e0a000" if not dark else P["border"])}
    timgs = {k: ImageTk.PhotoImage(v, master=root) for k, v in tabs.items()}
    keep.append(timgs)
    try:
        st.element_create("RTab%d" % g, "image", timgs["n"], ("selected", timgs["s"]), ("active", timgs["a"]),
                          border=(16, 16, 16, 2), sticky="nswe")
        st.layout("TNotebook.Tab", [("RTab%d" % g, {"sticky": "nswe", "children": [("Notebook.padding", {"side": "top", "sticky": "nswe", "children": [
            ("Notebook.label", {"side": "top", "sticky": ""})]})]})])
        st.configure("TNotebook.Tab", padding=(20, 12), font=("Segoe UI", 12, "bold"), foreground=P["tab_fg"])
        st.map("TNotebook.Tab", foreground=[("selected", "#14213d" if not dark else P["sel_fg"])],
               expand=[("selected", (0, 2, 0, 0))])
    except Exception:
        pass
    try:                                               # круглые радиокнопки и скруглённые галочки
        for kind, widget, el_name, layout_name in (("radio", "TRadiobutton", "Radio", "Radiobutton"), ("check", "TCheckbutton", "Check", "Checkbutton")):
            off, on = (ImageTk.PhotoImage(ind_pil(kind, False), master=root), ImageTk.PhotoImage(ind_pil(kind, True), master=root))
            keep.append((off, on))
            el = "R%s%d" % (el_name, g)
            st.element_create(el, "image", off, ("selected", on))
            st.layout(widget, [(layout_name + ".padding", {"sticky": "nswe", "children": [
                (el, {"side": "left", "sticky": ""}),
                (layout_name + ".focus", {"side": "left", "sticky": "w", "children": [(layout_name + ".label", {"sticky": "nswe"})]})]})])
    except Exception:
        pass
    root._round_imgs = keep


def apply(root, style=DEFAULT_STYLE, dark=False):
    global BG, NAVY, GOLD, RED_BAR
    P.clear()
    P.update(palette(style, dark))
    P["dark"] = dark
    BG, NAVY, GOLD, RED_BAR = P["bg"], P["heading"], P["head"], P["head"]
    try:
        from sv import icons
        icons.install()
    except Exception:
        pass
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except Exception:
        pass
    bg, fg = P["bg"], P["fg"]
    root.configure(bg=bg)
    st.configure(".", background=bg, foreground=fg, font=("Segoe UI", 10))
    for w in ("TFrame", "TLabel", "TRadiobutton", "TScale"):
        st.configure(w, background=bg, foreground=fg)
    st.configure("TCheckbutton", background=bg, foreground=fg, font=("Segoe UI", 10, "bold"))
    st.configure("TLabelframe", background=bg, bordercolor=P["line"], borderwidth=2, relief="groove")
    st.configure("TLabelframe.Label", background=bg, foreground=P["heading"], font=("Segoe UI", 11, "bold"))
    st.configure("Horizontal.TScale", background=bg, troughcolor=P["trough"])
    st.configure("TEntry", fieldbackground=P["input"], foreground=P["input_fg"], insertcolor=P["input_fg"])
    st.configure("TCombobox", fieldbackground=P["input"], background=P["tab"], foreground=P["input_fg"],
                 arrowcolor=P["fg"], selectbackground=P["input"], selectforeground=P["input_fg"])
    st.map("TCombobox", fieldbackground=[("readonly", P["input"])], foreground=[("readonly", P["input_fg"])],
           selectbackground=[("readonly", P["input"])], selectforeground=[("readonly", P["input_fg"])])
    root.option_add("*TCombobox*Listbox.background", P["input"])
    root.option_add("*TCombobox*Listbox.foreground", P["input_fg"])
    root.option_add("*TCombobox*Listbox.selectBackground", P["select"])
    root.option_add("*TCombobox*Listbox.selectForeground", P["input_fg"])
    st.configure("Vertical.TScrollbar", background=P["tab"], troughcolor=bg, bordercolor=P["line"], arrowcolor=P["fg"])
    st.configure("Horizontal.TProgressbar", troughcolor=P["trough"], background=P["heading"] if not dark else P["head"])
    _indicators(root, st)

    def button(name, base, light, dark_):
        st.configure(name, background=base, foreground="white", bordercolor=dark_, focuscolor=base,
                     lightcolor=light, darkcolor=dark_, borderwidth=2, relief="raised",
                     font=("Segoe UI", 10, "bold italic"), padding=(10, 7))
        st.map(name, background=[("disabled", "#aab4c2"), ("pressed", dark_), ("active", light)],
               foreground=[("disabled", "#eef2f7")])

    button("TButton", *COLORS["Blue"])
    for n, (b, l, d) in COLORS.items():
        button(f"{n}.TButton", b, l, d)

    st.configure("TNotebook", background=bg, borderwidth=0, tabmargins=(4, 6, 4, 0))
    st.configure("TNotebook.Tab", background=P["tab"], foreground=P["tab_fg"], bordercolor=P["line"],
                 padding=(10, 8), font=("Segoe UI", 10, "bold"))
    st.map("TNotebook.Tab", background=[("selected", P["sel"]), ("active", P["select"])],
           foreground=[("selected", P["sel_fg"])], bordercolor=[("selected", P["border"])],
           expand=[("selected", (0, 3, 0, 0))])
    try:
        _round_widgets(root, st, dark)
    except Exception:                                    # нет Pillow или сбой картинок — остаются обычные кнопки
        pass


def style_tk(widget):
    """Раскрашивает обычные tk-виджеты (журнал, списки) в цвета текущего стиля."""
    try:
        widget.configure(bg=P["input"], fg=P["input_fg"], selectbackground=P["select"], selectforeground=P["input_fg"])
    except Exception:
        pass
