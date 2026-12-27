        def work():                                          # слова нет в выравнивании: переводим слово обратно
            try:
                w = HUB.reverse_word(tw, sub["to"], sub["frm"])
            except Exception:
                w = ""
            if w:
                self.root.after(0, lambda: self._tip(lbl, w))
        threading.Thread(target=work, daemon=True).start()

    def _leave(self, lbl):
        try:
            lbl.config(bg="#ffd400" if lbl is self.k_cur else "black")
        except tk.TclError:
            pass
        if self.cur is lbl:
            self.cur = None
        self._hide_tip()

    def _tip(self, lbl, text):
        if self.cur is not lbl:
            return
        try:
            if self.tip is None:
                t = tk.Toplevel(self.root)
                t.overrideredirect(True)
                t.attributes("-topmost", True)
                t.attributes("-alpha", 0.97)
                t.configure(bg="black")
                self.tip_lbl = tk.Label(t, text="", fg="#ffd400", bg="black", font=("Segoe UI", 22, "bold"), padx=14, pady=6)
                self.tip_lbl.pack()
                t.withdraw()
                t.update_idletasks()
                exstyle(t, True)
                self.tip = t
            self.tip_lbl.config(text=text)
            self.tip.update_idletasks()
            tw, th = self.tip.winfo_reqwidth(), self.tip.winfo_reqheight()
            sw = self.tip.winfo_screenwidth()
            x = min(max(0, lbl.winfo_rootx() + lbl.winfo_width() // 2 - tw // 2), sw - tw)
            y = max(0, self.win.winfo_rooty() - th - 8)
            self.tip.geometry("%dx%d+%d+%d" % (tw, th, x, y))
            self.tip.deiconify()
            self.tip.lift()
        except tk.TclError:
            pass

    def _hide_tip(self):
        if self.tip is not None:
            try:
                self.tip.withdraw()
            except tk.TclError:
                pass

    def hide(self):
        if self.job:
            self.root.after_cancel(self.job)
            self.job = None
        self._kar_stop()
        self.cur = None
        self._hide_tip()
        if self.win is not None:
            self.win.withdraw()

    def flash(self, text, ms=3000):
        self.show(text)
        self.job = self.root.after(ms, self.hide)

def enable_clipboard(w, root):
    """Ctrl+V/C/X/A по КОДУ клавиши (работает и с русской раскладкой), Shift+Insert и меню правой кнопки."""
    def paste(_=None):
        try:
            text = root.clipboard_get()
        except Exception:
            return "break"
        text = " ".join(str(text).split())
        try:
            if w.selection_present():
                w.delete("sel.first", "sel.last")
        except Exception:
            pass
        w.insert("insert", text)
        return "break"

    def copy(_=None, cut=False):
        try:
            if w.selection_present():
                root.clipboard_clear()
                root.clipboard_append(w.selection_get())
                if cut:
                    w.delete("sel.first", "sel.last")
        except Exception:
            pass
        return "break"

    def select_all(_=None):
        w.select_range(0, "end")
        w.icursor("end")
        return "break"

    def on_ctrl(e):
        return {86: paste, 67: copy, 88: lambda: copy(cut=True), 65: select_all}.get(e.keycode, lambda: None)()
    w.bind("<Control-KeyPress>", on_ctrl)
    w.bind("<Shift-Insert>", paste)
    w.bind("<Button-1>", lambda e: w.focus_force(), add="+")
    menu = tk.Menu(w, tearoff=0)
    menu.add_command(label="Вставить", command=paste)
    menu.add_command(label="Копировать", command=copy)
    menu.add_command(label="Вырезать", command=lambda: copy(cut=True))
    menu.add_command(label="Выделить всё", command=select_all)
    w.bind("<Button-3>", lambda e: (w.focus_force(), menu.tk_popup(e.x_root, e.y_root)))

def enable_clipboard_all(parent, root):
    for c in parent.winfo_children():
        try:
            if c.winfo_class() == "TEntry":
                enable_clipboard(c, root)
        except Exception:
            pass
        enable_clipboard_all(c, root)

class SettingsView:
    """Виджеты одного экземпляра панели настроек (главное окно или меню по F10)."""
    dead = False

def restyle(w):
    """Тёмная тема для ttk-виджетов внутри меню."""
    for c in w.winfo_children():
        try:
            k = c.winfo_class()
            if k == "TLabel":
                c.configure(style="D.TLabel")
            elif k == "TFrame":
                c.configure(style="D.TFrame")
            elif k == "TCheckbutton":
                c.configure(style="D.TCheckbutton")
        except Exception:
            pass
        restyle(c)

class Menu:
    """Единое серое меню со всеми настройками: выезжает справа по второму нажатию F10. Заголовок и нижняя кнопка всегда видны,
    середина прокручивается."""
    W = 560
    GREY = "#f0f0f0"

    def __init__(self, app):
        self.app = app
        self.win = None

    @property
    def shown(self):
        return self.win is not None

    def toggle(self):
        self.app.toggle_main()

    def show(self):
        """Правой выезжающей панели больше нет: «меню» — это главное окно настроек (слева), оно показывается поверх всех окон."""
        try:
            self.app.show_main_front()
        except Exception:
            pass

    def show_side_panel_unused(self):
        if self.win is not None:
            return
        G = self.GREY
        w = tk.Toplevel(self.app.root)
        w.overrideredirect(True)
        w.attributes("-topmost", True)
        w.configure(bg=G, highlightbackground="#8a8a8a", highlightthickness=1)
        hdr = tk.Frame(w, bg=G)
        hdr.pack(side="top", fill="x", padx=14, pady=(10, 2))
        tk.Label(hdr, text="Super Translation Panacea — настройки", fg="#111", bg=G, font=("Segoe UI", 12, "bold")).pack(side="left")
        tk.Button(hdr, text="✕", fg="#111", bg=G, bd=0, font=("Segoe UI", 14), activebackground="#d8d8d8",
                  command=self.hide).pack(side="right")
        foot = tk.Frame(w, bg=G)
        foot.pack(side="bottom", fill="x", padx=14, pady=(4, 10))
        tk.Button(foot, text="Полное закрытие программы", command=self.app.full_close, pady=5).pack(fill="x", pady=2)
        outer, inner, canvas = make_scroll(w, bg=G)
        outer.pack(side="top", fill="both", expand=True)
        self.view = self.app.build_settings(inner, False)            # те же настройки, что в главном окне
        w.update_idletasks()
        sw, sh = w.winfo_screenwidth(), w.winfo_screenheight()
        h = sh - 60                                                  # во всю высоту экрана, над панелью задач
        y = 8
        self.win = w
        self._anim(w, sw, sw - self.W, y, h, 0, None)

    def _anim(self, w, x0, x1, y, h, step, done):
        try:
            x = x0 + (x1 - x0) * step // 10
            w.geometry("%dx%d+%d+%d" % (self.W, h, x, y))
            if step < 10:
                w.after(15, lambda: self._anim(w, x0, x1, y, h, step + 1, done))
            elif done:
                done()
        except tk.TclError:
            pass

    def hide(self):
        w = self.win
        if w is None:
            return
        self.win = None
        v = getattr(self, "view", None)
        if v is not None:
            v.dead = True
            try:
                self.app.views.remove(v)
            except ValueError:
                pass
            self.view = None
        try:
            sw = w.winfo_screenwidth()
            geo = w.geometry()
            h = int(geo.split("x")[1].split("+")[0])
            y = int(geo.split("+")[2])
            self._anim(w, sw - self.W, sw, y, h, 0, w.destroy)
        except Exception:
            try:
                w.destroy()
            except Exception:
                pass

# ---------------------------------------------------------------- расширение браузера: файлы и версия
def ext_version(path=None):
    try:
        with open(os.path.join(path or EXT_DIR, "manifest.json"), encoding="utf-8") as f:
            return json.load(f).get("version", "")
    except Exception:
        return ""

def install_extension_files():
    """Кладёт актуальные файлы расширения в %LOCALAPPDATA%\\Babelo\\extension (при установке и обновлении программы)."""
    import shutil
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    for src in (os.path.join(os.environ.get("BABELO_OVERLAY_DIR", ""), "extension"),
                os.path.join(getattr(sys, "_MEIPASS", ""), "extension"), os.path.join(exe_dir, "extension"),
                os.path.join(exe_dir, "_internal", "extension"), os.path.join(os.path.dirname(os.path.abspath(__file__)), "extension")):
        if os.path.exists(os.path.join(src, "manifest.json")):
            if ext_version(src) != ext_version():
                shutil.copytree(src, EXT_DIR, dirs_exist_ok=True)
                log("файлы расширения браузера обновлены: %s (версия %s)" % (EXT_DIR, ext_version()))
            return True
    return False

# ---------------------------------------------------------------- сервер для расширения браузера
class LocalServer:
    """Расширение Chrome/Edge просит у Video Translation перевод (NLLB) с выравниванием слов. Только 127.0.0.1."""
    PORT = 47831

    def __init__(self):
        self.httpd = None

    def translate(self, body):
        src, tgt = body.get("src"), body.get("tgt")
        if src not in LANGS or tgt not in LANGS:
            raise ValueError("язык не поддерживается")
        if not HUB.translator_ready():
            raise RuntimeError("модель перевода ещё не скачана — нажмите «Скачать модели» в Video Translation")
        HUB.load_nllb(int(CFG["threads"]))
        out = []
        for t in body.get("texts", []):
            tr, pairs = HUB.translate_aligned(str(t)[:1500], src, tgt)
            out.append({"tr": tr, "pairs": pairs})
        return {"results": out}

    def start(self):
        import http.server
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/ping":
                    self._send(200, {"ok": True, "build": APP_BUILD, "ext": ext_version(),
                                     "models": os.path.exists(os.path.join(NLLB_DIR, "model.bin"))})
                else:
                    self._send(404, {})

            def do_POST(self):
                try:
                    n = int(self.headers.get("Content-Length", 0))
                    body = json.loads(self.rfile.read(n) or b"{}")
                    if self.path == "/translate":
                        self._send(200, outer.translate(body))
                    elif self.path == "/media/state":
                        cmd = BRIDGE.update(body)
                        self._send(200, {"cmd": cmd, "session": BRIDGE.session, "ext": ext_version(), "pinned": BRIDGE.pinned})
                    elif self.path == "/media/result":
                        BRIDGE.put_result(int(body.get("id", 0)), body.get("data"))
                        self._send(200, {})
                    elif self.path == "/app/launcher":                         # кнопка «Назад» в Subtitle Voice
                        if APP_REF is not None:
                            APP_REF.ui(APP_REF.show_launcher)
                        self._send(200, {"ok": True})
                    elif self.path == "/app/quit":                              # красная кнопка «Полное закрытие» из любой программы
                        if APP_REF is not None:
                            APP_REF.ui(APP_REF.full_close)
                        self._send(200, {"ok": True})
                    elif self.path == "/app/show":
                        if APP_REF is not None:
                            APP_REF.ui(APP_REF.show_main)
                        self._send(200, {"ok": True})
                    elif self.path == "/app/update":                            # кнопка «Обновить» из любой программы: обновляется всё целиком
                        if APP_REF is not None:
                            APP_REF.ui(APP_REF.update_program)
                        self._send(200, {"ok": True})
                    elif self.path == "/app/menu":                              # повторный запуск ярлыка: меню 4 программ
                        if APP_REF is not None:
                            APP_REF.ui(APP_REF.show_launcher_front)
                        self._send(200, {"ok": True})
                    elif self.path == "/translate/plain":                       # общий переводчик NLLB для Subtitle Voice
                        src, tgt = body.get("src"), body.get("tgt")
                        if src not in LANGS or tgt not in LANGS:
                            raise ValueError("язык не поддерживается")
                        if not HUB.translator_ready() or (body.get("local") and not HUB.translator_local()):
                            raise RuntimeError("модель перевода ещё не скачана")
                        HUB.load_nllb(int(CFG["threads"]))
                        self._send(200, {"text": HUB.translate_plain(str(body.get("text", ""))[:3000], src, tgt, local=bool(body.get("local")))})
                    elif self.path == "/translate/status":                       # встроенный переводчик ScreenTranslator: готова ли модель
                        self._send(200, {"ready": HUB.translator_local(), "busy": NLLB_DL["busy"], "pct": NLLB_DL["pct"], "error": NLLB_DL["error"]})
                    elif self.path == "/translate/download":
                        if not NLLB_DL["busy"] and not HUB.translator_local():
                            NLLB_DL.update(busy=True, pct=0, error="")

                            def _dl():
                                try:
                                    HUB.download(CFG.get("whisper", "small"), lambda msg, frac=None: NLLB_DL.update(pct=int((frac or 0) * 100)),
                                                 threading.Event(), whisper=False)
                                except Exception as ex:
                                    NLLB_DL["error"] = str(ex)[:200]
                                finally:
                                    NLLB_DL["busy"] = False
                            threading.Thread(target=_dl, daemon=True).start()
                        self._send(200, {"ok": True})
                    elif self.path == "/reverse":
                        HUB.load_nllb(int(CFG["threads"]))
                        self._send(200, {"word": HUB.reverse_word(str(body.get("word", ""))[:80], body["src"], body["tgt"])})
                    else:
                        self._send(404, {})
                except Exception as e:
                    log("сервер расширения: %s" % e)
                    self._send(500, {"error": str(e)})
        try:
            self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", self.PORT), Handler)
            threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
            log("сервер для расширения браузера: http://127.0.0.1:%d" % self.PORT)
        except Exception as e:
            log("сервер для расширения не запущен: %s" % e)

# ---------------------------------------------------------------- проигрыватель файлов (libmpv)
class Mpv:
    """Минимальная обёртка над libmpv-2.dll через ctypes (без python-mpv)."""
    def __init__(self, wid):
        dll = None
        dirs = [os.path.dirname(os.path.abspath(sys.executable)), getattr(sys, "_MEIPASS", ""),
                os.path.join(os.path.dirname(os.path.abspath(sys.executable)), "_internal"),
                os.path.dirname(os.path.abspath(__file__)), os.getcwd()]
        for d in dirs:
            if d and os.path.exists(os.path.join(d, "libmpv-2.dll")):
                dll = os.path.join(d, "libmpv-2.dll")
                try:
                    os.add_dll_directory(d)
                except Exception:
                    pass
                os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
                break
        if dll is None:
            raise RuntimeError("не найден libmpv-2.dll: проигрыватель недоступен в этой сборке")
        L = ctypes.CDLL(dll)
        c_void_p, c_char_p = ctypes.c_void_p, ctypes.c_char_p
        L.mpv_create.restype = c_void_p
        L.mpv_initialize.argtypes = [c_void_p]
        L.mpv_set_option_string.argtypes = [c_void_p, c_char_p, c_char_p]
        L.mpv_set_property_string.argtypes = [c_void_p, c_char_p, c_char_p]
        L.mpv_get_property_string.argtypes = [c_void_p, c_char_p]
        L.mpv_get_property_string.restype = c_void_p
        L.mpv_free.argtypes = [c_void_p]
        L.mpv_command.argtypes = [c_void_p, ctypes.POINTER(c_char_p)]
        L.mpv_terminate_destroy.argtypes = [c_void_p]
        self.L = L
        self.h = L.mpv_create()
        if not self.h:
            raise RuntimeError("libmpv не создан")
        for k, v in (("wid", str(int(wid))), ("keep-open", "yes"), ("osc", "no"), ("input-default-bindings", "no"),
                     ("input-vo-keyboard", "no"), ("sub-auto", "no"), ("hwdec", "auto-safe"), ("idle", "yes")):
            L.mpv_set_option_string(self.h, k.encode(), v.encode())
        if L.mpv_initialize(self.h) < 0:
            raise RuntimeError("libmpv не запустился")

    def get(self, name):
        p = self.L.mpv_get_property_string(self.h, name.encode())
        if not p:
            return None
        s = ctypes.cast(p, ctypes.c_char_p).value.decode("utf-8", "ignore")
        self.L.mpv_free(p)
        return s

    def getf(self, name):
        try:
            return float(self.get(name))
        except (TypeError, ValueError):
            return None

    def set(self, name, value):
        self.L.mpv_set_property_string(self.h, name.encode(), str(value).encode("utf-8"))

    def command(self, *args):
        arr = (ctypes.c_char_p * (len(args) + 1))(*[str(a).encode("utf-8") for a in args], None)
        return self.L.mpv_command(self.h, arr)

    def destroy(self):
        try:
            if self.h:
                self.L.mpv_terminate_destroy(self.h)
        finally:
            self.h = None

def collapse_repeats(text):
    """«Gracias gracias gracias…» и «con esto con esto» -> одно повторение (слабые модели зацикливаются)."""
    w = text.split()
    norm = lambda x: x.lower().strip(".,;:!?¿¡")
    changed = True
    while changed:
        changed = False
        for n in range(1, 9):
            i = 0
            while i + 2 * n <= len(w):
                reps = 1
                while i + (reps + 1) * n <= len(w) and [norm(x) for x in w[i + reps * n:i + (reps + 1) * n]] == [norm(x) for x in w[i:i + n]]:
                    reps += 1
                if reps >= (3 if n == 1 else 2):
                    del w[i + n:i + reps * n]
                    changed = True
                else:
                    i += 1
    return " ".join(w)

class SpeechLine:
    """Очередь озвучки: фраза договаривается до конца, следующая ждёт своей очереди (раньше её обрывала следующая).
    Если голос не успевает, предлагается ускорить озвучку или приостанавливать видео."""
    def __init__(self, app, tts):
        self.app, self.tts = app, tts
        self.q = []
        self.current = None
        self.last_hint = 0.0

    def add(self, it):
        self.q.append((it, time.time()))

    def requeue(self, it):
        self.q.insert(0, (it, time.time()))

    def busy(self):
        return bool(self.q) or self.tts.busy()

    def hint(self):
        if not CFG.get("speed_hint", True) or time.time() - self.last_hint < 60:
            return
        self.last_hint = time.time()
        self.app.ui(self.app.show_speed_help, True)

    def pump(self, pos_ms, rate=1.0):
        """Вызывать часто: когда голос свободен, берёт следующую фразу."""
        if self.tts.busy():
            if self.q and time.time() - self.q[0][1] > 1.5:
                self.hint()
            return
        while self.q:
            it, t0 = self.q.pop(0)
            if not CFG.get("pause_speech") and pos_ms is not None and pos_ms > it.end + 8000:
                log("озвучка: фраза пропущена — отстали на %d с" % ((pos_ms - it.end) // 1000))
                self.hint()                                            # слишком отстали: фразу пропускаем, а не говорим невпопад
                continue
            self.current = it
            self.app.ui(self.app.subs.show_sub, it.sub, "tr")
            self.said = getattr(self, "said", 0) + 1
            if self.said <= 6 or self.said % 10 == 0:
                log("озвучка #%d: %s «%s»" % (self.said, "файл Edge/нейро" if it.mp3 else "голос Windows", (it.speak or "")[:40]))
            try:
                self.tts.say_now(it.speak, CFG["target"], int(min(220, max(it.pct, int(CFG["speed"])) * max(1.0, rate))), it.mp3)
            except Exception as e:
                log("озвучка: %s" % e)
                self.tts.stop_now()
            if time.time() - t0 > 1.5:
                self.hint()
            return

    def drain(self, stop_evt, timeout=25):
        """Договорить всё, что накопилось."""
        t0 = time.time()
        while self.busy() and not stop_evt.is_set() and time.time() - t0 < timeout:
            self.pump(None)
            time.sleep(0.05)

class MpvBackend:
    """Управление видео в проигрывателе Video Translation (libmpv)."""
    def __init__(self, mpv):
        self.m = mpv

    def pos(self):
        return self.m.getf("time-pos")

    def paused(self):
        return self.m.get("pause") == "yes"

    def set_pause(self, on):
        self.m.set("pause", "yes" if on else "no")

    def seek(self, sec):
        self.m.command("seek", sec, "absolute+exact")
        time.sleep(0.15)
        return True

    def volume(self, v):
        self.m.set("volume", int(v))

    def rate(self):
        return self.m.getf("speed") or 1.0

    def in_ad(self):
        return False

    def restore(self):
        pass

class BridgeBackend:
    """Управление видео на странице в браузере через расширение Video Translation."""
    def __init__(self, media):
        self.media = media

    def pos(self):
        p = self.media.position_ms()
        return None if p is None else p / 1000.0

    def paused(self):
        st = self.media.info()
        return st is None or not st["playing"]

    def set_pause(self, on):
        if on:
            self.media.pause()
        else:
            self.media.play()

    def seek(self, sec):
        ms = int(sec * 1000)
        self.media.seek(ms)
        return self.media.wait_near(ms, 3.0, 900)

    def volume(self, v):
        BRIDGE.send("volume", None, {"v": None if v is None else v / 100.0})

    def rate(self):
        st = self.media.info()
        return (st or {}).get("rate") or 1.0

    def in_ad(self):
        return BRIDGE.ad_active()

    def restore(self):
        BRIDGE.send("volume", None, {"v": None})

class ItemPlayer:
    """Общая часть проигрывателя файла и перевода по субтитрам видео: переведённые фразы готовятся ВПЕРЁД,
    видео идёт без повторов. Режимы: непрерывный, прерывистый."""
    def init_player(self, app, be):
        self.app = app
        self.be = be
        self.stop_evt = threading.Event()
        self.lock = threading.Lock()
        self.items = {}
        self.ver = 0
        self.cov = []
        self.done = False
        self.duration = 0.0
        self.pipe_id = 0
        self.last_restart = 0.0
        self.buffering = True
        self.elastic = False
        self.guard_until = 0.0
        self.closed = False
        self.error = None
        self.status = "Подготовка перевода…"
        self.src_lang = "…"

    def guard(self, sec=1.5):
        self.guard_until = time.time() + sec

    # --- покрытие: какие участки уже переведены
    def extend_cov(self, a, b):
        with self.lock:
            for iv in self.cov:
                if iv[0] - 0.5 <= a <= iv[1] + 0.5:
                    iv[0] = min(iv[0], a)
                    iv[1] = max(iv[1], b)
                    return
            self.cov.append([a, b])

    def in_cov(self, pos):
        with self.lock:
            return any(iv[0] - 0.6 <= pos <= iv[1] for iv in self.cov)

    def covered(self, pos, lead):
        with self.lock:
            return any(iv[0] - 0.6 <= pos and (iv[1] >= pos + lead or (self.duration and iv[1] >= self.duration - 0.5))
                       for iv in self.cov)

    def restart_pipeline(self, from_s):
        raise NotImplementedError

    def add_segment(self, s0, s1, text, frm, tts):
        target = CFG["target"]
        sents = HUB._sentences(text) or [text]
        lens = [max(1, len(s)) for s in sents]
        total = float(sum(lens))
        t = s0
        for s, ln in zip(sents, lens):
            a, b = t, t + (s1 - s0) * ln / total
            t = b
            try:
                tr, pairs = HUB.translate_aligned(s, frm, target)
            except Exception as e:
                log("перевод фразы: %s" % e)
                continue
            speak = clean_text(tr)[:500]
            if not any(c.isalpha() for c in speak):
                continue
            win = max(1.0, b - a + 0.8)
            pct = int(min(220, max(int(CFG["speed"]), len(speak) / (13.0 * win) * 100)))
            mp3 = tts.prefile(speak, target, pct)
            sub = {"orig": s, "tr": tr, "pairs": pairs, "frm": frm, "to": target}
            it = Item(int(a * 1000), int(b * 1000), sub, speak, mp3, pct)
            with self.lock:
                self.items[it.start] = it
                self.ver += 1

    def wait(self, sec):
        t0 = time.time()
        while time.time() - t0 < sec and not self.stop_evt.is_set():
            time.sleep(0.05)

    def play_until(self, end_s, timeout):
        """Проигрывает до end_s. Возвращает "ok", "paused" (пользователь поставил паузу) или "stop"."""
        t0 = time.time()
        while not self.stop_evt.is_set() and time.time() - t0 < timeout:
            p = self.be.pos()
            if p is not None and p >= end_s:
                return "ok"
            if time.time() - t0 > 0.8 and self.be.paused():
                return "paused"
            time.sleep(0.03)
        return "stop" if self.stop_evt.is_set() else "ok"

    def wait_resume(self):
        """Пользователь на паузе: ждём, пока он снова включит воспроизведение."""
        while not self.stop_evt.is_set():
            if not self.be.paused():
                return True
            time.sleep(0.1)
        return False

    def seek_failed(self):
        log("перемотка видео не сработала")
        self.app.ui(self.app.banner.status, "Перемотка видео не сработала — повтор отрывка пропущен")

    def replay(self, it, tts, speak):
        """Один проход отрывка (с голосом перевода или с оригиналом). Если пользователь ставит паузу, стоим на паузе,
        а после «Пуск» проходим отрывок заново ПОЛНОСТЬЮ — перевод не обрывается."""
        be = self.be
        st, en = it.start / 1000.0, it.end / 1000.0
        target = CFG["target"]
        while not self.stop_evt.is_set():
            self.guard(4)
            be.volume(0 if (speak and CFG["mute_original"]) else 100)
            if not be.seek(st):
                self.seek_failed()
                return False
            if speak:
                try:
                    tts.say_now(it.speak, target, it.pct, it.mp3)
                except Exception as e:
                    log("озвучка: %s" % e)
            be.set_pause(False)
            r = self.play_until(en, en - st + 4)
            if r == "paused":
                tts.stop_now()
                self.app.ui(self.app.banner.status, "Пауза. После «Пуск» отрывок с переводом прозвучит заново, целиком.")
                if not self.wait_resume():
                    return False
                continue
            if r == "stop":
                return False
            be.set_pause(True)
            if speak:
                tts.wait_done(self.stop_evt, 40)                       # перевод договаривается до конца
            be.volume(100)
            return True
        return False

    def run_interrupted(self, it, tts):
        be, app = self.be, self.app
        n = max(1, int(CFG["repeats"]))
        gap = float(CFG["pause_s"])
        self.guard(6)
        be.set_pause(True)
        for r in range(n):
            if self.stop_evt.is_set():
                break
            if r > 0:                                                   # оригинал ещё раз
                app.ui(app.subs.show_sub, it.sub, "orig")
                if not self.replay(it, tts, False):
                    break
            self.wait(gap)                                              # пауза между фразой и переводом
            app.ui(app.subs.show_sub, it.sub, "tr")
            if not self.replay(it, tts, True):
                break
            self.wait(gap)
        app.ui(app.subs.hide)
        app.ui(app.banner.status, None)
        if self.stop_evt.is_set():
            return
        self.guard(4)
        be.seek(it.end / 1000.0)
        be.set_pause(False)

    def play_loop(self):
        com_init()
        tts = Tts()
        be, app = self.be, self.app
        items, starts, ptr, last_ver = [], [], 0, -1
        done_start, seen = -1, set()                                      # что уже поставлено в очередь озвучки
        last_pos, last_t, shown = None, time.time(), None
        elastic_t, last_status, vol_set, pause_item = 0.0, None, None, None
        line = SpeechLine(app, tts)
        while not self.stop_evt.is_set():
            time.sleep(0.04)
            try:
                pos = be.pos()
                if pos is None:
                    if self.error:
                        app.ui(app.banner.status, "Ошибка: %s" % self.error)
                        time.sleep(0.5)
                    continue
                if be.in_ad():                                               # реклама: не переводим, время не сравниваем
                    tts.stop_now()
                    if shown is not None:
                        app.ui(app.subs.hide)
                        shown = None
                    last_pos = None
                    if last_status != "реклама":
                        last_status = "реклама"
                        app.ui(app.banner.status, "Реклама — перевод ждёт основное видео")
                    continue
                now = time.time()
                paused = be.paused()
                mode = CFG["mode"]
                if last_ver != self.ver:
                    with self.lock:
                        items = sorted(self.items.values(), key=lambda x: x.start)
                    starts = [i.start for i in items]
                    last_ver = self.ver
                    ptr = bisect.bisect_right(starts, done_start) if done_start >= 0 else bisect.bisect_left(starts, int(pos * 1000) - 250)
                if last_pos is not None and now > self.guard_until:       # перемотка пользователя
                    expected = last_pos if (paused or self.buffering) else last_pos + (now - last_t) * be.rate()
                    if abs(pos - expected) > 1.5:
                        tts.stop_now()
                        line.q.clear()
                        line.current = None
                        app.ui(app.subs.hide)
                        shown = None
                        done_start = -1
                        seen.clear()
                        ptr = bisect.bisect_left(starts, int(pos * 1000) - 250)
                        if not self.in_cov(pos) and now - self.last_restart > 2:
                            self.restart_pipeline(pos)
                last_pos, last_t = pos, now
                # --- запас вперёд: без готового перевода видео ждёт
                lead = max(3, min(int(CFG["block_sec"]), 60))
                if not self.done and not self.error:
                    if not self.covered(pos, 1.0):
                        if not self.buffering:
                            self.buffering = True
                            self.guard(2.0)
                            be.set_pause(True)
                            tts.stop_now()
                        if not self.in_cov(pos) and now - self.last_restart > 3:
                            self.restart_pipeline(pos)
                    elif self.buffering and self.covered(pos, lead):
                        self.buffering = False
                        self.guard(2.0)
                        be.set_pause(False)
                elif self.buffering and (self.done or self.error):
                    self.buffering = False
                    self.guard(2.0)
                    be.set_pause(False)
                with self.lock:
                    top = max([iv[1] for iv in self.cov] or [0.0])
                pct = int(top * 100 / self.duration) if self.duration else 0
                eta_fn = getattr(self, "eta_text", None) if getattr(self, "eta_on", False) else None
                if self.buffering:
                    if eta_fn:
                        text = "Идёт перевод — это займёт %s. Готово: %d %%" % (eta_fn(top), pct)
                    else:
                        text = "%s %d %%" % (self.status if not self.cov else "Подготовка перевода", pct)
                elif eta_fn and not self.done and not self.error:           # видео уже идёт, перевод дальше готовится в фоне
                    text = "Перевод готовится: %d %% (осталось %s)" % (pct, eta_fn(top))
                else:
                    text = None
                if text != last_status:
                    last_status = text
                    app.ui(app.banner.status, text)
                if self.buffering:
                    continue
                if paused and not self.elastic:                              # пользователь на паузе: перевод ждёт
                    if line.current is not None and pause_item is None:
                        pause_item = line.current                             # эта фраза должна прозвучать целиком после «Пуск»
                    tts.stop_now()
                    continue
                if pause_item is not None:
                    it, pause_item = pause_item, None
                    if pos * 1000 <= it.end + 1500:
                        line.requeue(it)
                target = CFG["target"]
                if mode == "interrupted":
                    if vol_set != 100:
                        be.volume(100)
                        vol_set = 100
                    if ptr < len(items) and pos * 1000 >= items[ptr].end:
                        it = items[ptr]
                        ptr += 1
                        done_start = max(done_start, it.start)
                        if pos * 1000 - it.end < 4000:                 # ни одну фразу не пропускаем
                            self.run_interrupted(it, tts)
                            last_pos = None
                    continue
                v = int(CFG["orig_vol"]) if (mode == "live" and CFG["mute_original"]) else (0 if mode == "continuous" or CFG["mute_original"] else 100)
                if vol_set != v:
                    be.volume(v)
                    vol_set = v
                while ptr < len(items) and pos * 1000 >= items[ptr].start - 250:
                    it = items[ptr]
                    ptr += 1
                    done_start = max(done_start, it.start)
                    if it.start in seen:
                        continue
                    seen.add(it.start)
                    if pos * 1000 <= it.end + 1500:
                        line.add(it)                                        # в очередь: фразу никто не перебьёт
                line.pump(pos * 1000, be.rate())
                over = line.busy() and (bool(line.q) or (line.current is not None and pos * 1000 > line.current.end + 200))
                if over and CFG.get("pause_speech"):                        # галочка «приостанавливать видео»
                    if not self.elastic:
                        self.elastic, elastic_t = True, now
                        self.guard(2.0)
                        be.set_pause(True)
                    elif now - elastic_t > 40:                              # зависший голос не держит видео вечно
                        tts.stop_now()
                        line.q.clear()
                elif self.elastic and not over:
                    self.elastic = False
                    self.guard(2.0)
                    be.set_pause(False)
                if line.current is not None and not tts.busy() and not line.q and pos * 1000 > line.current.end + 200:
                    app.ui(app.subs.hide)
                    line.current = None
            except Exception as e:
                log("воспроизведение: %s" % e)
                time.sleep(0.3)
        tts.stop_now()

class CaptionSession(ItemPlayer):
    """Перевод по субтитрам видео из браузера: субтитры известны заранее, перевод готовится вперёд, видео идёт без повторов.
    Расширение отдаёт субтитры и управляет видео, вся озвучка, субтитры и меню — в программе Video Translation."""
    def __init__(self, app, cues, lang):
        self.init_player(app, BridgeBackend(app.media))
        self.cues = sorted([c for c in cues if not c.get("skip")], key=lambda c: c["start"])
        self.src_lang = lang
        self.eta_on = True
        self.t0 = time.time()
        self.duration = max([c["end"] for c in self.cues] or [0.0]) + 1.0
        self.status = "Перевожу субтитры вперёд…"
        start = self.be.pos() or 0.0
        self.start_pos = start
        self.guard(3.0)
        if not self.be.in_ad():
            self.be.set_pause(True)                             # видео ждёт, пока готов первый запас перевода
        threading.Thread(target=self.pipeline, args=(max(0.0, start - 1.0), self.pipe_id), daemon=True).start()
        threading.Thread(target=self.play_loop, daemon=True).start()

    def eta_text(self, top=None):
        """Сколько примерно ещё готовить перевод (по скорости уже сделанного; сначала — по числу фраз)."""
        el = time.time() - self.t0
        done = (top or 0.0) - getattr(self, "start_pos", 0.0)
        if top is not None and el > 3 and done > 3:
            remaining = max(0.0, self.duration - top) / (done / el)
        else:
            per = {"sapi": 0.5, "edge": 1.0, "neural": 1.3}.get(CFG.get("engine"), 0.8)
            remaining = len(self.cues) * per
        return fmt_eta(remaining)

    def restart_pipeline(self, from_s):
        self.pipe_id += 1
        self.last_restart = time.time()
        threading.Thread(target=self.pipeline, args=(max(0.0, from_s - 1.0), self.pipe_id), daemon=True).start()

    def pipeline(self, from_s, pid):
        try:
            if self.src_lang not in LANGS:
                raise RuntimeError("язык видео «%s» не поддерживается" % self.src_lang)
            if self.src_lang == CFG["target"]:
                raise RuntimeError("язык видео уже совпадает с языком перевода")
            HUB.load_nllb(int(CFG["threads"]))
            com_init()
            tts = Tts()
            for c in self.cues:
                if c["end"] < from_s - 0.5:
                    continue
                if self.stop_evt.is_set() or pid != self.pipe_id:
                    return
                self.add_segment(c["start"], c["end"], c["text"], self.src_lang, tts)
                self.extend_cov(from_s, c["end"])
            self.extend_cov(from_s, self.duration + 1.0)
            if from_s <= 1.0:
                self.done = True
            self.status = "Перевод готов"
        except Exception as e:
            self.error = str(e)
            log("субтитры: %s" % e)
            log(traceback.format_exc())
            self.app.ui(self.app.subs.flash, "Субтитры: %s" % str(e)[:100], 6000)

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop_evt.set()
        try:
            self.be.restore()
            if self.buffering or self.elastic:
                self.be.set_pause(False)                       # не оставляем видео на паузе
        except Exception:
            pass

class FileSession(ItemPlayer):
    """Проигрыватель файла: звук читается вперёд быстрее реального времени (Whisper), перевод готов заранее."""
    def __init__(self, app, source):
        self.source = source
        self.audio = None
        self.dragging = False
        self.app = app
        self._build_window()
        self.mpv = Mpv(self.vid.winfo_id())
        self.init_player(app, MpvBackend(self.mpv))
        self.mpv.command("loadfile", source)
        self.mpv.set("pause", "yes")
        self.mpv.set("volume", 0)
        threading.Thread(target=self.pipeline, args=(0.0, self.pipe_id), daemon=True).start()
        threading.Thread(target=self.play_loop, daemon=True).start()
        self.app.root.after(300, self._tick_ui)

    # --- окно
    def _build_window(self):
        root = self.app.root
        w = tk.Toplevel(root)
        w.title("Video Translation — проигрыватель")
        restore_geom("player", w, "1000x640")
        track_geom("player", w)
        w.configure(bg="black")
        self.win = w
        self.vid = tk.Frame(w, bg="black")
        self.vid.pack(fill="both", expand=True)
        bar = tk.Frame(w, bg="#222")
        bar.pack(fill="x")
        tk.Button(bar, text="⏯", width=4, command=self.toggle_pause).pack(side="left", padx=4, pady=4)
        self.scale = ttk.Scale(bar, from_=0, to=1000, orient="horizontal")
        self.scale.pack(side="left", fill="x", expand=True, padx=6)
        self.scale.bind("<ButtonPress-1>", lambda e: setattr(self, "dragging", True))
        self.scale.bind("<ButtonRelease-1>", self._seek_release)
        self.lbl = tk.Label(bar, text="0:00 / 0:00", fg="white", bg="#222", width=14)
        self.lbl.pack(side="left")
        tk.Button(bar, text="Окно настроек (F10)", command=self.app.menu.toggle).pack(side="left", padx=4)
        tk.Button(bar, text="⛶", width=3, command=self.fullscreen).pack(side="left", padx=4)
        w.protocol("WM_DELETE_WINDOW", self.app.stop)
        w.update_idletasks()

    def fullscreen(self):
        self.win.attributes("-fullscreen", not bool(self.win.attributes("-fullscreen")))

    def toggle_pause(self):
        if self.buffering:
            return
        self.be.set_pause(not self.be.paused())

    def _seek_release(self, _e):
        self.dragging = False
        if self.duration > 0:
            self.guard()
            self.mpv.command("seek", self.scale.get() / 1000.0 * self.duration, "absolute+exact")

    def _tick_ui(self):
        if self.closed:
            return
        try:
            pos = self.mpv.getf("time-pos") or 0.0
            dur = self.duration or (self.mpv.getf("duration") or 0.0)
            if not self.dragging and dur > 0:
                self.scale.set(pos / dur * 1000)
            fmt = lambda s: "%d:%02d" % (int(s) // 60, int(s) % 60)
            self.lbl.config(text="%s / %s" % (fmt(pos), fmt(dur)))
            self.win.after(300, self._tick_ui)
        except Exception:
            pass

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.stop_evt.set()
        try:
            self.mpv.destroy()
        except Exception:
            pass
        try:
            self.win.destroy()
        except Exception:
            pass

    def restart_pipeline(self, from_s):
        self.pipe_id += 1
        self.last_restart = time.time()
        threading.Thread(target=self.pipeline, args=(max(0.0, from_s - 1.0), self.pipe_id), daemon=True).start()

    def pipeline(self, from_s, pid):
        try:
            self.status = "Загружаю модели…"
            HUB.load(CFG["whisper"], int(CFG["threads"]))
            if self.audio is None:
                self.status = "Читаю звук файла…"
                from faster_whisper.audio import decode_audio
                self.audio = decode_audio(self.source, sampling_rate=16000)
                self.duration = len(self.audio) / 16000.0
            forced = None if CFG["source"] == "auto" else CFG["source"]
            audio = self.audio[int(from_s * 16000):]
            kw = dict(language=forced, beam_size=1, best_of=1, temperature=0.0, condition_on_previous_text=False)
            try:
                segs, info = HUB.whisper.transcribe(audio, vad_filter=True,
                                                    vad_parameters={"min_silence_duration_ms": 350}, **kw)
            except Exception as e:
                log("без VAD: %s" % e)
                segs, info = HUB.whisper.transcribe(audio, **kw)
            frm = forced or info.language
            self.src_lang = frm
            if frm not in LANGS:
                raise RuntimeError("язык файла «%s» не поддерживается" % frm)
            if frm == CFG["target"]:
                raise RuntimeError("язык файла уже совпадает с языком перевода")
            com_init()
            tts = Tts()
            cov_a = from_s
            for seg in segs:
                if self.stop_evt.is_set() or pid != self.pipe_id:
                    return
                s0, s1 = from_s + seg.start, from_s + seg.end
                text = seg.text.strip()
                if text and len(text) <= (s1 - s0) * 25 + 40:
                    self.add_segment(s0, s1, text, frm, tts)
                self.extend_cov(cov_a, s1)
            self.extend_cov(cov_a, self.duration)
            if from_s <= 1.0:
                self.done = True
            self.status = "Перевод файла готов"
        except Exception as e:
            self.error = str(e)
            log("файл: %s" % e)
            log(traceback.format_exc())
            self.app.ui(self.app.subs.flash, "Файл: %s" % str(e)[:100], 6000)

# ---------------------------------------------------------------- полноценная блокировка рекламы (списки фильтров как у AdBlock/uBlock)
AD_LISTS = [
    ("easylist", ["https://easylist.to/easylist/easylist.txt", "https://easylist-downloads.adblockplus.org/easylist.txt"]),
    ("ruadlist", ["https://easylist-downloads.adblockplus.org/advblock.txt"]),
    ("ublock", ["https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/filters.txt"]),
    ("unbreak", ["https://raw.githubusercontent.com/uBlockOrigin/uAssets/master/filters/unbreak.txt"]),
]
AD_TYPE_MAP = {"Stylesheet": "stylesheet", "Image": "image", "Media": "media", "Font": "font", "Script": "script",
               "XHR": "xmlhttprequest", "Fetch": "xmlhttprequest", "Ping": "ping", "WebSocket": "websocket"}
AD_OPT_TYPES = {"script", "image", "stylesheet", "object", "xmlhttprequest", "subdocument", "ping", "media", "font", "websocket",
                "other", "document"}
AD_TYPE_ALIAS = {"xhr": "xmlhttprequest", "frame": "subdocument", "css": "stylesheet", "doc": "document", "beacon": "ping"}
AD_PROC_RE = re.compile(r":(has-text|-abp-contains|contains|-abp-has|matches-css(?:-before|-after)?|matches-attr|matches-media|"
                        r"matches-path|min-text-length|upward|nth-ancestor|xpath|watch-attr|remove|style)\(")
AD_UNSUPPORTED_SEL = (":others(", ":-abp-properties(", ":matches-property(", ":not-inline(")
AD_SCRIPTLETS = {"abort-on-property-read", "aopr", "abort-on-property-write", "aopw", "abort-current-script", "acs", "acis",
                 "abort-current-inline-script", "abort-on-stack-trace", "aost", "set-constant", "set", "json-prune",
                 "json-prune-fetch-response", "no-fetch-if", "prevent-fetch", "no-xhr-if", "prevent-xhr", "no-setTimeout-if",
                 "nostif", "prevent-setTimeout", "no-setInterval-if", "nosiif", "prevent-setInterval", "nano-setTimeout-booster",
                 "nano-stb", "nano-setInterval-booster", "nano-sib", "addEventListener-defuser", "aeld", "ael-defuser",
                 "prevent-addEventListener", "window.open-defuser", "nowoif", "no-window-open-if", "window-open-defuser",
                 "remove-attr", "ra", "remove-class", "rc", "set-attr", "set-cookie", "set-local-storage-item",
                 "set-session-storage-item", "disable-newtab-links", "alert-buster", "noeval", "href-sanitizer"}
_GIF = "R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7"
_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg=="
_JS_NOOP = b"(function(){})();"
AD_STUBS = {
    "noopjs": ("application/javascript", _JS_NOOP), "noop.js": ("application/javascript", _JS_NOOP),
    "noopcss": ("text/css", b""), "noop.css": ("text/css", b""),
    "noopframe": ("text/html", b"<!DOCTYPE html><html><head></head><body></body></html>"),
    "noop.html": ("text/html", b"<!DOCTYPE html><html><head></head><body></body></html>"),
    "nooptext": ("text/plain", b""), "noop.txt": ("text/plain", b""), "empty": ("text/plain", b""),
    "noopmp3-0.1s": ("audio/mpeg", b""), "noop-0.1s.mp3": ("audio/mpeg", b""),
    "noopmp4-1s": ("video/mp4", b""), "noop-1s.mp4": ("video/mp4", b""),
    "1x1.gif": ("image/gif", __import__("base64").b64decode(_GIF)), "1x1-transparent.gif": ("image/gif", __import__("base64").b64decode(_GIF)),
    "2x2.png": ("image/png", __import__("base64").b64decode(_PNG)), "2x2-transparent.png": ("image/png", __import__("base64").b64decode(_PNG)),
    "3x2.png": ("image/png", __import__("base64").b64decode(_PNG)), "3x2-transparent.png": ("image/png", __import__("base64").b64decode(_PNG)),
    "32x32.png": ("image/png", __import__("base64").b64decode(_PNG)), "32x32-transparent.png": ("image/png", __import__("base64").b64decode(_PNG)),
    "google-analytics_analytics.js": ("application/javascript", b"window.ga=window.ga||function(){};window.ga.loaded=true;window.dataLayer=window.dataLayer||[];"),
    "google-analytics_ga.js": ("application/javascript", b"window._gaq=window._gaq||{push:function(){}};"),
    "googletagmanager_gtm.js": ("application/javascript", b"window.dataLayer=window.dataLayer||[];window.google_tag_manager=window.google_tag_manager||{};"),
    "googlesyndication_adsbygoogle.js": ("application/javascript", b"window.adsbygoogle=window.adsbygoogle||[];window.adsbygoogle.loaded=true;window.adsbygoogle.push=function(){};"),
    "googletagservices_gpt.js": ("application/javascript", b"(function(){var c=function(){return c};var g=window.googletag=window.googletag||{};g.cmd=g.cmd||[];g.cmd.push=function(f){try{f()}catch(e){}};g.apiReady=true;g.pubadsReady=true;['pubads','defineSlot','defineOutOfPageSlot','enableServices','display','addService','setTargeting','collapseEmptyDivs','disableInitialLoad','enableSingleRequest','companionAds','sizeMapping','refresh','destroySlots'].forEach(function(n){g[n]=c});})();"),
    "doubleclick_instream_ad_status.js": ("application/javascript", _JS_NOOP),
}

def ad_stub(name):
    return AD_STUBS.get((name or "").lower())

_AD_TOKEN = re.compile(r"[a-z0-9%]{3,}")
_AD_COMMON = {"http", "https", "www", "com", "html", "net", "org"}

def reg_domain(host):
    parts = host.split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in ("co", "com", "org", "net", "gov", "ac", "edu"):
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])

def host_suffixes(host):
    parts = host.split(".")
    return [".".join(parts[i:]) for i in range(len(parts) - 1)]

def host_in(host, dset):
    return any(host == d or host.endswith("." + d) for d in dset)

def abp_regex(pat, left, right):
    if left == "re":
        return re.compile(pat, re.I)
    rx = re.escape(pat).replace(r"\*", ".*").replace(r"\^", r"(?:[^\w.%-]|$)")
    prefix = r"^(?:[\w-]+:)?//(?:[^/?#]*\.)?" if left == "host" else ("^" if left == "start" else "")
    return re.compile(prefix + rx + ("$" if right else ""), re.I)

def abp_token(pat, left, right):
    """Самый длинный «безопасный» кусок правила: по нему правило ищется быстро, а не перебором всех."""
    best = ""
    for m in re.finditer(r"[a-z0-9%]+", pat):
        tok, a, b = m.group(0), m.start(), m.end()
        if len(tok) < 3 or tok in _AD_COMMON:
            continue
        if a == 0 and not left:
            continue
        if a > 0 and pat[a - 1] == "*":
            continue
        if b == len(pat) and not right:
            continue
        if b < len(pat) and pat[b] == "*":
            continue
        if len(tok) > len(best):
            best = tok
    return best

def abp_opts(o):
    """Параметры правила после «$». None — правило использует то, что мы не умеем (csp, replace, header…): пропускаем его."""
    third, inc, exc, dinc, dexc, ex = None, set(), set(), set(), set(), {}
    for x in o.split(","):
        x = x.strip().lower()
        if not x:
            continue
        neg = x.startswith("~")
        k = x[1:] if neg else x
        k = AD_TYPE_ALIAS.get(k, k)
        if k in ("third-party", "3p"):
            third = not neg
        elif k in ("first-party", "1p"):
            third = neg
        elif k in AD_OPT_TYPES:
            (exc if neg else inc).add(k)
        elif k in ("important", "match-case"):
            if k == "important":
                ex["important"] = True
        elif k == "all":
            ex["all"] = True
        elif k in ("generichide", "ghide"):
            ex["gh"] = True
        elif k in ("elemhide", "ehide"):
            ex["eh"] = True
        elif k in ("specifichide", "shide"):
            ex["sh"] = True
        elif k == "badfilter":
            ex["badfilter"] = True
        elif k == "empty":
            ex["redirect"] = "nooptext"
        elif k == "mp4":
            ex["redirect"] = "noopmp4-1s"
        elif k.startswith(("domain=", "from=")):
            for d in k.split("=", 1)[1].split("|"):
                if d.startswith("~"):
                    dexc.add(d[1:])
                elif d:
                    dinc.add(d)
        elif k.startswith("denyallow="):
            ex["denyallow"] = set(k[10:].split("|"))
        elif k.startswith("to="):
            ex["to_inc"] = {d for d in k[3:].split("|") if d and not d.startswith("~")}
            ex["to_exc"] = {d[1:] for d in k[3:].split("|") if d.startswith("~")}
        elif k.startswith("method="):
            ex["method"] = set(k[7:].split("|"))
        elif k.startswith(("redirect=", "redirect-rule=")):
            ex["redirect"] = k.split("=", 1)[1]
        elif k.startswith("removeparam="):
            ex["removeparam"] = x.split("=", 1)[1]                 # регистр значения сохраняем
        else:
            return None
    return (third, frozenset(inc) or None, frozenset(exc), frozenset(dinc), frozenset(dexc), ex or None)

def abp_opts_ok(o, third, kind, page_host, host="", method="", docs=False):
    t, inc, exc, dinc, dexc, ex = o
    if t is not None and t != third:
        return False
    if kind == "document":
        if docs:                                                   # вырезание параметров касается и самих страниц
            if inc is not None and "document" not in inc:
                return False
        elif not ((inc and "document" in inc) or (ex and ex.get("all"))):
            return False                                           # обычные правила главные страницы не трогают
    elif inc is not None and kind not in inc:
        return False
    if kind in exc:
        return False
    if dinc and not (page_host and host_in(page_host, dinc)):
        return False
    if dexc and page_host and host_in(page_host, dexc):
        return False
    if ex:
        if ex.get("denyallow") and host_in(host, ex["denyallow"]):
            return False
        if ex.get("to_inc") and not host_in(host, ex["to_inc"]):
            return False
        if ex.get("to_exc") and host_in(host, ex["to_exc"]):
            return False
        if ex.get("method") and method.lower() not in ex["method"]:
            return False
    return True

NO_OPTS = (None, None, frozenset(), frozenset(), frozenset(), None)

def scriptlet_bundle(host, rules):
    """Скрипт для документов этого сайта: вызывает скриптлеты (библиотека уже вставлена в страницу)."""
    return ("(function(){var H=%s;if(location.hostname!==H&&!location.hostname.endsWith('.'+H))return;var S=window.__babeloSL;"
            "if(!S)return;%s.forEach(function(r){S.run(r[0],r.slice(1));});})();" % (json.dumps(host), json.dumps(rules)))

class AdEngine:
    """Блокировщик рекламы: сетевые правила (EasyList/RU AdList/uBlock), перенаправления на заглушки, вырезание параметров,
    скрытие блоков (в том числе по тексту и сложным условиям) и скриптлеты uBlock."""
    def __init__(self):
        self.ready = False
        self.loading = False
        self.info = "Фильтры ещё не загружены"
        self.blocked = 0
        self._reset()

    def _reset(self):
        self.hosts, self.idx, self.rest = {}, {}, []
        self.ex_hosts, self.ex_idx, self.ex_rest = {}, {}, []
        self.param_rules = []
        self.c_idx, self.c_always, self.c_dom, self.c_exc = {}, [], {}, {}
        self.p_dom, self.p_gen = {}, []
        self.s_dom, self.s_gen, self.s_exc = {}, [], {}
        self.site_allow, self.site_gh, self.site_eh = set(), set(), set()
        self.n_net = self.n_cos = self.n_scr = 0

    # ---------- разбор строки списка
    def add_line(self, line):
        if not line or line[0] in "![":
            return
        for sep in ("#?#", "#@#", "##"):
            if sep in line:
