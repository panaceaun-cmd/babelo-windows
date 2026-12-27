                self._cosmetic(line, sep)
                return
        if "#$#" in line:
            self._cosmetic_css(line)
            return
        if "#%#" in line or "#@$#" in line or "#@%#" in line or "$$" in line:
            return                                                   # фрагменты ABP и фильтры HTML — не поддерживаем
        exc = line.startswith("@@")
        if exc:
            line = line[2:]
        opts = None
        j = line.lower().find("removeparam=")
        i = line.rfind("$", 0, j) if j > 0 else line.rfind("$")        # значение removeparam может быть регулярным выражением
        ok = i > 0 and (j > 0 or (re.match(r"^[~\w\-,=|.*:/%!]+$", line[i + 1:]) and not (line[0] == "/" and line.endswith("/"))))
        if ok:
            opts = abp_opts(line[i + 1:])
            if opts is None:
                return
            line = line[:i]
        elif i == 0:
            return
        if opts is None:
            opts = NO_OPTS
        ex = opts[5] or {}
        if ex.get("badfilter"):
            return
        if len(line) >= 2 and line[0] == "/" and line[-1] == "/":
            left, core, right = "re", line[1:-1], False                # регулярное выражение
        else:
            left = "host" if line.startswith("||") else ("start" if line.startswith("|") else "")
            core = line[2:] if left == "host" else (line[1:] if left == "start" else line)
            right = core.endswith("|")
            if right:
                core = core[:-1]
            core = core.lower()
        if not core:
            if not ex.get("removeparam"):
                return
            core = "*"
        if exc and left == "host":
            m = re.match(r"^([a-z0-9.-]+)\^?$", core)
            if m and opts[1] and "document" in opts[1]:              # @@||сайт^$document — сайт без блокировки
                self.site_allow.add(m.group(1))
                return
            if m and (ex.get("gh") or ex.get("eh") or ex.get("sh")):   # @@||сайт^$generichide и т. п.
                (self.site_eh if ex.get("eh") else self.site_gh).add(m.group(1))
                return
        if ex.get("removeparam"):
            if not exc:
                self.n_net += 1
                self.param_rules.append([core, left, right, opts, None, ex["removeparam"]])
            return
        hosts, idx, rest = (self.ex_hosts, self.ex_idx, self.ex_rest) if exc else (self.hosts, self.idx, self.rest)
        self.n_net += 1
        m = re.match(r"^([a-z0-9.-]+)\^?$", core) if left == "host" and not right else None
        if m and "." in m.group(1):
            hosts.setdefault(m.group(1), []).append(opts)
            return
        rule = [core, left, right, opts, None]                       # [шаблон, якорь, конец, параметры, скомпилированный]
        tok = abp_token(core, left, right) if left != "re" else ""
        if tok:
            idx.setdefault(tok, []).append(rule)
        else:
            rest.append(rule)

    def _cosmetic(self, line, sep):
        exc = sep == "#@#"
        dom, sel = line.split(sep, 1)
        sel = sel.strip()
        if not sel:
            return
        domains = [d.lower() for d in dom.split(",") if d and not d.startswith("~")]
        if sel.startswith("+js("):
            self._scriptlet(domains, sel, exc)
            return
        if sel.startswith("^") or any(b in sel for b in AD_UNSUPPORTED_SEL):
            return
        if exc:
            for d in domains or ["*"]:
                self.c_exc.setdefault(d, set()).add(sel)
            return
        self.n_cos += 1
        if AD_PROC_RE.search(sel):                                  # «процедурное» правило: сложные условия решает страница
            if domains:
                for d in domains:
                    self.p_dom.setdefault(d, []).append(sel)
            elif len(self.p_gen) < 3000:
                self.p_gen.append(sel)
            return
        if domains:
            for d in domains:
                self.c_dom.setdefault(d, []).append(sel)
            return
        m = re.search(r"[.#]([A-Za-z_][\w-]*)", sel)
        if m:
            self.c_idx.setdefault(sel[m.start()] + m.group(1), []).append(sel)
        elif len(self.c_always) < 4000:
            self.c_always.append(sel)

    def _cosmetic_css(self, line):
        """domain#$#селектор { свойства } — то же, что :style(...)"""
        dom, body = line.split("#$#", 1)
        m = re.match(r"^(.+?)\s*\{\s*(.+?)\s*\}\s*$", body.strip())
        if not m or "abp-" in body:
            return
        sel = "%s:style(%s)" % (m.group(1), m.group(2))
        domains = [d.lower() for d in dom.split(",") if d and not d.startswith("~")]
        self.n_cos += 1
        for d in domains or ["*"]:
            if d == "*":
                if len(self.p_gen) < 3000:
                    self.p_gen.append(sel)
            else:
                self.p_dom.setdefault(d, []).append(sel)

    def _scriptlet(self, domains, sel, exc):
        inner = sel[4:]
        if inner.endswith(")"):
            inner = inner[:-1]
        args = [a.strip().replace("\\,", ",") for a in re.split(r"(?<!\\),", inner)]
        if exc:
            for d in domains or ["*"]:
                self.s_exc.setdefault(d, set()).add(json.dumps(args) if args and args[0] else "ALL")
            return
        if not args or args[0] not in AD_SCRIPTLETS:
            return                                                   # неизвестные и «trusted-…» скриптлеты пропускаем
        self.n_scr += 1
        if domains:
            for d in domains:
                self.s_dom.setdefault(d, []).append(args)
        else:
            self.s_gen.append(args)

    # ---------- проверка запроса
    def _match(self, low, host, kind, third, page_host, method, hosts, idx, rest):
        """Возвращает параметры сработавшего правила или None."""
        for suf in host_suffixes(host):
            for o in hosts.get(suf, ()):
                if abp_opts_ok(o, third, kind, page_host, host, method):
                    return o
        cands = []
        for tok in set(_AD_TOKEN.findall(low)):
            r = idx.get(tok)
            if r:
                cands.extend(r)
        for rule in cands + rest:
            if not abp_opts_ok(rule[3], third, kind, page_host, host, method):
                continue
            if rule[4] is None:
                try:
                    rule[4] = abp_regex(rule[0], rule[1], rule[2])
                except re.error:
                    rule[4] = False
            if rule[4] and rule[4].search(low):
                return rule[3]
        return None

    def site_allowed(self, page_host):
        return bool(page_host) and any(x in self.site_allow for x in host_suffixes(page_host))

    def decide(self, url, kind, page_host, method="GET"):
        """None — пропустить; ("block",); ("redirect", имя заглушки); ("url", новый адрес без лишних параметров)."""
        if not self.ready or self.site_allowed(page_host):
            return None
        import urllib.parse
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if not host:
            return None
        third = bool(page_host) and reg_domain(host) != reg_domain(page_host)
        low = url.lower()
        m = self._match(low, host, kind, third, page_host, method, self.hosts, self.idx, self.rest)
        if m is not None and not (m[5] or {}).get("important"):
            if self._match(low, host, kind, third, page_host, method, self.ex_hosts, self.ex_idx, self.ex_rest) is not None:
                m = None
        if m is not None:
            red = (m[5] or {}).get("redirect")
            return ("redirect", red) if red else ("block",)
        if self.param_rules and "?" in url:
            new = self._strip_params(url, low, host, kind, third, page_host, method)
            if new:
                return ("url", new)
        return None

    def _strip_params(self, url, low, host, kind, third, page_host, method):
        import urllib.parse
        sp = urllib.parse.urlsplit(url)
        pairs = sp.query.split("&")
        out = pairs
        for rule in self.param_rules:
            if not abp_opts_ok(rule[3], third, kind, page_host, host, method, docs=True):
                continue
            if rule[4] is None:
                try:
                    rule[4] = abp_regex(rule[0], rule[1], rule[2])
                except re.error:
                    rule[4] = False
            if not rule[4] or not rule[4].search(low):
                continue
            spec = rule[5]
            m = re.match(r"^/(.+)/(i?)$", spec)
            if m:
                try:
                    rx = re.compile(m.group(1), re.I if m.group(2) else 0)
                except re.error:
                    continue
                out = [p for p in out if not rx.search(urllib.parse.unquote_plus(p))]
            elif spec.startswith("~"):
                keep = set(spec[1:].split("|"))
                out = [p for p in out if p.split("=", 1)[0] in keep]
            else:
                names = set(spec.split("|"))
                out = [p for p in out if p.split("=", 1)[0] not in names]
        if len(out) == len(pairs):
            return None
        return urllib.parse.urlunsplit((sp.scheme, sp.netloc, sp.path, "&".join(p for p in out if p), sp.fragment))

    def should_block(self, url, kind, page_host):
        d = self.decide(url, kind, page_host)
        return d is not None and d[0] in ("block", "redirect")

    def cosmetic(self, host, classes, ids, first):
        """(обычные селекторы, процедурные правила) для страницы: по её классам и id плюс правила для этого сайта."""
        host = (host or "").lower()
        if not self.ready or self.site_allowed(host):
            return [], []
        sufs = host_suffixes(host) if host else []
        if any(x in self.site_eh for x in sufs):
            return [], []
        generic = not any(x in self.site_gh for x in sufs)
        out, proc = [], []
        if first:
            if generic:
                out += self.c_always
                proc += self.p_gen
            for d in sufs:
                out += self.c_dom.get(d, [])
                proc += self.p_dom.get(d, [])
        if generic:
            for c in classes[:3000]:
                out += self.c_idx.get("." + c, [])
            for i in ids[:3000]:
                out += self.c_idx.get("#" + i, [])
        exc = set(self.c_exc.get("*", set()))
        for d in sufs:
            exc |= self.c_exc.get(d, set())
        return [x for x in out if x not in exc][:8000], [x for x in proc if x not in exc][:1500]

    def scriptlets_for(self, host):
        host = (host or "").lower()
        if not self.ready or not host or self.site_allowed(host):
            return []
        sufs = host_suffixes(host)
        exc = set(self.s_exc.get("*", set()))
        for d in sufs:
            exc |= self.s_exc.get(d, set())
        if "ALL" in exc:
            return []
        rules = list(self.s_gen)
        for d in sufs:
            rules += self.s_dom.get(d, [])
        return [r for r in rules if json.dumps(r) not in exc][:200]

    # ---------- загрузка и обновление списков (в фоне; сначала берутся сохранённые)
    def load(self, force=False):
        if self.loading:
            return
        self.loading = True
        try:
            import requests
            d = os.path.join(DATA, "adblock")
            os.makedirs(d, exist_ok=True)
            texts, newest = [], 0.0
            for name, urls in AD_LISTS:
                path = os.path.join(d, name + ".txt")
                stale = force or not os.path.exists(path) or time.time() - os.path.getmtime(path) > 3 * 86400
                if stale:
                    for u in urls:
                        try:
                            r = requests.get(u, timeout=60, headers={"User-Agent": "Babelo-adblock/2"})
                            r.raise_for_status()
                            if len(r.content) < 2000:
                                continue
                            with open(path + ".tmp", "wb") as f:
                                f.write(r.content)
                            os.replace(path + ".tmp", path)
                            break
                        except Exception as e:
                            log("список фильтров %s: %s" % (name, str(e)[:80]))
                if os.path.exists(path):
                    with open(path, encoding="utf-8", errors="replace") as f:
                        texts.append(f.read())
                    newest = max(newest, os.path.getmtime(path))
            self.ready = False
            self._reset()
            bad = set()                                               # $badfilter отменяет такое же правило
            for text in texts:
                for line in text.splitlines():
                    if "badfilter" in line and "$" in line and "##" not in line:
                        t = re.sub(r",badfilter|badfilter,", "", line.strip())
                        bad.add(t[:-10] if t.endswith("$badfilter") else t)
            for text in texts:
                for line in text.splitlines():
                    l = line.strip()
                    if bad and l in bad:
                        continue
                    try:
                        self.add_line(l)
                    except Exception:
                        pass
            try:
                with open(os.path.join(DATA, "adblock-user.txt"), encoding="utf-8") as f:     # свои правила (синтаксис AdBlock)
                    for line in f:
                        self.add_line(line.strip())
            except OSError:
                pass
            try:
                with open(os.path.join(DATA, "adblock-allow.txt"), encoding="utf-8") as f:
                    for line in f:
                        h = line.split("#")[0].strip().lower()
                        if h:
                            self.site_allow.add(h)
            except OSError:
                pass
            for dom in ad_domains():
                self.hosts.setdefault(dom, []).append(NO_OPTS)
            self.ready = self.n_net > 100 or bool(self.hosts)
            when = time.strftime("%d.%m.%Y", time.localtime(newest)) if newest else "—"
            self.info = ("Фильтры: %d правил блокировки, %d правил скрытия, %d скриптлетов, списки от %s" % (self.n_net, self.n_cos, self.n_scr, when)
                         if self.n_net > 100 else "Списки фильтров не скачались — работает запасной список доменов")
            log(self.info)
        except Exception as e:
            self.info = "Фильтры: ошибка (%s)" % str(e)[:80]
            log(traceback.format_exc())
        finally:
            self.loading = False

ADBLOCK = AdEngine()

# ---------------------------------------------------------------- свой браузер Video Translation
BROWSER_SHIM = r"""
const pend = {};
let seq = 0;
window.__babeloReply = (id, js) => { const cb = pend[id]; if (cb) { delete pend[id]; try { cb(JSON.parse(js)); } catch (e) { cb(null); } } };
const chrome = {
  runtime: {
    lastError: null,
    getManifest: () => ({ version: "__EXTVER__" }),
    sendMessage: (msg, cb) => {
      cb = cb || (() => {});
      if (!msg || msg.type !== "local") { cb({ ok: false }); return; }
      const id = ++seq;
      pend[id] = (data) => cb(data ? { ok: true, data } : { ok: false });
      try { window.babeloPost(JSON.stringify({ id, path: msg.path, body: msg.body || null })); }
      catch (e) { delete pend[id]; cb({ ok: false, error: String(e) }); return; }
      setTimeout(() => { if (pend[id]) { delete pend[id]; cb({ ok: false, error: "timeout" }); } }, 20000);
    }
  },
  storage: { local: { get: (k, cb) => cb({}), set: (o, cb) => { if (cb) cb(); } } }
};
"""

def media_endpoint(path, body):
    """Тот же обмен, что у расширения: состояние видео -> команда; результат команды; проверка связи."""
    if path == "/media/state":
        cmd = BRIDGE.update(body)
        return {"cmd": cmd, "session": BRIDGE.session, "ext": ext_version(), "pinned": BRIDGE.pinned}
    if path == "/media/result":
        BRIDGE.put_result(int(body.get("id", 0)), body.get("data"))
        return {}
    if path == "/adblock/cosmetic":
        sel, proc = ADBLOCK.cosmetic(body.get("host", ""), body.get("classes") or [], body.get("ids") or [], bool(body.get("first")))
        return {"sel": sel, "proc": proc}
    if path == "/ping":
        return {"ok": True, "build": APP_BUILD, "ext": ext_version()}
    return None

AD_DOMAINS = [
    "doubleclick.net", "googlesyndication.com", "googleadservices.com", "googletagservices.com", "adservice.google.com",
    "2mdn.net", "adnxs.com", "adsrvr.org", "criteo.com", "criteo.net", "taboola.com", "outbrain.com", "rubiconproject.com",
    "pubmatic.com", "openx.net", "casalemedia.com", "amazon-adsystem.com", "moatads.com", "advertising.com", "adform.net",
    "smartadserver.com", "teads.tv", "mgid.com", "revcontent.com", "bidswitch.net", "contextweb.com", "lijit.com",
    "sharethrough.com", "33across.com", "indexww.com", "triplelift.com", "media.net", "adcolony.com", "applovin.com",
    "inmobi.com", "vungle.com", "chartboost.com", "adsafeprotected.com", "doubleverify.com", "serving-sys.com",
    "popads.net", "popcash.net", "propellerads.com", "exoclick.com", "trafficjunky.com", "juicyads.com", "adsterra.com",
    "clickadu.com", "onclickads.net", "hilltopads.net", "yandexadexchange.net", "an.yandex.ru", "adfox.ru", "begun.ru",
    "adriver.ru", "ad.mail.ru"]

def ad_domains():
    """Встроенный список + свои домены из %LOCALAPPDATA%\\Babelo\\adblock-extra.txt (по одному в строке)."""
    doms = list(AD_DOMAINS)
    try:
        with open(os.path.join(DATA, "adblock-extra.txt"), encoding="utf-8") as f:
            for line in f:
                d = line.split("#")[0].strip().lower()
                if d:
                    doms.append(d)
    except OSError:
        pass
    return doms

def ad_block_patterns():
    pats = []
    for d in ad_domains():
        pats += ["*://%s/*" % d, "*://*.%s/*" % d]
    return pats + ["*://*.youtube.com/pagead/*", "*://www.youtube.com/api/stats/ads*", "*://www.youtube.com/ptracking*",
                   "*://www.youtube.com/get_midroll_info*", "*://*/pagead/ads?*"]

def is_ad_url(url):
    import urllib.parse
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if any(host == d or host.endswith("." + d) for d in ad_domains()):
        return True
    try:
        return ADBLOCK.should_block(url, "other", "")
    except Exception:
        return False

def browser_inject_script():
    """Тот же код, что у расширения (субтитры, управление видео), но внутри собственного окна: без расширений."""
    def rd(name):
        with open(os.path.join(EXT_DIR, name), encoding="utf-8") as f:
            return f.read()
    ads = ""
    if CFG.get("br_adblock", True):
        try:
            safe = lambda js: "try{\n" + js + "\n}catch(e){}\n"           # сбой одной части не должен ломать остальные
            if CFG.get("br_adv", True):
                ads += safe(rd("scriptlets.js")) + safe(rd("procedural.js"))
            ads += safe(rd("adblock.js"))
        except OSError:
            log("файлы блокировщика не найдены")
    return ("window.__babeloBuiltin = true;\n(function(){\n" + BROWSER_SHIM.replace("__EXTVER__", ext_version()) + "\n" +
            rd("core.js") + "\n" + rd("content_main.js") + "\n" + ads + rd("content.js") + "\n})();")

# Браузеры на движке Chromium: все умеют то же управление по протоколу отладки, что и Chrome/Edge
BROWSER_RELS = {
    "chrome": [r"Google\Chrome\Application\chrome.exe"],
    "edge": [r"Microsoft\Edge\Application\msedge.exe"],
    "brave": [r"BraveSoftware\Brave-Browser\Application\brave.exe"],
    "vivaldi": [r"Vivaldi\Application\vivaldi.exe"],
    "opera": [r"Programs\Opera\opera.exe", r"Opera\opera.exe", r"Programs\Opera GX\opera.exe"],
    "yandex": [r"Yandex\YandexBrowser\Application\browser.exe"],
    "chromium": [r"Chromium\Application\chrome.exe"],
}

def _exe_from_registry(exe_name):
    try:
        import winreg
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(root, "SOFTWARE\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe_name) as k:
                    path = winreg.QueryValue(k, None)
                    if path and os.path.exists(path):
                        return path
            except OSError:
                continue
    except Exception:
        pass
    return None

def find_browser_exe(which="auto"):
    names = list(BROWSER_RELS)
    order = [which] + [x for x in names if x != which] if which in BROWSER_RELS else names    # выбранный первым, остальные — запасные
    bases = (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA"))
    for name in order:
        for rel in BROWSER_RELS[name]:
            for base in bases:
                if base and os.path.exists(os.path.join(base, rel)):
                    return os.path.join(base, rel)
        reg = _exe_from_registry(os.path.basename(BROWSER_RELS[name][0]))
        if reg and name != "chromium":
            return reg
    return None

def normalize_url(text, search="google"):
    """Адрес, домен или слова -> ссылка; слова ищутся в Google (или на YouTube)."""
    import urllib.parse
    t = (text or "").strip()
    if not t:
        return ""
    if re.match(r"^[a-z][a-z0-9+.-]*://", t, re.I):
        return t
    if " " not in t and "." in t:
        return "https://" + t
    if search == "youtube":
        return "https://www.youtube.com/results?search_query=" + urllib.parse.quote(t)
    return "https://www.google.com/search?q=" + urllib.parse.quote(t)

def prepare_browser_profile(profile):
    """Настройки профиля до запуска: закладки на виду, вопрос «куда сохранить» при скачивании, своя папка загрузок."""
    d = os.path.join(profile, "Default")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "Preferences")
    try:
        with open(path, encoding="utf-8") as f:
            prefs = json.load(f)
    except Exception:
        prefs = {}

    def setp(dotted, value):
        cur = prefs
        parts = dotted.split(".")
        for k in parts[:-1]:
            cur = cur.setdefault(k, {})
        cur[parts[-1]] = value
    setp("bookmark_bar.show_on_all_tabs", True)
    setp("translate.enabled", True)
    if CFG.get("br_adblock", True):
        setp("profile.default_content_setting_values.popups", 2)               # всплывающие окна запрещены
    setp("download.prompt_for_download", bool(CFG.get("br_ask_dir", True)))
    folder = (CFG.get("br_dl_dir") or "").strip()
    if folder:
        os.makedirs(folder, exist_ok=True)
        setp("download.default_directory", folder)
        setp("savefile.default_directory", folder)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(prefs, f, ensure_ascii=False)

_SENT_END = re.compile(r"[.!?…。！？][\"')»”]*$")
_SOUND_TAG = re.compile(r"^\s*(\[.*\]|\(.*\)|♪.*)\s*$")

def parse_timedtext(body):
    """Ответ YouTube с субтитрами (json3, srv3 или старый xml) -> [{start, end, text}] в секундах."""
    import html
    out = []
    t = body.lstrip()
    if t.startswith("{"):
        for ev in (json.loads(t).get("events") or []):
            text = re.sub(r"\s*\n\s*", " ", "".join(sg.get("utf8", "") for sg in (ev.get("segs") or []))).strip()
            if text:
                start = (ev.get("tStartMs") or 0) / 1000.0
                out.append({"start": start, "end": start + ((ev.get("dDurationMs") or 0) / 1000.0 or 2.0), "text": text})
    else:
        for m in re.finditer(r"<p\b([^>]*)>(.*?)</p>", t, re.S):                       # srv3
            a = m.group(1)
            ts, ds = re.search(r'\bt="(\d+)"', a), re.search(r'\bd="(\d+)"', a)
            text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", m.group(2)))).strip()
            if ts and text:
                start = int(ts.group(1)) / 1000.0
                out.append({"start": start, "end": start + (int(ds.group(1)) / 1000.0 if ds else 2.0), "text": text})
        if not out:
            for m in re.finditer(r"<text\b([^>]*)>(.*?)</text>", t, re.S):             # старый формат
                a = m.group(1)
                ss, dd = re.search(r'\bstart="([\d.]+)"', a), re.search(r'\bdur="([\d.]+)"', a)
                text = re.sub(r"\s+", " ", html.unescape(m.group(2))).strip()
                if ss and text:
                    start = float(ss.group(1))
                    out.append({"start": start, "end": start + (float(dd.group(1)) if dd else 2.0), "text": text})
    out.sort(key=lambda c: c["start"])
    for i in range(len(out) - 1):
        if out[i]["end"] > out[i + 1]["start"] + 0.3:
            out[i]["end"] = out[i + 1]["start"] + 0.3
    return out

def group_cues(cues, spaceless=False):
    """Короткие реплики -> фразы (так перевод и озвучка звучат естественнее)."""
    groups, cur = [], None
    join = (lambda a, b: a + b) if spaceless else (lambda a, b: a + " " + b)
    for c in cues:
        if _SOUND_TAG.match(c["text"]):
            if cur:
                groups.append(cur)
                cur = None
            groups.append({"start": c["start"], "end": c["end"], "text": c["text"], "skip": True})
            continue
        if cur is None:
            cur = {"start": c["start"], "end": c["end"], "text": c["text"]}
            continue
        gap, dur = c["start"] - cur["end"], c["end"] - cur["start"]
        ended = bool(_SENT_END.search(cur["text"])) and cur["end"] - cur["start"] >= 2.5
        if gap > 1.2 or dur > 11 or ended or len(cur["text"]) > 220:
            groups.append(cur)
            cur = {"start": c["start"], "end": c["end"], "text": c["text"]}
        else:
            cur["text"] = join(cur["text"], c["text"])
            cur["end"] = c["end"]
    if cur:
        groups.append(cur)
    return groups

def video_key(url):
    import urllib.parse
    u = urllib.parse.urlparse(url or "")
    key = "%s://%s%s" % (u.scheme, u.netloc, u.path)
    q = urllib.parse.parse_qs(u.query)
    for name in ("v", "fbid", "story_fbid", "video_id", "reel_id"):          # YouTube, Facebook Watch и др.: видео задаёт параметр в адресе
        if q.get(name):
            key += "?%s=%s" % (name, q[name][0])
            break
    return key

class PageConn(threading.Thread):
    """Одна страница встроенного браузера: подключаемся по протоколу отладки, вставляем наш код, отвечаем на его запросы."""
    def __init__(self, br, target):
        super().__init__(daemon=True)
        self.br, self.target, self.ws = br, target, None
        self.lock = threading.Lock()
        self.n = 0
        self.main_frame = None
        self.page_url = ""
        self.sl_hosts = set()
        self.waiters = {}
        self.caps = None                                   # субтитры видео, которые загрузил плеер страницы

    def call(self, method, params=None, timeout=3.0):
        """Команда странице с ответом (адрес, заголовок, видимость вкладки)."""
        ev = threading.Event()
        with self.lock:
            self.n += 1
            mid = self.n
            self.waiters[mid] = [ev, None]
            self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        ev.wait(timeout)
        with self.lock:
            w = self.waiters.pop(mid, None)
        return w[1] if w and w[0].is_set() else None

    def page_host(self):
        import urllib.parse
        return (urllib.parse.urlparse(self.page_url).hostname or "").lower()

    def _grab(self, p):
        rid, url = p["requestId"], p.get("request", {}).get("url", "")
        try:
            if int(p.get("responseStatusCode") or 0) == 200:
                r = self.call("Fetch.getResponseBody", {"requestId": rid}, 8.0)
                if r and not r.get("__error"):
                    body = r.get("body", "")
                    if r.get("base64Encoded"):
                        import base64
                        body = base64.b64decode(body).decode("utf-8", "replace")
                    self.save_captions(url, body)
        except Exception as e:
            log("субтитры из сети: %s" % e)
        finally:
            r = self.call("Fetch.continueResponse", {"requestId": rid}, 3.0)
            if r is None or r.get("__error"):
                self.send("Fetch.continueRequest", {"requestId": rid})

    def save_captions(self, url, body):
        import urllib.parse
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        if "tlang" in q:
            return                                                         # переведённые YouTube субтитры не нужны
        lang = ((q.get("lang") or [""])[0] or "en").split("-")[0]
        cues = parse_timedtext(body)
        if not cues:
            return
        self.caps = {"lang": lang, "cues": group_cues(cues, lang in ("zh", "ja")), "vkey": video_key(self.page_url),
                     "t": time.time(), "kind": (q.get("kind") or ["manual"])[0]}
        log("субтитры YouTube получены из сети: %s, %d реплик" % (lang, len(cues)))

    def install_scriptlets(self, host, now=False):
        """Скриптлеты для сайта вставляются в документы этого сайта ДО скриптов страницы."""
        if not (CFG.get("br_adblock", True) and CFG.get("br_adv", True) and ADBLOCK.ready) or not host or host in self.sl_hosts:
            return
        self.sl_hosts.add(host)
        rules = ADBLOCK.scriptlets_for(host)
        if not rules:
            return
        src = scriptlet_bundle(host, rules)
        self.send("Page.addScriptToEvaluateOnNewDocument", {"source": src})
        if now:
            self.send("Runtime.evaluate", {"expression": src})

    def on_paused(self, p):
        """Каждый запрос страницы: блокируется, подменяется заглушкой, очищается от лишних параметров или пропускается."""
        import urllib.parse
        if "responseStatusCode" in p or "responseErrorReason" in p:        # ответ с субтитрами YouTube — забираем тело
            threading.Thread(target=self._grab, args=(p,), daemon=True).start()
            return
        rid, rtype = p["requestId"], p.get("resourceType", "Other")
        req = p.get("request", {})
        url = req.get("url", "")
        if rtype == "Document" and self.main_frame is None:
            self.main_frame, self.page_url = p.get("frameId"), url
        kind = AD_TYPE_MAP.get(rtype, "other")
        if rtype == "Document":
            kind = "document" if p.get("frameId") == self.main_frame else "subdocument"
            self.install_scriptlets((urllib.parse.urlparse(url).hostname or "").lower())
        decision = None
        try:
            decision = ADBLOCK.decide(url, kind, self.page_host(), req.get("method", "GET"))
        except Exception as e:
            log("блокировщик: %s" % e)
        if decision is None:
            self.send("Fetch.continueRequest", {"requestId": rid})
            return
        ADBLOCK.blocked += 1
        if decision[0] == "redirect" and ad_stub(decision[1]):
            import base64
            mime, body = ad_stub(decision[1])
            self.send("Fetch.fulfillRequest", {"requestId": rid, "responseCode": 200,
                                               "responseHeaders": [{"name": "Content-Type", "value": mime},
                                                                   {"name": "Access-Control-Allow-Origin", "value": "*"}],
                                               "body": base64.b64encode(body).decode()})
        elif decision[0] == "url":
            ADBLOCK.blocked -= 1
            self.send("Fetch.continueRequest", {"requestId": rid, "url": decision[1]})
        else:
            self.send("Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"})

    def send(self, method, params=None):
        with self.lock:
            self.n += 1
            self.ws.send(json.dumps({"id": self.n, "method": method, "params": params or {}}))

    def handle(self, payload, ctx):
        req = json.loads(payload)
        data = media_endpoint(req["path"], req.get("body") or {})
        js = "window.__babeloReply(%d, %s)" % (req["id"], json.dumps(json.dumps(data if data is not None else {})))
        self.send("Runtime.evaluate", {"expression": js, "contextId": ctx} if ctx else {"expression": js})

    def run(self):
        import websocket
        try:
            self.ws = websocket.create_connection(self.target["webSocketDebuggerUrl"], suppress_origin=True, timeout=30,
                                                  enable_multithread=True)
            script = self.br.script()
            if CFG.get("br_adblock", True):
                self.send("Network.enable")
                self.send("Network.setBlockedURLs", {"urls": ad_block_patterns()})     # запросы к рекламным доменам
            self.send("Runtime.enable")
            self.send("Page.enable")
            if CFG.get("br_adblock", True) and ADBLOCK.ready:
                self.send("Fetch.enable", {"patterns": [{"urlPattern": "*", "requestStage": "Request"},
                                                        {"urlPattern": "*timedtext*", "requestStage": "Response"}]})
            self.send("Runtime.addBinding", {"name": "babeloPost"})
            self.send("Page.addScriptToEvaluateOnNewDocument", {"source": script})
            self.send("Runtime.evaluate", {"expression": script})           # страница уже загружена — вставляем сразу
            import urllib.parse
            self.install_scriptlets((urllib.parse.urlparse(self.target.get("url", "")).hostname or "").lower(), now=True)
            while not self.br.stop_evt.is_set():
                try:
                    raw = self.ws.recv()
                except websocket.WebSocketTimeoutException:
                    continue
                if not raw:
                    break
                msg = json.loads(raw)
                if "id" in msg and msg["id"] in self.waiters:
                    w = self.waiters[msg["id"]]
                    w[1] = msg.get("result") if "error" not in msg else {"__error": msg["error"]}
                    w[0].set()
                    continue
                method = msg.get("method")
                if method == "Fetch.requestPaused":
                    try:
                        self.on_paused(msg["params"])
                    except Exception as e:
                        log("перехват запроса: %s" % e)
                    continue
                if method == "Page.navigatedWithinDocument":                    # YouTube: следующее видео без перезагрузки
                    if msg["params"].get("frameId") == self.main_frame or self.main_frame is None:
                        self.page_url = msg["params"].get("url", self.page_url)
                    continue
                if method == "Page.frameNavigated" and not msg["params"]["frame"].get("parentId"):
                    self.main_frame, self.page_url = msg["params"]["frame"]["id"], msg["params"]["frame"].get("url", "")
                    continue
                if method == "Runtime.bindingCalled" and msg["params"].get("name") == "babeloPost":
                    try:
                        self.handle(msg["params"]["payload"], msg["params"].get("executionContextId"))
                    except Exception as e:
                        log("браузер: запрос страницы: %s" % e)
        except Exception as e:
            log("браузер: страница отключилась (%s)" % str(e)[:100])
        finally:
            try:
                self.ws.close()
            except Exception:
                pass
            self.br.pages.pop(self.target.get("id"), None)

class BuiltinBrowser:
    """Собственное окно браузера Video Translation: Microsoft Edge в режиме приложения со своим профилем, под управлением программы.
    Видео играет штатным плеером сайта (ничего не скачивается), а программа готовит перевод вперёд и управляет паузой/перемоткой."""
    def __init__(self, app):
        self.app = app
        self.proc = None
        self.port = 0
        self.pages = {}
        self.alive = False
        self.exe = None
        self.profile = None
        self.closed = set()
        self.last_rect = 0.0
        self.stop_evt = threading.Event()
        self._script = None

    def script(self):
        if self._script is None:
            self._script = browser_inject_script()
        return self._script

    def open(self, text, search=None):
        url = normalize_url(text, search or CFG.get("br_search", "google")) or CFG["br_home"]
        if self.alive:
            if CFG.get("br_mode") == "app" and self._page() is not None:
                self.go(url)
            else:                                       # новая вкладка в уже открытом браузере
                subprocess.Popen([self.exe, "--user-data-dir=" + self.profile, url])
            return
        exe = find_browser_exe(CFG.get("br_which", "auto"))
        if not exe:
            raise RuntimeError("не найден браузер на движке Chromium: Chrome, Edge, Brave, Opera, Vivaldi или Яндекс.Браузер (нужен один из них)")
        install_extension_files()
        self._script = None
        import socket
        sk = socket.socket()
        sk.bind(("127.0.0.1", 0))
        self.port = sk.getsockname()[1]
        sk.close()
        self.exe = exe
        self.profile = os.path.join(DATA, "browser-profile") if CFG.get("br_remember", True) else \
            os.path.join(tempfile.gettempdir(), "babelo-browser-%d" % os.getpid())
        try:
            prepare_browser_profile(self.profile)
        except Exception as e:
            log("профиль браузера: %s" % e)
        try:                                                       # окно ниже панели Video Translation и по размеру экрана
            scale = max(1.0, self.app.root.winfo_fpixels("1i") / 96.0)
            sw, sh = self.app.root.winfo_screenwidth() / scale, self.app.root.winfo_screenheight() / scale
        except Exception:
            sw, sh = 1366, 768
        top = int(48 / scale) + 4 if CFG.get("br_bar2", False) else 0
        geometry = ["--window-position=0,%d" % top, "--window-size=%d,%d" % (min(sw, 1700), max(500, sh - top - 50))]
        saved = (CFG.get("geom") or {}).get("browser")
        if saved and geom_valid(saved):                              # как было закрыто в прошлый раз
            geometry = ["--window-position=%d,%d" % (saved["x"] / scale, saved["y"] / scale),
                        "--window-size=%d,%d" % (saved["w"] / scale, saved["h"] / scale)]
            if saved.get("zoomed"):
                geometry.append("--start-maximized")
        args = [exe, "--user-data-dir=" + self.profile, "--remote-debugging-port=%d" % self.port, "--remote-allow-origins=*",
                "--autoplay-policy=no-user-gesture-required", "--no-first-run", "--no-default-browser-check",
                "--disable-background-mode", "--disable-session-crashed-bubble",
                "--disable-features=IsolateOrigins,site-per-process", "--disable-site-isolation-trials"]
        args += geometry
        args += ["--app=" + url] if CFG.get("br_mode") == "app" else [url]
        self.stop_evt.clear()
        self.pages = {}
        self.kill_stale(self.profile)                              # остался браузер этого профиля с прошлого запуска/обновления: он «перехватывает» новый и не открывает порт управления
        self.proc = subprocess.Popen(args)
        threading.Thread(target=self._watch, daemon=True).start()

    @staticmethod
    def kill_stale(profile):
        """Закрывает процессы браузера, запущенные с профилем Video Translation (чужой Chrome/Edge не трогает)."""
        try:
            key = os.path.basename(os.path.normpath(profile)).replace("'", "''")
            full = os.path.normpath(profile).replace("'", "''")
            ps = ("$n=0; Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and $_.CommandLine -like '*%s*' -and $_.ProcessId -ne $PID "
                  "-and $_.Name -match 'chrome|msedge|brave|opera|vivaldi|browser' } | ForEach-Object { try { Stop-Process -Id $_.ProcessId -Force; $n++ } catch {} }; Write-Output $n" % full)
            r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True,
                               timeout=20, creationflags=0x08000000)
            n = (r.stdout or "").strip()
            if n and n != "0":
                log("встроенный браузер: закрыто старых процессов с этим профилем: %s" % n)
                time.sleep(1.0)
        except Exception as e:
            log("встроенный браузер: очистка старых процессов: %s" % e)

    def _watch(self):
        import requests
        misses = 0
        while not self.stop_evt.is_set():
            try:
                for t in requests.get("http://127.0.0.1:%d/json" % self.port, timeout=2).json():
                    url = t.get("url", "")
                    if CFG.get("br_adblock", True) and t.get("type") == "page" and is_ad_url(url):
                        if t.get("id") not in self.closed:                              # всплывающее окно с рекламой
                            self.closed.add(t.get("id"))
                            try:
                                requests.get("http://127.0.0.1:%d/json/close/%s" % (self.port, t["id"]), timeout=2)
                                log("закрыто рекламное окно: %s" % url[:80])
                            except Exception:
                                pass
                        continue
                    if (t.get("type") == "page" and t.get("id") not in self.pages and t.get("webSocketDebuggerUrl")
                            and not url.startswith(("devtools://", "chrome-extension://", "edge://", "chrome://", "chrome-untrusted://", "about:"))):
                        c = PageConn(self, t)
                        self.pages[t["id"]] = c
                        c.start()
                self.alive = True
                misses = 0
            except Exception:
                misses += 1
                if misses >= 6 and (self.proc is None or self.proc.poll() is not None):
                    break
            if time.time() - self.last_rect > 2.0:
                self.remember_window()
            time.sleep(0.8)
        self.alive = False
        try:
            log("встроенный браузер закрыт (код выхода процесса: %s; порт отладки %d; программа: %s; профиль: %s)" % (
                None if self.proc is None else self.proc.poll(), self.port, self.exe, self.profile))
        except Exception:
            log("встроенный браузер закрыт")

    def _page(self):
        pages = [p for p in self.pages.values() if p.ws is not None]
        return pages[-1] if pages else None

    def active(self):
        """(страница, адрес, заголовок) видимой вкладки; если окон несколько — последней видимой."""
        found = []
        for p in list(self.pages.values()):
            if p.ws is None:
                continue
            r = p.call("Runtime.evaluate", {"expression": "JSON.stringify([document.visibilityState,location.href,document.title])",
                                            "returnByValue": True}, 1.5)
            try:
                vis, url, title = json.loads(r["result"]["value"])
            except Exception:
                continue
            found.append((vis == "visible", p, url, title))
        if not found:
            return None
        vis = [x for x in found if x[0]]
        _, p, url, title = (vis or found)[-1]
        return p, url, title

    def captured(self, vkey, lang=None):
        """Субтитры, которые плеер страницы загрузил для этого видео (из сети, с настоящими ключами YouTube)."""
        for p in list(self.pages.values()):
            c = getattr(p, "caps", None)
            if c and c["cues"] and (not vkey or c["vkey"] == vkey) and (not lang or c["lang"] == lang):
                return c
        return None

    def go(self, url):
        a = self.active()
        if a is None:
            raise RuntimeError("окно браузера ещё не готово, повторите через секунду")
        a[0].send("Page.navigate", {"url": url})

    def js(self, code):
        a = self.active()
        if a is not None:
            a[0].send("Runtime.evaluate", {"expression": code})

    navigate = go
    eval = js

    def new_tab(self, url):
        if CFG.get("br_mode") == "app":
            self.js("window.open(%s)" % json.dumps(url))
        elif self.exe:
            subprocess.Popen([self.exe, "--user-data-dir=" + self.profile, url])

    def remember_window(self):
        """Положение и размер окна браузера (измеряется средствами Windows) — чтобы в следующий раз оно открылось так же."""
        self.last_rect = time.time()
        try:
            if self.proc is None or self.proc.poll() is not None:
                return
            r = browser_window_rect(self.proc.pid)
            if r is None:
                return
            x, y, w, h, zoomed = r
            geom = CFG.setdefault("geom", {})
            g = dict(geom.get("browser") or {})
            g["zoomed"] = zoomed
            if not zoomed:
                g.update({"x": x, "y": y, "w": w, "h": h})
            if geom_valid(g):
                geom["browser"] = g
                save_settings()
        except Exception as e:
            log("окно браузера: %s" % e)

    def close(self):
        self.remember_window()
        self.stop_evt.set()
        self.alive = False
        try:
            if self.proc is not None and self.proc.poll() is None:
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], creationflags=0x08000000,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            pass
        if self.profile:
            threading.Thread(target=self.kill_stale, args=(self.profile,), daemon=True).start()

# ---------------------------------------------------------------- положение и размер окон запоминаются
def _vscreen():
    """Весь рабочий стол (все мониторы): левый верхний угол и размер."""
    try:
        u = ctypes.windll.user32
        return u.GetSystemMetrics(76), u.GetSystemMetrics(77), u.GetSystemMetrics(78), u.GetSystemMetrics(79)
    except Exception:
        return 0, 0, 1920, 1080

def geom_valid(g, vs=None):
    """Окно должно хотя бы частично попадать на экран (монитор могли отключить)."""
    try:
        vx, vy, vw, vh = vs or _vscreen()
        w, h, x, y = int(g["w"]), int(g["h"]), int(g["x"]), int(g["y"])
        return w >= 200 and h >= 100 and x + w > vx + 80 and x < vx + vw - 80 and vy - 20 <= y < vy + vh - 60
    except Exception:
        return False

def remember_geom(key, win):
    try:
        st = win.state()
        if st in ("withdrawn", "iconic"):
            return
        geom = CFG.setdefault("geom", {})
        old = dict(geom.get(key) or {})
        if st == "zoomed":                                           # развёрнутое окно: запоминаем флаг, обычные размеры оставляем
            old["zoomed"] = True
            if not geom_valid(old):
                return
            geom[key] = old
        else:
            m = re.match(r"^(\d+)x(\d+)\+(-?\d+)\+(-?\d+)$", win.geometry())
            if not m:
                return
            g = {"w": int(m.group(1)), "h": int(m.group(2)), "x": int(m.group(3)), "y": int(m.group(4)), "zoomed": False}
            if not geom_valid(g):
                return
            geom[key] = g
        save_settings()
    except Exception as e:
        log("положение окна %s: %s" % (key, e))

def restore_geom(key, win, default=None):
    """Окно появляется там и такого размера, как было закрыто. True — восстановлено."""
    g = (CFG.get("geom") or {}).get(key)
    if g and geom_valid(g):
        win.geometry("%dx%d+%d+%d" % (g["w"], g["h"], g["x"], g["y"]))
        if g.get("zoomed"):
            win.after(60, lambda: win.state("zoomed"))
        return True
    if default:
        win.geometry(default)
    return False

def track_geom(key, win):
    """Запоминает положение окна через 0,8 с после того, как его перестали двигать или растягивать."""
    st = {"job": None}

    def on_cfg(e):
        if e.widget is not win:
            return
        if st["job"]:
            try:
                win.after_cancel(st["job"])
            except Exception:
                pass
        st["job"] = win.after(800, lambda: remember_geom(key, win))
    win.bind("<Configure>", on_cfg, add="+")

def browser_window_rect(pid):
    """(x, y, ширина, высота, развёрнуто) главного окна Chrome/Edge этого процесса — средствами Windows."""
    user32 = ctypes.windll.user32
    found = []
    Enum = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def cb(hwnd, lparam):
        p = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
        if p.value == pid and user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, buf, 64)
            if buf.value.startswith("Chrome_WidgetWin"):
                r = wintypes.RECT()
                user32.GetWindowRect(hwnd, ctypes.byref(r))
                found.append((r.left, r.top, r.right - r.left, r.bottom - r.top, bool(user32.IsZoomed(hwnd)), bool(user32.IsIconic(hwnd))))
        return True
    user32.EnumWindows(Enum(cb), 0)
    big = [f for f in found if f[2] > 300 and f[3] > 200 and not f[5]]
    return max(big, key=lambda f: f[2] * f[3])[:5] if big else None

# ---------------------------------------------------------------- F10 в обычном браузере: пауза, ссылка, перевод во встроенном окне
BROWSER_EXES = {"chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "brave.exe", "vivaldi.exe", "yandex.exe", "browser.exe"}

def foreground_external_browser(own_profile=None, own_pid=None):
    """Окно переднего плана — обычный браузер пользователя (не встроенный Video Translation)? Возвращает имя процесса или None."""
    try:
        import psutil
        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if not pid.value or pid.value == os.getpid() or (own_pid and pid.value == own_pid):
            return None
        pr = psutil.Process(pid.value)
        name = pr.name().lower()
        if name not in BROWSER_EXES:
            return None
        try:
            cmd = " ".join(pr.cmdline()).lower()
        except Exception:
            cmd = ""
        if own_profile and own_profile.lower() in cmd:                    # это встроенный браузер Video Translation
            return None
        return name
    except Exception as e:
        log("окно переднего плана: %s" % e)
        return None

def clip_get():
    import win32clipboard
    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            try:
                return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
            except TypeError:
                return ""
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            time.sleep(0.05)
    return ""

def clip_set(text):
    import win32clipboard
    for _ in range(10):
        try:
            win32clipboard.OpenClipboard()
            try:
                win32clipboard.EmptyClipboard()
                win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
                return True
            finally:
                win32clipboard.CloseClipboard()
        except Exception:
            time.sleep(0.05)
    return False

def tap_key(vk, ctrl=False):
    u = ctypes.windll.user32
    if ctrl:
        u.keybd_event(0x11, 0, 0, 0)
    u.keybd_event(vk, 0, 0, 0)
    u.keybd_event(vk, 0, 2, 0)
    if ctrl:
        u.keybd_event(0x11, 0, 2, 0)

def uia_browser_url(hwnd):
    """Ссылка страницы из адресной строки окна браузера через «Автоматизацию пользовательского интерфейса» Windows: без нажатия клавиш и без буфера обмена."""
    try:
        script = (
            "Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes; "
            "$root=[System.Windows.Automation.AutomationElement]::FromHandle([IntPtr]%d); "
            "$c=New-Object System.Windows.Automation.PropertyCondition([System.Windows.Automation.AutomationElement]::ControlTypeProperty,[System.Windows.Automation.ControlType]::Edit); "
            "foreach($e in $root.FindAll([System.Windows.Automation.TreeScope]::Descendants,$c)){ try{ "
            "$v=$e.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern).Current.Value; "
            "if($v -and $v -notmatch '\\s' -and $v -match '^(https?://|[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+(/|$))'){ Write-Output $v; break } }catch{} }" % int(hwnd))
        r = subprocess.run(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", script], capture_output=True, text=True,
                           timeout=12, creationflags=0x08000000)
        for line in (r.stdout or "").splitlines():
            line = line.strip()
            if line:
                log("ссылка из адресной строки (UIA): %s" % line[:100])
                return line
    except Exception as e:
        log("адресная строка (UIA): %s" % e)
    return ""

def copy_browser_url():
    """Ctrl+L, Ctrl+C в окне браузера: ссылка текущей страницы оказывается в буфере обмена (и остаётся там)."""
    marker = "babelo-wait-%d" % time.time_ns()
    clip_set(marker)
    time.sleep(0.3)                                                  # клавиша F10 уже отпущена
    tap_key(0x4C, ctrl=True)                                         # Ctrl+L — адресная строка
    time.sleep(0.25)
    tap_key(0x43, ctrl=True)                                         # Ctrl+C
    url = ""
    for _ in range(15):
        time.sleep(0.1)
        t = (clip_get() or "").strip()
        if t and t != marker:
            url = t
            break
    tap_key(0x1B)                                                    # Esc, Esc — закрыть адресную строку
    time.sleep(0.05)
    tap_key(0x1B)
    return url

def focus_window_of(pid):
    """Выводит окно процесса (встроенный браузер) на передний план — насколько позволяет Windows."""
    try:
        user32 = ctypes.windll.user32
        found = []
        Enum = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd, lp):
            p = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(p))
            if p.value == pid and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(64)
                user32.GetClassNameW(hwnd, buf, 64)
                if buf.value.startswith("Chrome_WidgetWin"):
                    found.append(hwnd)
            return True
        user32.EnumWindows(Enum(cb), 0)
        if found:
            user32.keybd_event(0x12, 0, 0, 0)                            # Alt: обход запрета на смену окна
            user32.keybd_event(0x12, 0, 2, 0)
            user32.ShowWindow(found[0], 9)
            user32.SetForegroundWindow(found[0])
    except Exception as e:
        log("фокус окна: %s" % e)

def fmt_eta(sec):
    if sec < 45:
        return "меньше минуты"
    m = max(1, int(round(sec / 60.0)))
    return "около %d мин" % m

# ---------------------------------------------------------------- значок, автозапуск, ярлыки, трей
ICON_PNG_B64 = (
    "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"
    "RU5ErkJggg=="
)
