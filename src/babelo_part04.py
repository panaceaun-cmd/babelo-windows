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
        self.proc = subprocess.Popen(args)
        threading.Thread(target=self._watch, daemon=True).start()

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
    "iVBORw0KGgoAAAANSUhEUgAAAIAAAACACAYAAADDPmHLAACScklEQVR42sT9d5hlV3nnj37WWnvvkyunrs45KmcBAiFENGCCsA0m"
    "OGFsY5zGYTy2ccRhsM1gezy2MXiciSaKLEASKHZL6iB1DtWV08lnx7XW/WPtqm7N/T2/O/e5c+8Vz+ZUnao+dc5+w3rD9/2+gv9z"
    "/ym4D/ikRoCQsHnjNYNTU4vXAbdC4Tro20W1f4McGBoMakNlv29Yqmo/XrmKKhQRnodUCiEFYv1lBdZahJBYwBrAWve8Nsj8F60F"
    "C5D/XFjrft8KMBab/4IQ7ufW5i9j8n9rBOtPWrBCItZ+x1owYIx7dO9JgBXuj1oQCAQSIQQSkEIgBEhAuJuDxCKsAZOCTjFJDx11"
    "iMOmiTvNXthp1tOkMQfhWYieAe/xLVtKz0zPPFy3+fuE+5T7xJ/U/yeEJv4PvIbMH42QMDJ8YGJpaeWV4H8faug2Nbl509Duaxne"
    "d4jK1h2Uxjfg1QYhqCCUckLD3UQn3Pzb/AOb5wnpyiP582Lty6t/ZkA4HcEYMDp/feuet+b5f8sYsNpdgiuKsfa+yF/D6iuvRf79"
    "2t+S+Xs2GrRxilb0oVRwj74CTzhF8IS7AgEFAZ41iKyHiVvErUUai1PMXjzJ7NQpllfmpqHxGJgvjo4Of2Vl5f55YwDen9/33zH/"
    "/1IAkQtfCyVQYvMLsix9N3L4deX91w9svuMuJm67nf6du/GrRa2BOEIkPUSWIHRq0JlFZ6BTs36DrQFjhBO6uWKUxlyxbp5nsVd+"
    "vib8dcGtW/AVwa4rCHZdeawV2Ny6rbHrN+WKslj3c2uwxiKtRWAx2pAmhjDUaA3FgmJ80GNsyKNUkHQ6hmYH2qEiTS2BJygXoFyQ"
    "eAoUgqLnrkBJykVstYTtL2BLCkwcqcbCJc48e5ijTz3J1PSZBrQ/X/SCv03s179r9JpH+MSayv//SgHuU/BJLaRAyU0vyjL9a/Rt"
    "ffXml7yca7//dUzefKOOPWi1kJ2WFXGYoVObW5nAaoHWoLP8UQustusWtW7txrl/u2ahxjpXa93XJhfWFSEZrLnaitc04PlKIQCR"
    "a8YVT5ArQP77a4eQNRphLBL395JEE0aaTEPgK0b7fXZNeuzfKNk1HDNSbKDSJqWCZWhkBIIRZpoeM3WPZy9Znr1gmV92bqfkgycl"
    "vhR40hL4UCpYygFUi9Bf9hgsCztawxSUZur8SfXQtx/iuw9+l1Av3V/1vD/qmS895DyCk8n/txXAWb1AD07s2FKfC3+f/t1v3/fm"
    "+7j1h77fDuzcZBbbyJVVI5Jehs0EJhWkiSCLQaegc0t/3tfZFbfsLNSun/XWWKccxj5PUEY7TRG5EK3R62e1XXcbFmuNsw17lWXz"
    "/Djh6ucFzn0L3JmfppYkNWSpwfcEI30+uzZ6HNrms31EMxq00Z15Fmfnmbo0y/zCEmEYkqUJhYJix/ZNfN/r7mF0bIhGW9COixw7"
    "J/ny4SLn5wIKIkYgkQikEHgSioGgXIRq2dJftvSXYaSqmBiUdnwEs7I0K7/8pYfElz/3HZrp4j/t2CB/4/z8J6ew9yn45FWH2/9Z"
    "BZCAkUpg9Ni7kON/sv2N942++n0/Yiu7N5rzC6h6PSWLwaSSNIYsgiyGNHECNxpM5i6drZ2rFqPXhLx2kObCywWINvlZnLth66x9"
    "XYjG5i925d+I3PqdApgrx0Bu/TIXMkIipQvcjLFkRpBqiUVQ8CVDNcW2McX+LYo9GxQTlQgvXmTq/AXOnbnE3OIKK/UmnW6XJInQ"
    "WYKxGqMNOsuI45Q9u3fw4rtfwcpSh6mzZxjqr1LrG+LI/CEuJtcRiAxQSOEUwXkEiS+hGECtDKNDlokRy0gVJgZ9Nm1ALy3Ny7//"
    "u2+KL3/twSVJ81dS9fF/cMfC++X/bmwg/rcjfIG+6cabyocPz/xlsP+eH3nDb/0SB152Q3ZmGW92McGmkiwSxD2c8GPIEkGagk4s"
    "Zk0BUuuUQJt1y3aue03wTuA2F66Lmk0uZJtbuvt9wdpzZj0IsFdHg7nCiDVFQCCFddG5kBgLSSZIjQLp01f12TJeZN+WEtfsCNi/"
    "2WP7uGR8QFAtSc6cnuGDf/I/OXdhGqmg3WlhTUamMydw54uviiEsnqdot1rs2rmDu17ySh594Bu0lhaoVSqMVSQz5R/mgn0RBRFh"
    "rYcUCg+FJxS+EPhKECinCNUKTIzDto2WiX7LxJDPlm1kDz98yvvD99/PqYXjH3v39y2+92+/+MXe/+6RIP73hC/0YGFgcz0a+9Se"
    "t7371nf+wfuyVd9Tz1xKRBZJdCSIupCEa8IXZClkiSVLXdZjtcVkFpsZZ/GZXhec1e5RrEVyWjs3biwC97y1TmGuihRzYZsrCrAW"
    "Ka57B5MHexarDWmqSVJNZixSKvpqZXZuHeTgrgFu2lvm2p0Fto0rhmuSUiAQWDINaQpxahFIpqYu8Wd/+rc8+OCTVKoVsAat19JK"
    "m6ekZj0LEThvkyUJN918OxOjW7l8/AmU1gyWJJsHynw9+mlm4mF8NFgPicfa//tSEShBwRMUfEGpCP01y/Ztgr07LEMly+Skb61M"
    "9O/91te8T9z/tcfHJxffPDv38cv5kaD/P1EAJaTQvrH7k+Cm+1/5gT/c9uqfuDd7fEp7M/UMYkWvLYh6kISCNLak+VmfpaBTi05z"
    "wevcsrVxwte5oI12gl/L19aEt56bWeSa1edRuM1/bm2KMDr3INp5jDx5N5kmjlOyOAUsQeAxNFBk22SNA7uGuHH/IDfsLbNl3GNi"
    "MMBT7ghKMkuWkQenkGmXqRgDaWYoFX2EzPjYR/+Zv/u7T5IkhlIpIMv0lXTW2tzTiHUFFNbgKcldL34tVQ3p0jSD5YB9QyntwiH+"
    "6zMvQZBitQfWeQGFxBc+vvQJlKTgSYoBlIpQLsOGMcGhA7B53NBXUmzeKbO/+e/PeB/4o09ctMG5V3fTjz9n/18ogfq/Fb4Q2lq7"
    "Xw/d/c13ffSvN9/+g3dm3ziTeCstQdpWtBqCsA1RB6KeIAohiSGJyJVBk8UGnWpMmmHWH1NsmmLXvs4ySFNslmB1Bln+9dqjTvOo"
    "McsfU9AJQicIk4KOMVlKHMZE7R5Jt4cUGZPDAdfvHeAF1w1x13UVbt1p2TmwQDU9j+3OcdctG9k0UaPTyYhiiGJIEkuypsB5Tr9W"
