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
    "J7j6m//EPz5ZZv/WJP3pIhemllhsD7Au+iStt1+Hc/v1fPLEV2j72Tfzz08GOPiM5pMfdskvLPK732tFpaJoafd046QmWrnlZwOM"
    "LOXY2pIjFFHcsKViZjbbuYtcPZhHOzcxX0gye77E+29yyCyssC4c5LtXU3S5JfbP7qB98y2o4I9RoiMbaYNLx2DPELqpgr5aQMnI"
    "GddGDWhIuejOt8OTx9AHxqFVaksisOrP7Zo5qY0grnSKyf03O3vR08bOLpwRnNXBatXoWQVnNPqROWhLopfnUOWnsG7/JXjbOmgV"
    "qE/GevsjZNSb47AhgG7di1LrKc7WWCl51JwaF0aKRKS9TGC6aAtW71oy3dvYsf9NVLvb+dK8pr9q0R6COeHoFCEvAd5KPexpNEdJ"
    "rGYe/lwC81P4ItIjUlRwdY4Hd9bxTIOxy1wzYVGKtoxnwiNPGmfkp3D1taZa8YgmAvzNRx3UeAElMYS8d+Mz5f1Nn51Mf5FBZ3VV"
    "prLAmz7sPlaDiao/1X6ipsz4QZmWU1SdnMn3srSwSNva3WSrAZaqDgNDA+zb34tnx3G9BK7djOfEICQtm0mIthiWqxWIGVn1eDxK"
    "cyhMezBEq+PQYltEbItE/e8yU0vWqoi5yOAS+Wmo7XGbG2M2W5pswo6ordlsbnUYaA5SwOHKvOZHj2WYvBrGoQeyo3T1V7h1yObS"
    "SIl/umQzXg6QLQXIT5XJPXuGwsgi3sQ0d+Ue5s2b8gysU/zs9hn+03VjXL+tiGV52DpLIJoms5zl5/6llxOLLtNWnEwJBpqr7N3i"
    "y2besbXCPddrPNkBw0m+dSpJd3eFhZFx+ltrzJU9MxHTzQxBoMV/bNoC7/h102aow5tkDpHfWCcyOxtd1N67UJfG8R45jVq0saQ6"
    "LPB9l9izx/gs7AnCWIMMV2eck7cVV9Ies2PQs8Oi+piHJS70cBmG5uCefvTiOCp2CHX7r6OXv4o+cQTdFUSJG+ypwK4tKOfjZh+e"
    "H64QanUpFcq0BMvMS2BqJ7BjKdyBAT5xf4R7tsCfZDUbXBmXKj2rJmE3mL/RwRM6rBiihCXCc6gnqb4mXt1La2XUmr1Fj+2pNHde"
    "v55SSQonflJvFoCJavwFYby/KYwZ8Nx8x3zR5d47YnzywBJfejGI3RPAlUpaI11oaPE1thIpLQv7uCDNXJpCGc6XIV7ASEa+oOCk"
    "5fFAMMjxTIwoSbqT61nb7PGxe49SnD3EzubLPNXSwYK7hulSgtNTLWQXRa0ijKdcM1lHV8KsaQ5Tc1txi8JbKhDVZRJelUpZm0Je"
    "TdSyqRLULgEJLuvhm2zi21zX7ApSHJYC4FNL/uW0y1lDe5+QFE9ZnHhojKVDo2x8V5KOJov/9N4Q4/kQr4x6PHwMbtyXwl1Z4PKF"
    "BVJN41jdnbgzy7y78iPee3eU6tFpgoO9/Ns9J/izC5v5wrOyEFyCQZvF+Sgnxro4MQU7U3k+fluekmqiXeWYHx9m0VpLQFi2YYdz"
    "UxFebfW4rX+FD91c5vGnw0xdzLJucB1O+CRe6hYs0XSy1qErMbBH0PGLqJSsdgv2vB3v3Dg8egJVstAybfs2CxXTWMOaK4ICaU00"
    "pnh5pR4CGfsSdotUTxXMPlyl5zeEcO3izgu8ZcH3ltDRKOrOXnT2MkS64F2/hxr8Cnr+B2hpuakFUMH1ELjTKH0tjVVoW6PILtTw"
    "3DIhr0KqvZuV9i6GboryxdsUXy1BvwVPl/wBBStVn615bUJaI+YX4zew52phyLokmOHzWDA2x/t/UZEIBlhJVwwdW4xfvL0xf9/+"
    "fXZAnfogUKksJjPnoKr4k0/FefilBSYWu0w+agpmjZ7R1dOYZQHU2+h0CJQMlAnAKcsf51MoKWYsuBDW/M7azRy5PEvr2ElaW4Ok"
    "ujcTJsbm6QOkek+ZUK21o5XT2+/l01/eZPKPYDCAyi7zzoF5bmnOMjcV4PIVxcy8wnOaGOhTDCaztLNEe7lsQpzmiCIqiXQsSjgR"
    "JpCSoRgyeC1EBY9USPO2nM3UikewponUCuQWM4QrJVK1LFdHK1hfyrDuFofwvh769ArvGSpz94YAR4/OkC1r+nrijE27BJcWaYtD"
    "z8YigfQyxy67zGdn6e9J0R4o4ChpthGgpEwgGuYbTwexyh7RO2I4d95J5l+e5srRLNe9524WDwTodLPY0uNYLHP4RBvJaoDbbx5D"
    "5XZQszIoax3Ye+Hql9GDH0fJ2KzQDqgJFPssbBpEpe7AO34YLp81lAU9JzUrYS5ov8VyQVjA6v/l6z/AJLnKe3/8c6o6d09PT84z"
    "m3NWzgElBBJIIEyyCTY4XYzjxca+zgEDBmyML8k2yWQQBiQUkISyVrva1eY4OznHzqmqzu95T1Wv1vf/PP+W+tmd2QndVee85w3f"
    "wPaE5mMFzaqkiY3oL6e6yBbWQoqjYx5r90PmDpvq9zycSXH1sNA/mESLPuTNW9HlEbBOwO5fw8quQ499wywIbe32SdvlGolEneY2"
    "eOzpZVJRj83pJiabW6nubOLzN4JkWK22cD7FFEEmyZoVQQWYlCOI8JKOyKKXj2UDmA0RdGRkAwQKFuLSmGSOt9w+QL0uZZ+P8fE3"
    "gHzs9/zl77L4LVtSBj9tMPWDsqhWHVpao3z6tyze+mdLWBva/XZKY7jWOAUaH0uVGcwdZNAmG2VGqHtiGVXUDMYUX5zW3LEtQsVa"
    "y+Mvv8I1MgFdt4lERz9r+uMMbRygWE8zu1Ikce7nvOMKj5fH2xgeyZJ2Pba0KnpUgZRdYtMVXTSvidPDCAOzM2TKURLJrZieYEJc"
    "RiS0h2T3+NdMgHCiJC2t1aiNlwjT19bsM5YkqIlGSjKGFw1To0y95KHyVcKFRTx7HLd2Es9apr24zBAlcqviThvl0ESV/hSs29OC"
    "dfUgzoFRelrLPD9SIepaHJp26AyHDSlKQqtlOdhJRShaZ3G+leKpPOVslpHJKpGnj3Ls5FVsji9Ro4KtOknbIfITmmPPT9BldWLV"
    "wtTrFSxxC4p9E0qPoOPXoiI7hL0OmUVUphnv8NdQTGN1RPBequHKmpH7PAXqFBTabQanXP6zCq8aA+JLukDysZRf8y4M24rj361x"
    "7Z9ECV1fx33KGK5jY+M9OIx2U3DHbaAnoN6Gbn4AtfUGqHwdzeVmodWnFulZUyFbrlGdWaUzHiEbTxFrjfOb+yzuaPN4WjKmkOL/"
    "il6opxmTyCkL3mC5Gos8iPom3/cVkV+TBvZTIMuycKdXuP3qKlsGMywvV30zGZPvS+T3AW6yKcLhsMn9XcdP78xJINxZ7ZkTo1hy"
    "ecsbO7jvZ+M8+HIcuzdpvvY14fngCGmoCBslgaC9agoqIelrjoZ9+HgoDx951eUzu4c4/NIA9ZN5tsydpSlSZc26dYQz/VSmJ6hm"
    "Xc6fzHJD60O86+Z+Jnb38PODNfpqC2zdsYHYfd30Lh8heXAEagMwdBv1iEctt4ien0UNj6MWV9F5QYZV0NKnlagWdK7MSSeDQTmt"
    "YjZK0I+JGHa6CdWUINTWQrS/C/o60SLh0XMF9i23CqfVIHPX51YoDZ9FjY1zS/c4lfNnqVbyRJ85Qj1vUyr7WrH7bu5k0yMlpkct"
    "0qEYSoKLvUos1mRStPrKPP/xuQpv3mZz2VZRuc6yvnkRZ7ZAPJrBC1dpbSoTcyJk8ouko5BaXY+3NI/VcQW6+1pU6QRe9klUx1tQ"
    "oZvRLKOnfw/VXEDJ6z8sfX9lBqWqWeEIdGdfhMhhl4cKmoeK/jKSkq4hAGe6BdJmF0y6VMjDoiD2ZYf2P4gh0ETxpPMWBU8TgkeP"
    "4FWLWG94P8Q6wRO9na0Q+hTC19FuHsubpDnjsnq2QF+iRl4KPfEF647w60Mix68YsoR3LS7zMrVVpggXvIb0rc0gygwo/E6LL/wY"
    "qKE2hhcmJfGN/MiO8Y57mg0uRvytDAa/Ef1ln2jPSJKPjozS3JyhKZ3GcVwzG5DoLR0k85/sLzfMp/93G0+9VQzghsxiMfZkDbVV"
    "g6cIFn4jPQpwRuY1F6Eeh+NiCWQrXj7m8fP1YawNO6kdmeJnhxbIL63w4Xe1MdiRYHF6hbnxMj1NGRaXq2zrgRtiJ7j+ygid19xA"
    "a+sUoQd/iLOwhfotv4qKL6CGj2Adv4Cez6EFJC9AKEdON7mrEvV9jqsKaMQ+H0iKTREwk6jhwkoNdzp3sSYSUpzIFRkohghwtqaw"
    "uptRa/oJbd5keL76rrtQHWvRNYU3M4o7cgwOPkHH9HE2rIHDJ5bIjUe4rCNMUpgSsRir9Tohu057KkrVqXL+TJ2lHW3s2DcDTR7X"
    "OxdgvJuO1gouZRLRFVLJBB2W+KQfIFJdIqrXQOxyCN+Czr6AFROrXJEalMhYQXdsRHU76GdPyADcrJWQeM8NeoSviJE75PLDwy6P"
    "FX0xXfEmNpTIRk0nHwhrPqdEh9HQMhmeccl8s0bovWF0WFxZNEpIGLMhrAPn0aF/QN38h6jma4xtqZ+jiLfWJFZ/CaswCyMjbGrq"
    "xZGWZaSVG9Z4bEprzjpCx1NIgS4LakVEjYJhluncyaqWCC+L3kAUgsjfSImCE0IWrpetMNhf4LZrN7OaFVy8Z6LvxQJYrkfdId3U"
    "xBe++DU2btrEb/7Ge1haWiEcsn1ckKDltDJwmlKpztBQE3/+gUV+/+Nz2Gv7cQUwZHqqAaDo0oUvVzGQ8jFRNzBYc8uQFz5E3eYn"
    "L2ruum4zzz1+iMLMFPVyK997aoW948dwSiHmVmX7RejLJBk5OoG3YwNX/vLNJFeewTtxFueuv0VdncI6/F148RR6Vkz9ZKEnjP8w"
    "quJrn1ZdVNVBG8KDX8NIKmhUMy55yG8z9X3QGxYCjel+NQT3zbUv4GXzqLFJvMMHhJGC6kqhNg6gdm7G2rAF/brbid75XrrnlvCG"
    "D5L63E95W+IoZStKPtZKVTt4uoIdCtPcFKXuuhTLdabPeGzbqgi5q2xc10LxXJZIeJVUdJFYspV4NE7c07R25AhtaIOhGhRGUS3r"
    "IfMb0PSriL66RHplbwR7AM4+BqfLeIsWSoayOzxCm5tZfAIe+UGWF8XqyRK16YsH4/9UhjPtUO23Q8W3aSymyBx1WPctTfj9cexM"
    "GU9sbkTOrh6C8QKc+WuQnRz6U6AftFSz86huFz2fpSsySTjpki1bFGPt3LNZhrmKUfHCtgM9NKWYNetdilmJ3JdidhqRP8j9GxLA"
    "5mgXkomocE3xpjc10ZqMMzGVI2T7BnY+1NiP/vJ1i4urPPv8fg4eOs4Db3kjoVDIPwVEKxSBNfhj4lBIUSo7fOi9/Xz7p2d4eSSN"
    "3Z401kS+vNglw+SGmpiBSwSnhERfOV9l80Y0uklx6pDL3qujnOnoJ3bkLE2JEMNLRZ59ZZRbdnXR1bHW+HtNnjvHtXfu45ob+9D/"
    "+SG8u38f9cBnsTmHnvsyerVgpByNIoEjCnAi9e6iHA8tJ4AoVwdoPjm1ZDjmCjPqEpdPHzvi/9HQgxIOglxbmf+I/pbZ1HIiiMSN"
    "zEXEQafooosFrNWzMHYe1fc4qj+FGhhA9+6Afbex++tfQR+fovbIf7D6wo8oCy490UYkookkLMpehGqhhleokR+xad3pkmmvsvNI"
    "gVqlTjKTINlX8E8sbWMLmco+iBLpjmoBIq9Hh0WJTsK82OYu+f7Os2fhfBZWbazdGrXXxu7pp/zNKof/fY7jSrSQNAuiKH2JbPpF"
    "VYgGlEaYUZJ1zHhwpiZpoqL5kEu3VYPfyWBNFtGzVWgR9omFngpD+3eg/yQq9AmwrgTdhtYHoWWK5Du6sZ/Osv7gOPHOXob6Izwi"
    "/sMyeIvAeQdW6pgJpp/LBDdHoAeNtqcPVvIXWGMDBPm/51SxrSnefs9misW6wY0bW5yL7U+N63okU1EOHjzGzPwynrfM17/5E37r"
    "19/OqkGESbYQbLyAQum6mlhzlH/9i26ue8c4XnUdSpTdHMuPkgb3HWjwycUzRg5BUSy4A0nbDAFMfAg0hYrF+TNQ2raBzFGRHpxh"
    "bqWMQxPL5bjRAF+YnueOGwe5tm+R6v/6FOF7P4ja87/R3izUXzEbRFVdKFegKj5fwcJ3hWLpGmEwyR1N+mheo7wEERs0zADzd3/d"
    "N4ZnvhiaBB3LcS+iRMyh4In/sa8tqEsaK6fROQe1XMcTQap5hZq1UbIeRuexOl+G9i/hdPSihu4l8ge/Q9c7fhee+jTeie+grAiE"
    "knhW0bxWyy1TX43jhpPYapSunQncsTKqLYy1TSAhYZiuo1t3+YRzq2KSDKVzILLxai1wBK0n/Q6JgN2qFt61FtZGkercSPZTqxz/"
    "rzkOWD4FclF4IJfohhpKZCMKiPmA4NlM61sI8FIPKBnqQCaqSJ13aPp8Hu93B1B7S+iJWeOdqtIWeq6GSuXRbc+j3DNgbQRLmAqr"
    "ePGnib0uw/buEmvDirK2eGbW4Y1dNocEJl2Ck2XIScSsBYtQFrmf2r224BueN9IBCgo7k/4sLXDV3hpX7mhnZrpgcmBZvJduAFMT"
    "KHjmhVco5BZoakrzze8+xPVX72TLVtk4ZUIh22RB/uBMLIEt47F1xWXt/M475/mnL49hD601qFm/omwUv0EyKa9VwpZ0Phqo0oBt"
    "pJIK3QxLZzXxyzs4Vw6zKdpEPNGBKhaZz9vMrRa5eRBurF2g8sdPE77hDtT7P4h2HgO56flhWF5BF8pQcdDS6RJzbLMJXLOogrZX"
    "oPkRKEMEj8bA08SZRgkT7FnL9bB27PRNv2fnsISsUyqZa28ZSkFQg5mGRDD8M+AxqSOEjaTwOsVAwsbqmIS5z6FbP4fX/27Uu/8c"
    "Zt6Dd+yP0KsXsNw4KuSYSXd4PIs77eF1yZwpid1UxCu7aFH9HVwjFDjU2u3oTA/akxaN5DUDRghNuz9B66dRoonkpZF2o76+E6ur"
    "D3UhSe7PT3PikXlekWyj7suhmMZiEP0b6/4iFsh0GrXQI31MiQRfMSSedTWtYm7tKAZOOaT/cgz1+9tRN29CrRw0QqwqkzSYYaHk"
    "Uf8FuvpzlLDnW66C5mvx5p8gMniGWO8bKTsFrGKUpA2Pl+F4AU5LdJG8S4ZejSmrVCr+gMJvezZSIFlcJvqLLIiC7DgPvKHTAAeq"
    "Ncd4WUvE93v+/hDMtixWVnO8euw8WhzY8wUK5Qr/8Y2f8Mm/32QuhmmVas/4CARAaNNRLFcc/s+H1/DDRw4yutKClWzGE3y0YQwF"
    "V1MWg+kKSdrQmE28xkvQMtFugunzmp1XJDjhKtaQItnZTnO8hdHJYbYmCjywMkHxa0fQa7qI/dHv4579GkqkNWQxrmRhbgWyJRCi"
    "kkA/ZeFL3u/3ewM9Uf8PX1D3NXeIRubmN4iDA8yyidQdqve/mch3vucP3nI538F6cQEW5nH/95/AqRP++5VBkX/IGJFrg5qVk86w"
    "Bz1fhzAPqhwOCo9vQPZBWPtxrDsfRy98FnLfNtgqJb8nUsFaXUGrCCpZQff3gtcKvS3ilAFDEbRdAnczytqNkhRbHPY4COpRVH0a"
    "QutR0oQZWg9sQz22RP6fHuPMsQLHbMV4SZP1/KJXllDjOjQqIoMFMsE1sD+Vjoyc4HI0yD4tWkrUDwlVJd9WrM17xP/lKHp+B9Z7"
    "pCMxZZSNdeQanz9g8Plh9LMHoP4Mqm8DavNaaMvh2U1E+AUfFEkTdTnnix6npWMiquFCXZNtKpsgOA0uLn6D/QkE3s2F98zQzC2X"
    "SLfMce8d21laLhr896XRX4Kg67g0NcU59Oo5zo8OG+1QUbCol+bZf+gMjz3+HHfcfqPZIGHZPdq76CYohJqyTLFbk/zjR/p52wcv"
    "YMW2+Cxqk6MKWSDIIyT6X7QtDNqiQavUbIAWWM5rUnkLHc9wfuQQKwuaDmpUHYsPWPPYj5xnaWaV3s//Jd7hH0B0FuZihgIlzpoG"
    "/ZYtoWXsXK2j3AY6rwH79G+veWlBjh+AxS/uBNMeVNI5s7Adl7m1Q9Q+9L/oLRZJNjfjtreBPNetMy+/sP9lon9zwq+1DIciKCYa"
    "Kyn4PUEvI/i9TjBsDEOsAjMfQneeQHV/Gt1xK+iDqNoz0HEUVYyhMwOoqGzNLFZlAa1lkQun9lZQb0NZu4ALaO/LoI+ixEu3Kg7C"
    "IkDcgmXtoz63jPr2Q9S+f5ozs3ACxWRZOCjCuZZWuf/yG06R8t5MCtQ4Gg30RQZEEjWFEG7SIc2qp82pIPorba4pc4mLYfSzx9HO"
    "NNz/Tlj3JnG8BjWBkrysNo+ONlN/JYY+eAE7fRr7tiuxrltCO0us6YlQUh47nTo/KYu7tkQNyTWDU0Cif2PqKwusAX6TyG9gyT7I"
    "zV2a4M43x1nX18z54SXzJv3o76cxcpI5khpoj/2Hz7C6tChAXVSig8WZE6RaevnW9x9n317R/Uyar5WcvTEZNhlNWJHNlnngvjW8"
    "4bszPPTUJHbvEG4t6utvy2WULxTE6GsMHL8ekH+WlCgntqAi9wfVRTESjzI5OkylrYnpWoV3ZhbYeuEUs6OLRO+5ilA6gXP4ZVR3"
    "Fzq3hBJ/2mIFwVtogbUWalAVjnEwBZTDSKo52b/yp7wW+Zx0O82988uVBvmpEf4qWvPf8QS7pmbIDKyYDaCFuSbvynGwo2EupJJI"
    "w7FLAo4MDg0g0J+pmBM4mC+YGUNwMMp71pIeJ12fINXaDepVdP1zqNDvAjegE7eiEiJsfhZVPwWVs4YTroXFlrwe4jdIGweqI3jL"
    "/4aqP4YKldCrHrpjDToRhuQbUMUBKHwP9YWvU3mmzkjO5mzZY6aqWTHv31/0WTkoJQ4JlEt45A1doAZC0u8A+W0h0ViXCxqPKAp1"
    "baRHJIgtiHS7VqTq0qsPo+T4euZfUbUdqI1fgvDVkJYz8GGsLZLfOFSmW7DGl4mOxohe+TRqYgSdeA+J7jy/nilh1Tv55KIysGez"
    "CWTxS7JmsD8N5GejFpANIO/ERQtl0J3mXQ9spFKp43mO0YExRXCj++N5ps25uprj6KkRyuLtGduKahqkPjtOdvECU+k2fvSTJ/jV"
    "9z7Ayop4idl45iSRda3MqSfrqV7XfOqvtvL08wcoFZpRkRa06POZaC+LT0A1jby7gbcILqh8maBaRUt4HhKpVlbyefJRmwRV3n7h"
    "JNWpRSbdKrtefwfOsSewRNRqfBmKVd/XrCjcDH/hS/6vRNLCyFkIAs4Xw5UFKU9fLQ6ssvJTFbmfF0sDvxiW/6X8n8/mKC5nqUor"
    "1e8ABEw4C2ybfGu7wTpKPJZD2NQNJm0IgtSlkuISwELaL/yFYyvdsKQIxS5BWkxDzgACyt8F3i60LvhKFvJDUtt8yqZOo8sV1Op5"
    "9NiXYfS8b5sgRaqQeIX9IrWBdTnuC6+iZj6HPahR5zzKVYvxrMeFok9YkuZKo9/vb2sQmSqpcy9IKheINzem+aaAbEz7hQ8ro/xs"
    "TVHSPp7cUZpVB5I5RbrNJRIMXLQnuDop1H5horBOb0bHZgjdsETsFwkcaZ22daGqVaaPxyj19aObUxyZtNiiNB9OK/4jByONi+of"
    "R/9P/h/IOZhuhYuXW2LNhho3XdPLwkI+IMI0Wp/+CSCnQTwe5cjJYYaHz1Ep1qFjPTrRg2raxOLUi3QOlHjkF4e5/tq9rBkaolyu"
    "mIJYNo/QHk2QE+JJrsymTa388e908Gd/cR57cDOu5J7G4ELGzv5CC1ZRgB8KVoxARGQDCA04L13BDIIrKIfKXO0tsH1pnBHXITaQ"
    "IdLdTH3/SWhOwnIOVXLQxZp5UqmbxS+RX045s1bDFkoMd9vSUCrjuXk/jZSDT8YDwoe/xP5W/m7agCJdKe1R4Wlkc1SKUnz5p6YZ"
    "jgdvJdHRRmD14XeHgtPE1AIBLMWcCnK/JJ+QTSCtX/lxEsjkY6kPyllUXZjqLwFzKHUVWjoD+nlU7QxkY6h6L8Sk43XKGHQo+Rni"
    "KyyBRo6wNim0O9C5DNROY51+GpmWebMhCksuS3m5HcqYbc9WtV+SiFCCYDCDFF9sV+V9yN40g7CGLpDk/Y3NLKlsxYELeV9gSqaq"
    "ps4K0nAZOqZFrlMqiP4Qums3yt6MN32AyqGXiWysEupfg7WhSCi+hHuygB7qg9gKo2WPRaebXNbmaxNJE9TydUjWNL1RaSj4ej0X"
    "252NFmgj+juOwZZ4K5M88MFmMk1xZmeyhowvcwQz/b34p0xGPY6fnmR1YQ5CG7CbN6JDKayOq9BOhfmJcaLJFn7006f5499/v6wh"
    "c4pIriz9c4mgBv4fgny+wh/89ja+88NHOXZuFqulB8+R0akUhxJiA6lVyQUaBaikVHJxZVGGFcVVaItkMBIa+TmurM0w7bmcx2Pv"
    "ZVugOo+qldE5C1WoocX8QDRLSnV0I+1ptDDiYZQYL9/0VtQH/xGKRVR2FVYEGjCDNy8wiXnU9Bxqdh61vIwlwl4rKzj5PBHtEF5Y"
    "4NjJs/Tu2MuGK+Rw1QYi0tjLseYW03GvKhGosk3ZY4ZPjSJACmdHG1i4gYY3ELpmIq5RK4KuFL+2aZHaQMtCtptAPY2y/xpd7kEf"
    "/y/UeQ+95LtGWetbDKdEb4tAex0lSb2QX9o7cUfW+S6f23tgUOT9ynDANXTeuZJioqjJiXhuABpoNOsCX3FzEhqYVAPGJTtBhCAk"
    "N5KHbGIZUImWpuSIRjUtZJEKiYiQIlSH5laP8AaBntrQH0GFB1CkcbLdjM1dTWdyhuovjuFZXXTtSRK+bhGvZxAd2kS56QJ5FWVM"
    "HDTzmiVPiZuoCBVgyQ6WhW7y2KBKuYj+lPGd5L113EoROzbDL735erMojR6pSfr9To4x4hMtNNumUqlyZmSKlcUVdHIvrpLFZ+PZ"
    "6w0Da37yG9T1AZZnZ7hsz2ZuvvFqcnlR+PRbnXI/G6mBW66R6mjiU3+7izvuO4yqCeq+KbA7ks7HJUwyORlMauQb2WrhEYS1SeUz"
    "Ir+hI4RqSww4JU4J7UHQB/1d6OyUDzcxqU/NuNiYnL/imAmveY9yryIhrFoJr38L9ff/PbGuwYv7wuTwr/nMXPzYlo5YqUQsl8Nd"
    "XiG+sMADy0tcqGmauttNA8G852CGYtZDUxpH0sBq/SL27yKrVPZ7gC8ynzNHh98YUEXZ+NoUt353zIX4NFTLYHwVDqPlXUf/GFX5"
    "d1jI4o0rlITsIysm5dGbYqjrM6jr9sHiGvT8AsruMSHdYhA3mUHNFVAjFnZIySUxS0dU3yRIi7yNiGcYQK9fIpnlJI062YfGIKNh"
    "iSSBSuwlIkqzNwaTnjQulBGVEoG3Hg/EQHBgvSLxljT0liEVQdUttOpHexlmZrqZqEpGl+GZ4yVKy1H6Xpxlx+Yqgx9oJj60hnVd"
    "OWJNvqfTIopVUf8wx6US0xM8STjlYzmnG+ewwQVJCV/H9hzc1Tkuv9pm9/YepqeyZpLrSdJuIM9+e0IAb+l0imdfOsKLzz6BCrXQ"
    "vn47LW0ROlqSdHU00R5vpiPeSXebQ1dPH50drdRlshqcIrLYzLEvF1FO9jAsLRW47da1vOcd5/jKf45i96zxF46/616L/KY4lITT"
    "8lM5SQciIivvGZskkTFuqS1QUxbnLB9/lYxGcCuSzgmQq+4XvCJSJn1/gTiY9EfGWkFXZ7XM2a41NK3k6OusYYkLzSWvw1yLAALh"
    "F6wWdjKJTiZRPT1mQQieUp7yEytiJBhgqKQFVq249Gzawl0HD5Gcm8GansFols9MoxeEgrgAywtY+QW0U8TLVbGKLpZ09OT9yo8z"
    "sBCBFkhaKBPPOUguQUaS+s+hOq9B938MXvgAqhIyRHbdbGFJyM7V8H48hxcuwRW90Hc1SrXCydOmXataOtFHp3GWleE7GPEsywe7"
    "xl0f3l8R6mugACEvSd5fHG1ONbPBDYI2aLXLfbop6TOZJF2Wuy96obtaYd/tIZqGFGpAiswq+ryDWqfQKQ8r1E21rjiVa2E5GaE0"
    "O8czY4L0a2Y2FGbsaBt3LnVRGejlkTP9hDdo2tZBT5MvYyjB0UwvG31/eaVSvZiZgJBcJfL70d9c1co877h/yPT3pXjz688g/zfh"
    "z2/Z1uo1utuTfPHTH6G7p5/mTCtNcZtw2CZkB0e9usbk+vValUqlRqFQ8gOZmShLfi0tV3+q6zgi+S5t+Sp//+dX8LNHfsJCoRkr"
    "FjJiWxctNmW3GIxBsPhltC7vpUkoih5ZYWWH00QcjynxkRHleLkZbh35zyxHeb91KXgD+ToDb/A3QGMOwiyci0+zJbtixHpFHa5x"
    "WjX+NAu/8fBbY+Z0lFRFIr10+hrpjo+M9ecEchFcaSKEo8T37sFlT2PbXdznprMkchTSDMmuYi0vopZnYXkSXZjGK0xgjf8YlS9j"
    "sC4G0i6TcQecrC+uMPH7qKEXcLs2Eqqch5JFveBRGQa1qonIKdqdg+mfwsaHUftuRO+9C6wWWDiKHhNUb8jMug21VMSZfes6Q3mU"
    "CX9W0rqA3WoUzFGsSNp2qTq0fIHY9goqU8Rmr09AOg37uqF3hybS45oc1juj0ZMOaldAqJTeebjPXMRqS4xaWLNcbWdRZYjVahRc"
    "z+jH7XCjnPKifHOmG61cNg3IAAwiTjD9bdynwBXIrAozDXaCoY+DEjJ9rUSqu8Sb3rCeleWCWWONIZYf/F8b89eqDuvXrccKUqFS"
    "PocMOYOvMJFUivbXvkcWuHgI+9mMUPtcaW2KsK3Spjsk/17IV+jpbeGv/3Qrv/7Bs9i9qdemwybSNlq3kg4ItuS1gl5AaSJPI7AA"
    "OX3F8USW/DazcUUrVKa6/kKXTeifLL56l4EQmFpImGIeVgnjxi6YHxWOm8Hd//9HgyMRiOEFQzE/Zvi108XtEhwynudSK/i6pubf"
    "DJGoUQ1baPE87u5G9XQH8dV/NHLs+nf/EvfHf4XdJ4NSP0L77WHpDkXR5XlU/rvo/g+R/dHvIDhea8ajnlVGaNkTP8CiZWoJPeai"
    "q7+Adc+jrvgNWPshrGuXscqniczZNOEh3dG0b35p3o/cx5ongUfes48QkOstaogm25YXK3FDNNfXhWGiAv1hWJeBoYQmVlOUj1vY"
    "okokfnNjYnVq+XZHEeH/ivtdtxEykxZuRCteOlPhQtmiK9pkJq9Rz+HkYomDNZgK2bQtadPN0hVNvSKYaLH+voTwIq/WdIGCaGck"
    "DOvGc0u6Pzffl2HNQCujI/MGzuzIgriE9uinQT4eaDWbMxtEbpxpa5pMwDKRwiAgg5vqf0uDPeZ3xKSvLxIfWroljRtruaa2kFTo"
    "V9+3h29+f5ynn5rDbu/DlchvFkgwJXZszFMmx0bHRFxIhCMtbYguI2y1hCZqWpOyanyhUgG0GVh4gOCRDSCLRzZA4Jnnw7MF/Fms"
    "kPImeOpzf4fu3UqqJU00lSbRnCEhzvTxGDEx1o6E/fdtKUISNWyZcfgnhildzJ4TGIl7kSvdEBPwL5FPHRWvMzHm8Kl1wTfXnAB4"
    "2BjECQfbRceFbLMGT/oPGbksAQZD8g4R5SnVjcS8Hv8C1uZvslBMcWSiaFCpO5OaNWKuIrLe0lqVQWzByPWhpxwofha15xm48614"
    "3Y8Ra32Z9idsOi94ppCWlL5WEtkaOQ386yt7rkE1abz8kGij9Gn4yA0hLggJYEUbYdljqxhF3p4wbHmdNmQRV7SCRHJ6nUJlLHRP"
    "C7TuNAbPkqWMzUJTqygA1JlxQnjROJW6ALdsdi6XOOqIjqdHYrEqLD2/JDf9yksI6I0WqMl3A/UHc+z7ACFdn+Ed9282E145og1+"
    "52LsCX7exU5Q0LYzYd4vjE1ANZr5ls8Gu8gV9qNgY0okm0PQoiZkyQYyq8BXhDNAA6+O68X47Cev5srrHqVWFVsmmUPINE5ORzkF"
    "JBSFAuJ+oGwhp6zkxbGMeauSGndJ58tsgIDHbLAGPrxBFr7Jv0T1udFqNRAE/9PVXI5DD/8XhedPMlYRHccIFUKU7SjVSAwnniTd"
    "00NrVw+d/f0kmtJYVphQNEo0EiGVThNPJEikUiSSSeKJJNFojEg0QjgigeLi3Cw4KSQWSST3J8JGfFcCxEUhIh+GIZtEUkjtJgiL"
    "yFpFTlB/IqulOBbDtLwL6RieM0YoMUZo143kTz3MvGWTanJ5bsnmsiaPDWlFrNXDahPDTw+vqrGk43bhCKyeR627F32tTYf9IpEL"
    "NolnRd/KYyWkSImRZsMHT1ANrhZRvYvDwVBKw5Y4zM57HFvRzNcx/X/R+p/PweV3im0Q1A5p3+Z0s4UOu+huDwb2ofPNkHEpFWB1"
    "ziWSsTg7U6cWSjJbcahXa7jlOvNLJVblBloR8rM5P+KaBdNgfzWw6AH2X9Z7g/gugC883FKBrjVl7ri5n+Xlok9muRib/SXeWNAm"
    "hzf5bfC8pLMh0cyVaCjRzLIMHVIim20LIE7SINukTcWC79jYONIlfZHi2hhuhGyTgu3c2cfvfniQj/3tOHaPzAaCuYDoqjbydjkB"
    "LhbCQeSMpUyNaAxQ8I9lVz4SW1VzUWRdGddlH+FpNoPPN/abAn4asm55mQ9/8jFa25tRtiJi24Rty9hrS2SX11w+coiOri5a2ztI"
    "trSg7DDVao2F+Xkqq6t0NaVN5ykUiZJqaiKWSBJvSpNsaSXV0kIq00y6tZVYPMG2PTvo6eu9SC31oRGaiJjBXfoIQJVed68h4VhC"
    "NpEvldUoRbLMS2Maveqgogqde5TYnitIfvthWkWN3HU5kbOZPx9nYCrG5WuqrLnSIbSxhi3O7XIhxAhipYga/hZsux5qN9Ga20/y"
    "zRXsAxbZlzxz6ArRR66/gfnINDvodvlpmhKNf9h/2jPFQ7e4xIQEtwK37YLOdYraCU1ou4Je2eku1qYoeut1OM/MYEV/Bjf/lih0"
    "Uym6zC0JD1B8V+oU8quEbJd6WUjdC6auI5Ywuo5ORax0fYk6H7zSMHKVgjNAWAagN7nAxuwnN88b3tVBe2ua0dE5k9JIutxoFl0K"
    "SJGobxQtzJ++kVxjsmu6KAYm4eAKGKxSNkYWxWLJDIUWF5dYXl7mjffcY256A1R3MU+WzSSnT8g2A7I//sOr+c73HmR0fBkr3YEn"
    "i98YU/hDq4vEHgn5omkqw5iI/T80vmTS7pYFlRozebekYK9ZHvkFnunQBLm4BF65PNdYivd4mmcWVs0mknZqo5cg31TUmmvuvot/"
    "/MKXsKUrJdFZAodJGT1+973v4dVjx8hEImbzSGoo19osDH8Xmud8oYgTS/DdJ570u1TBAjcllLL44b9/zZyK7T09ZuNI2pVo6yJR"
    "rdIkRKOq9k8+uQaS7kq3TzZDzEWJBE/lGVJbL6ctYzGSd5kvi+JgjFO5ZuZrCVoLLolXErQsV4nu0dibE+j2Ml5pHhmuqInnUJfv"
    "xmu6Az7/DLt3rdKxNcTTP3bJrUo7FqaqUvQH8IgAVCziWoxJUS49U+n529DswZpu2Hubwp3VWEOiRKDQKw72ne3Qtw3vK+ew8hPo"
    "y6LgRMzkL7vqkFd1ulojjJwsoYsLWAnpXZfIza+IA6hxUPfyUMlJDeSxokMmy2h0EP8HyKpx5EsUl91jzfPWN1+JI6mFfINhTVzS"
    "5QjQmXL81us1s6Ar5TKFQoFsNkt2NUc2l2M1m2dlJcvqat70/EsV/2sL+SyVSpFSMUcuv0r/wBC33XYruWyekMANLr5Kv4MiuKlK"
    "uUpnV4ZPfmwfb7nvRayUTIcFlNPw8zXV2GuKdmL3Iys1JPNs38ZCgoDZANWaD8gzdLYGmi04MYLywm9R+VtBorusoV9Tiluk/63M"
    "OMWctFVLsSBGcn3dXHPVWpbGR9l17fX/M0oD7/nAB/njt73NzOlWDNxBTkflbxZpL9u2+Zy8nPe/+72sWTdkWs6NFEhOzly+wLNf"
    "/le8uUlaU02kIjYdsRA9W0MUzy3zxgYIv4GalYNVTkKJuAnPR0BY40S7c9htGWrLy+RDYeawmXciVGopLrhJuqMu4Uo37kgnoaxN"
    "/IYDRrHY6uxCi73s/ARqbZnwR66i+rGX6ciu8JZ3xTj6Qp3l/a4Rfw432qINLJBIQ8jFj3jS/lRmAwjX5cZ3iMOLSD9qVF4UeB3s"
    "N3Sha4O4f3cQS5ewNkoBKqvOMvVbLFzjyMgyuUoRt5wlJMeC5EZVh9LSKikhc4ihQ7FMbaZGayzEimB+Go+LCMPgFDC6/b5Omlcs"
    "sHar5vprBlhdKQWSJ41U4bVt4Hgera0ZPvOpz/CDH/w34WiaYqnmd1LNTxK1NQtlSys05J8UpnEj0GLB/NSNXGIy3ca3v/tjrr/2"
    "KlMLmOmwSG00BlEyLfW8i6nQ/W/exr33n+LHD05h9yR8CqV5BlNiPx+5KLal6+Xg0PNLXZMCORVULBzk/UGN1LhTAYoz4PCbMNYo"
    "T5JodiGQFbmX2gRY6SvI46vLq5w8cZS6lWHTFdcQFtmWwI1e3sud99/HsSuvpHDgADpkUXA8Kp5H0fMEeeFHf60Jrd/CGx54wPxM"
    "SScFctBoNoycPsPLp07TEgkxWnVoshXrUiHOHcmx51CB0CaLulBp/aXit14k04sLLFqhhYWlXMKDE+SSzcxXCszacZZ1gqxOkgy1"
    "MrzcybaBEn2dHRTaBnHzXQx03oZSfwxHh1Gda2HDZWi7iGofIf7311L+y4MUH5xj9+UhIhmb/3zCNeAFEQkWKoPhRcz4zDfjKioy"
    "FiL2ds29kNigcU9oo12i21zsXxpEz7bi/c0B1Lic4yG/Mhe5OVlYNZlwRkgql+aQQ0jJRZJILGAURXZhlagwmQTQVK+xMlakRf4u"
    "F6ZRezZSoQDM1gi4JtAX53jTG3tpSiaolGumOGtAf82xHqQ44VCIcqnECy++wvjMAiv5iml3WdEwkViYWEw8jWtErTzKmaVeGKGw"
    "dJKV2aMszZ1gdWmC7MoUIavOmfOTPPL40zQ3J8zGeq2l7kdEn3Lpy66IutzH//4GUi15dEVmCY0TQDZAMCQzBX+AqCwsXCwq5X0Y"
    "/n+5amRMtHyvkijrp0KNNqzffgykGuUC+BmN6VKZ2tzcCf9aGDlT2aTlCseGF7DnTnDm8CFsMyx7rUsmH7/14x9nM5prJKUCblSK"
    "1ynFbZbiLmCzZXH9vfexbe8u817lvpqrHwSg408/zeZsnnULK2SmF4hOzHP21DS1AwVuill4MV9VTwUkJzMkk+RclpERQLPw5PiR"
    "f+hsZbzgEmlKksm0sVpPkLfbmC91Mx/dibd2F6p/FyXdgaf2gPjYDdbQJ8+gH3oezovs5o3oTIn439xM4soM4484JKc0v3KdxYAI"
    "70mw9hthhj5rfFdl8Q84mtuvUQxeo3APe+hpG3ujC2/pxzufxv3UcahYWNIClYsou1imWGJ+kpc8TlMtVplaWjGWPGJcYYk1j3bJ"
    "L+cYWM2a/reMVJeGV1h/WYsfERt1QCPqBaJVwR03HR/iRe69dy9OrWakNoJeg78Jgs6D3I9EPMaZs8PML+XNaLyQHfch0gYm4QYi"
    "Wf5S+Z9P+VkCCpGkIk0xL3ZNcb75nZ9x/bWX0draQa0uciuNZvtriBjZoPl8mc2bu/joR7by0Y/MYQ+24votp2CVNjIo5S+AJUH/"
    "XKK2YtS587SJR4AQRmxpVThogV5Kihi8XAPXvkjkvViDmlcvN1RefeNZ1Zp9Cr5wYoy5bV1Yv/gpWy+73ARgaXlK7l4t11l3001c"
    "+JX3sPrVr5IMh6g5rgGLtVoWM0IS2rKdd/7GBwyyVmTMpXkgv1CaBTXH4eUfPcidwHVh29hXNXi2HRFFukNg1CIJK0rYgUuPlEcC"
    "1JO1I7mXMK8M2HGZlr4EyZDCsy0ioTg1HWPFCxGNpjg83skerxuV66IWslDhjBG8ErUSqy8Cp0rw06fwDo/DfbfjdedJ/s2dDFR/"
    "wAs/E2iD5n3XKL74kiafhbg062Qg3SZGMApu6oPr7gbnuBCjLaw1LtzfgjVpU/+746xMKfIykJBjVHa1+AhI61QKQheaQnXiccXk"
    "QoWmdCuReBNevYodDVEq54jOigyGqLQmmDs553u0Sqgy+XwDjXcJwUT6zlJwFXNs2xPmqn29pug03ZtA3a0BAZavlQIxGg3x6tEz"
    "ZAtZqpUS1YqFU4/jumk8T7a6YNOFVrfW6JcqtQnF5mAUJaCA7ebztVqcQm6aueWigUsLqUZafT7c2NcaNdmN0Rh1zeaS1/bh/7WP"
    "3ddEcXMFLHlvJmGXqO2rW4gzpLsgiM2TJmpLNBaBWwmO2RVxlKyh5ZwWDrYxyGhE/Ev266V/b/BTghb7xcvoH5AMWYqBSpX9Z+Yo"
    "ndvPy089ZTpc0soU4Jth/1Udrvj4J9B9fYYbLNPXBkhyQmtu+q3fZvOmtWYCHkCu/G6YpTh+6FWWD7zMZrHZ9TzWo1mrNeuj0NSs"
    "TUdY3pyhUF7ypzS8DGK0KPKSEkFk6r8CrQ6tkSgt0QThRDMOEVYqNis6zIViMycOd1IvtxNdM4T2BIcVQp3xU3XafdNw9eow/P3X"
    "UAfruGuuIP6393DZtR5LK4qTh+Hde6ElHAB2jX2ordigFTfeqdDSRpCuSdJDXduNFdlE+S/GOD+umC7ISeYZayRnRVM/Lu0tcWWo"
    "EA8rrFqNZMSho8kiHYngyLRSIqbc+3yR0OQcSVmDPe3kzi6hlkS0TPumFA2hqQBgFbC1zZib8hJvvSdNIiIKYb6Wj7/w5aXKJvE7"
    "PuKEIvCHV45doFiU5nMGpRqLexeoy0BdBVyL1teguTp4ysF/NXAFyMhfC+trgIWZWRLpJI89fYSR0XHaOlrN7EFek0AETKcjmTKt"
    "w5aWZpLJOIlElI/+3hDKFSXsAA5hTMd8jSNbHOalf80pUxIYRkEwoCmuSmIq3yPQSidY/MG4ssHClMtprpFsjGBzNBo2vm32xUtp"
    "zjTPT2nOHhllaWWBQ9/9IosrBcIh5Q+9ZOBeqZHq7ODyL37RrMOoEtFdmyXXpel1t3H/r76XcrFyUVBYNrxRz0bx+Fe/yppajVbb"
    "NooiMjOWolmMWT2BGwjWK0CKXmxPXSo6bGiwAVQku0pzpyeigsxk67S3N6PDiqbmFKFUs6kHxlZaCGVaaNuWxKmF8YRDIutnv894"
    "N+A7mSbPl1B/91147Bm8TbeT+chGrlmnmV6BmQuKt4nTqcQZgTs31TU37FR09EifGyyxkxJK2HX34PzDBS6cgQlB7woXIKGpe4rx"
    "MxL9LCxDzs4jbWCv5JoietNAC8mwg1daxQrFiYkitB3BO3+BTlH5HuyE1TwrJ0p0CGBDKJENrc3G1MJgsy1zVIfSJe5/43pz4U2P"
    "Pljw8qdEIaPwJnVMIsr4xALnJ1dxhFbJdjTXgromWPiXAyLduF0GGkZWA9aAkqegKftAianURpTagVNvYWnmAgUnxX989UFK+VXi"
    "8QjVaplcbpmZ6XFOHjvCc888w4//+yG+/KWv89E//Rinzp4klEniyZkvQKV4cMSKzWezwjv+M1/MSVtEpKMUHIJlcfuTyjNc96Hm"
    "BsivDDnJLPrG0+Q4wUkZgP39NNAHfl2i2Gj+eZMF/dUajx6bxV44yxPf/gZ2JGRSS2m5yjcXlvIM3n03G//hHyg5DmHXY76tnV/6"
    "wueJ2iFDOmoIjUkXLhwJcfLkGQ7819e5XIKP4VO/ls1aYjMlIgeGzffa05Q3jT6t4RL7p4AZiEi9FveIiqxiJIZywqztbiMWaWe5"
    "1MR8vs5MwaMoIsFJ28AdLBEGkPUjP+dJbSRchDPh1S1UzkZ94se4z5zEveVNDLyvhWvaNCMLsCmueWOLb59mcPiX7dJosTztkE6H"
    "i3rgLtRIheVHFpgWgojyTJcoFoFXRwWnpekSXLb84lrOpEAJz6UjHWMqV2ZhcdEIxnryAhNhkq0pKsPjDIVqjLRHIO0y+tgrDP7K"
    "DUy+4qLEVkmipGDnja6OmCVauMUyey8Ls2Nbp8HgiGZPA7bb0P0xIwTPIxGPcPDoOIvLqzh10d3fhNayqOUHBuwtWSKSUDeAY2br"
    "BAn2xSmTAVOj1CILky+T6dnEeH6Qz3zx+8yPnqJYKhlUpxDmxQPYtaJ4oQRlN8qOfVfQnJujvmxjrdmMFxNwip/qWRkbZ2oab+FH"
    "futX0qdg0UpFsSLk1UrV0AllXGnyfbPoRaYiEPE1xadPzGgIWUmm1BiOSf4daPaaP2WtJY1AsuLrZ2eY6E/j/PwrHNx9GXuuvIJ8"
    "NmcCifzI7GKO7R/5CM7IBV794pe4/TvfZmj9ehbnVgiFQ+bEkBwoGALz5Y9/jKZslqGI7cMnTHoYPKT8+X8ZfZL7ywYwBJpgIxh5"
    "+2Duky2Tac7gOSVyrkN2dpo9G3ZzfD7M8nLdTKc9sTuNhAm3hKgXNJZgxbIyg1I4ixA7rrE7QB/xDUykv68/8yV0+4fQv7SWPU+X"
    "mPh5hQvzijcOaiyRl9nYA63SiZhTqLiL2toN23bgPvaC0XyU40yg6OLWPVpWHFuV3E7I5UJjlMW6RMirE63USSmbaqnsOzGKxYMd"
    "JROPEtY1lmYrbMguyC9D9fYz/czzpGoCbQ+OMSHZyM2XOyc5mhmc5HjgTRnTrXAcGT6FiMREFDZBujlNS2uGtrYWevq6qRTzHD49"
    "Qzk764t0qY34EmHyFLCWqNcJs0LyMNFTlj9bLnl2gOoES54i7XI1njfI1LkX2HPrHRTjazg1WaVod6PTa4l0bqRlaDvdG7bTOThE"
    "Z28rufnj/Pd3fgjRMDoUgSbxWZXo5hHbYOG+8DXgtI8wDbo/DUj6vIGB11CC520oTAQVrQQTeV48BRqnQYN4HxTEjS7ja8WwP0QU"
    "zYQr0TxxeArLK/Lsl/+RmdkFo5UqrV9pFEgQKa0W2fh3H+Pax3/O+ltex/zssjll/X/XZoKcbEry6E9+wsvf/C+utSyirueDzYI6"
    "3zTHGtNq2YENmmFD0jLQdjJwDukOyWxEToElEVNWDHXEWCpWODM6yq5Ng2zeICu6bPBN2UqEqmHBSRu6BsWSmSvNzXuMFWDiRaiv"
    "CLfdwlmUWlZ06qt43/sxXjxJ7F0t7BJ/MfEpsBUh0QK6ciAApUj4EJOBPZcbOCtnKr7OjuhtCq0sDKfq2tBbjVeEI5Q6KWLmCScd"
    "0tEqHTFxUYySbc6wshLBqSyQsNvICvFlcYr44YP0reljvnsd9cpDjD45zvo9A5x6WTyFLWNwZgzwZHRdgGhrkeuvkcoZIlGbWrVK"
    "qVQ2w6mlpWWWFpeYn5fnAhdmPXLRQbKzIpZ0N9qkOPIDZTk0bk+j1xq0ni7CE4NToUH0lj63yAHUVygs/5Af/ssfkmhup15dYGZ8"
    "gmq5QqmUo1KSQrtmXpdTk1AhO/oBGNqCltRHXnpBE+oP4Zw4iDf3n4HGqB8rZcHKPpf9YMTBKitY0p6QBR/VBtjla6P6tYABwQlU"
    "SFC0DZ9jyWICErxBTgR03Ibsvbz7pNZcaVmcXMnz8zNLvHXnOR754ie473f/wpxErhamnU2tImrOFkPX3Mjy7KKBipgT1+gteSQS"
    "CS4Mj/AvH/0TttTrbDCSko0sx1ehE+KNPzDwUbEm6geebqY73JAhkRRI3lNDxDdbo2pVmHJdhprThCJx7FKd7kSEjo4oq1WFK1h9"
    "QRBIvm9VUNUCjph8B3oJZ8RQ5RisS2jmz2qaUh5hRxF9edroBXmXpVh/Y4zykxVWS4rQpjj0CqXVsbDjLrp/Laozhi7J9DNqoCmi"
    "Lyl2POF2xciSD3GR01pgpiJlrgpzqLYqbZE8o7OawWbFPB5hcUKnQioZp62+gJ1bYf6pn/OWD72JJ5vDzK9LcvZ73+HG6/6I4bBA"
    "YKX49vHBqq7wJupcvqvG8P5f8M1/OYoVibO4tMLKaoFCqUqx4hq0dF1HTCqy7vp3kqhOUK82oawdaIn4Jmxeogv4GgIu6LI2enPS"
    "EwuecpElxw43o637IBfm1CtfDWalDRHQS5m2skqTxp/Xiq1Ht74enWpHZULoUo1Ie4yQl6P05J+hrDmz2hvza9kA4ugimYAMr+pF"
    "jd0bg1DBFx6TzokEmYY6RgMmIhvEaHk2TEKCto/UxYJcN5mkD7KTb5Ug1qM9brYUPzs1w+HONJu8p3j6u4Pc/s4PUirkTG7vR1Zp"
    "W0vkt3xIdgD6jEUjVKo1/vYP/4D8yZNmQ6WEOx2sdUFsBYJ0PmBDXpNszmAkYjaDFPGByIGZiMu9lvco35irE7ddKvUaS9Ucg60t"
    "7NrQw7r29cx5JX7+apymjjAtPYrcivDsBVJQ9tUvlDK+EkLkKo9rOrtgvqbI5aFd7KMuVGGhik4UCL2uk9jPx30E844WRXVZEx/w"
    "Lxydm9DOsim83IGwkL6ISX9d5leIa6pG0loBaxqAlmyA7Dj0F2kLl3HGi/RtbuGoW6cprEmmu5keXyCbnSZuF3j2F8/wb+85ycCa"
    "GA+fbqN47gec+crt7PvVPbz0mIPVFMKTXyhqAnGLuYlTRJbPMnJyhEK0w0QnRydQsQxNqShpO2yAbcVyiaWzP+SV4yKadD9abfV9"
    "CgKwlj/FCqJ/Y6BkDoFgpNqI/IaOKRtAdPale7MWku/EWg6jiy/6Z7vJmeXrBPYgMn4psDMQbsGLb4amXVjJMF7BId4l9U+Z5a/+"
    "KZY67ht5aNeXmhcR30BMTn6cNESKMw6ZdTJJBhUPUJ8NhWyBfcs9CsjbZm+LR3JAxTTyjoEiXMjTopoTyCL6JYI89gnP3FI89NIY"
    "xas2Efr+N1h1bF5/3wMXF3vjoSSvb4xpZGNoj8997O849N8P8kbLYiDA2xv4VrD4zX408jrBdF7WSbAJzMnVcPeUU6HRHZKTQN5X"
    "3jEIg01tSZYXPHYMdbG8lGVkcZK7XrePk+NLtHdYgqc0Xsh2fRUnV5JxiZGkn6tA0ZH3LV1Hv7YWJRNHK+JLHils3JUcrB0glRKa"
    "qmDcWkF41arbMzKHKt2Kdk6b8tjb2UOs6Qy9dUUy6sPzE0Yfxt/h5uiU42dxAh0v0dNVI3O2gOPGSIVqNNlJWpMWxdy0IXhUHYf6"
    "yhInn/h3PnjVm1lNZGF9kqee+TMGr/0+u26PcPQlFytj4YVdrK4w55+x+efvPUZT+1by2SWKpTzlcolypUilUqZWreM6dYM89kPO"
    "dWDdCtYaP8EwXQ4jCBg8L8X3Bovf1MBBr/5i8iwWgg3STwav561Q3YXtrmBrB1uQmtLZUhFzAok9B6EmVLQJYjHjU9y1y6aty+HM"
    "v/0hFL5CLNJPrT5r4MJRUWUzEVosjeSm+b33ldEcmduFt+zXQ0acVqbtDYVso4rty9Y03lJD8uS1hzZdGIkjjW0vETKsLMKWxc2e"
    "w1K1wmPPHuP1b3sL/UP9Fwvc14ApATssSGcSiThf/Myn+NanPslNlsVWS5GQXSr1wSWSgw0EewPBYQbZF1G9yi9MgzTObGazEYJT"
    "rCgyNg55ob6GokxUNLPHzjK4pZmurnb6OitcsTdJNO43yWxvGZ0T4pDlXxZP0xzStEcUp5akc+YZA0OJpZ7MB2I11GoJr10Z2H5t"
    "okaoxRLSiKI5p0n3R9ERcSl3xS8V68qrUZteZPB4jVizxUzYd9crBsoNZcczMH1raQIdWiXVUaUrVOHYyDhDzXUWZi1StktEeaSi"
    "mlJR05+J8/CDP+FdN/TwzrXjFOfSuF3HeebTn+DuL/0fnKvrnHxBoAs2XpOYBd/EC8dkQPVssIAbE9wAUHKxao6h1ABavc3XJ5Iw"
    "YY7vQL/DYOwbS+SiT5LP2zU/Mmg7CkDLAKMCMrewqkPidZUgmdxCWudI6RJhcTMxUDZYckJMegk8O4F2BdxnceXNKULeMi9/9k+w"
    "Ct8jk1pLvjpOSHxtrQiJkAznyuS0Q0IpmgK9nrEToqHq+xyYhSOpjmwCqQNMLh3k/g1YdWPFynDSyLD4m1a+3nYUcUFiymHqupRc"
    "j6zk1+EQ77j79fzmBz7I3ptuNbc7uyoDIP/RSOEvSq+YWUGV+97xTsJzU1j//h+0ySUKhwJB3gBacclGaDBEL6J8Tavu0i8I/h7U"
    "MmYziN6UJY0T2/ghn3z1DLvXR7jvXZtpbQ3RnLbp7Zdb5VEugR2fNabprmMZ2XWRdpRVMZKVdoemR+o4GacoTawrjm7SqDm/00k4"
    "iqNrhFJJxXQNVhcgLW2syorRbBQcgxqsoh64juTCk4RaLaJFhx5bTK+Nfa0JmvILrJV5tJsj1B2iP5bnxEKFlqYkb7iqn7ybY2FB"
    "zKozzFUKrNaq6KkVvvLQY/z57e3cNzJDptaLrnyThz+c4raP/x6Vqz0uPOugpIhc34la/Sh6/t/9HFx0JOVwVzG0AZcbJJPp5Gjx"
    "kQrt9pu7JoeQhe4TvV9b/PL3YDMYxKM8ZeF4/sIX9QLThZIQUzefT4TqtFlVmkNV0pZHxlakbJu45RG1XQq1OocKDoueRc+mdras"
    "i3P+0I949dHP02QdoqN9LTVnhUIhb1wd7VCSWCSGW3PI1eqmQB2UIK8sJsddvHwFqzmCFIUirW66YdIdCyKlOdCCGt48TPNf+c4v"
    "wumXzkol6I/nG/+sCO3eTfTee+h68/3s3rnbFLyL84umhSn4HsOSMjWATIl9SXkDKZeUolYjnW7jtz/7RRbe8gCzf/F/cA8c9NXh"
    "ZSMEfAWDNDer/TWYirnkDfXt/x8J/IAQJd9SF5Rtoxlh4TgVks1x6vk6YafIb3+wj/ZOm/lzdZokJSmP4EkxbHwiRb1EsSqnRh36"
    "JQ9yNCnLotvVRG7KGOlFKYp03WElp1itCkxNerOWqB1An7R3SvJmpBXXDIUz6He/Ho4dNlr/qXZF/7Cv3yNyEgJ4k2GOEumO8gKq"
    "p4m+TofMRJH1V/TRmony0mHxgypR8fIot04k7OJEbb7+lRd5/Y33cONbi9S+lEW3J6nPf5yf/+YIV//FP9L+QJyXHxVvV2DrLkj/"
    "BbosshFyoySPFmqVHRynEsL9ss8XqZI7Kf/WkClpbICgBjARP0hxJM2RdMKkPhL16xCpGmy4shziVp0Ou0x7uERruEKLXaU1VKUl"
    "5NBMzThCJvvS7OvI0NwVZ3rsED/+zvcYu/AwnfESvW1bTLo0MTNKh9HtiBKLpk1nRdISmaBXPM02xzfnWKrD3OECPZcncH9cNUR6"
    "La9FRvaGPx2kCwbXr82k1KdRChRUcO0BhjBu43UPYK3dibruZrjhRuzt2wnH41SyRWYnZowUZIMrIR0eeUivPxQOk2pOUy6WqNdq"
    "pvUsG6FWrTA3OU36ulvY+fhTrH7tKyx/+p9QI6MmZoQiIUM4ty4qVwQUjYtAct//wRzAl2SlF1umcrrVY6wUPfL1IoNtA8RVhNnZ"
    "Ka5YtxcrGaOU9Yw+UscGYGZUDmeqjjbppMQHYTPK8jCoTxd6XE1Pl416fRJvdtof/5Qtykt1BNMZykkXxRIRMsXakSrpXCDRnO6G"
    "ehnVcgH1oV+m/o1/IWmHWHdM3Nc9Uk2KghFXEZkEz1DTvMzVZJrz9EcrlOan6Nu6mfSrBZKy7ewK5UqNeCpESEfxiqv81z8+z6Yv"
    "X8YNtz1F9vutVJpbyNj/xVP/Z5HN7/1r7nrrBo4ed5neL2mI8OHaTMEjuBKDLTGq0YGPwKWeYqb9FlRhEuXNhgmUvUzxGkRMyfOl"
    "0BUihOmxi/CTpBBSN1SJ6DrNtVVSoSLtoQp9oRpdSU1nRrGmK8Zgp0v/2kU615ylcHKMr/7XKL84OEqpsshge4y2zCZTxS7MnjQT"
    "byVQ8FAT4WiSWt3Fla5RucK5mMeQ1FchzfoWi+wjdfQ9MYThrVYccwqYIeElybZpZkl61AD9xJpRl78d3boe1b1R9GtQfYO4zbJN"
    "xXi+RH0lizO7YN6jRHcxBBFoh/T3zZBLKpl0hnwuy3e/9lXufNP9dHZ1UlhdNYMww5yzLApzc1TCUZo++Ntk3vZLlL75Dapf/CLh"
    "06cvDuFk0mwwi74ge3BgBTloQ2E6yFCNJZYU+lFNpSYmHJrmuKItEeHChTne9PY0iUyC2akCkyerNDlhEgkXd2kYu4Yx/HZE4UKK"
    "avGbU9BvKaLaosnyiL13HW4qK9KDBvXpzZaoL1Y4jiIk8tECCV1xFKUxj8xIBX1lCyxOwpqNkDuL2noN9rveg5r8Ku2TEar7/WM3"
    "1QKeCBjJFZ49id5wO+EehzXpCudX5+lt30pLk0eslicpXrc1IabUaIl69LVEOX1snO/8VRPv/ZvLuavwJNFH+ol44hL4LI9/5Y2M"
    "PPkb7PmND7Du3iTnR2B+rIYnEB/pGQqDp9HjkwvZmCg2po9mQOTjPfxngB2WDWA6o6Jh2RBsMrrwfgs2YRGxYkRsz5hRr41YDCVC"
    "bE2H2NCZozs0xZr4MF3tFyAlas6jPP94lkeetdm/FCOSiLC9tZ3WTIch1czMnKU7pUhEk8TjLWg7QzjaRKVaZWG1TGs0xny1yNQ6"
    "2JO0je+DPlkn/7M86RuTuD9YhU3BRNhsAp8r0RCnlfpARZNU7/ko9l3/27xts+xEQaNYorYwj1NzfESmHHzhkPFLEIK9SXUEDqE9"
    "YvGkIb+c2v8c//mZT3Bo/4uMH3qB937kzxlYv4mcaYsqwiEh1wtkxiE3Pkk4kSD5od+j6X2/Co8/ivW1r6OfeAJVLvkFuKABDHo0"
    "2ATBkMw/AXx+m4EXStxt0WRXajTXLbrTEbZ2tjBRTRCPSxEkoL06SyOrbL22BxWeRy8OGybiSkEzK2QIAXyKhpWAXNIYXnDyzna8"
    "+3th+Gnf76CjCe97JapVzSnhfZ9Zgr1hbXzBRH6+8+fT2DfsQs89B61N0LoGyqdQm+6HjSJL95dExiy8qjJFhxUXbSBQy8eNoJAe"
    "1PS3lVnMeYw/u59925rZ3Bona3tUQhZJwQW5LlMiehQN8+KTJ+hpjnHnH9zIHepZYg+1UKGFW9o8zk5+jpc++gTJDXfRd8c9rLt6"
    "0GQ5c4uwtAAFoVYKtU6c/SSKy92/1FRDUh2/RxfgjgMQuKeJbAmRXgvxJki2+ubs4iYqJ4xnFNnKeHNnieeO0zR2nHDlIHPlWWre"
    "EqO6LArwiL5VrhamRIpQU5JdySiRWJqmWIxydhqrOkVbV4hoOEUy3kZzugNXJYjGkiwXSubFN+s4aREM6IC9t4rku0fqgsXwvxVI"
    "/FsTVk8UPV/zh9nyPmTBB+hZY1JjeYxVm7HO/ZSS7mHzXe/CK6yaIroBT5CTTVqa8rGPXpWFLz1/i3iTcJMtxk4d54Vv/Qc/+8kP"
    "ObJYZFt3O4UzR/n87/wqd/3G73LdvQ/glArUyhVsaREbOLSFW6tSmJgiJET6e+4n8qb7sc+egSceRz/2KPrQflhc9lPZgEfhV9oN"
    "GmxQLwiLZ12E1VGFeP7F7TA7+2NcvWEzlfmsaWhUlmskrTLJPpE5GUOtzJp1WHM0NVcZzR9pymxu96U7nVQY+6PX4Oaf8WGCMZlY"
    "d+E9McxxoRPXNaHpLFzfqYihGXMVvU/O0/X2Grq3FTUxhY41Q8uV4IxB5APoq2M413wE+4gQnEXa3B8DahE1qiyj16RJtIzQ41ms"
    "zs+xbY2iNyKiUyV2tsSZd10uzBeNOJSn65xLhnn6wVc4N7GZD/z5FdyWOkbbg/DwUitWS4xI4TiT5w9w5vxXIXk1HduupnXbHvp6"
    "+pnrjVPo0Vgli9KRQI/nonpr0No03Yfg6DUbxMPeGyLWPk10cQZ32mE1O0WtsEi1WKRemkHXJonVpmnzxqiVR3nnr+/krne8lbnR"
    "4zizi+TnZnGXVkhYDqpWNQMVR7sU6xW0k2V5ccU0YxIDItLgEU2EiSbi2FHx6nJpilWZWaxRyyUYWS1wS5vFypzDypAi87SHN2cx"
    "vaiofbzEjj9O4PygZuYt5gRopBFBVifv7dRPZsgulVg79Q0Wr3gD7c0xXCEfBQA5GWyZRW9k5ZWRStF2mJVsjjMvPsfxR3/E4Wce"
    "59T4LLLXupTF1Owilc42ro1EOPCpv2bp1FGue89v0N7ZTTWXxTG8ZWGvSVBROHIdpmep2RbhvgEiv/NhQr/5v7CXF/A++TH4v//s"
    "A/AbDQhzPAQao0Kal7R2KET10TItaZuJmuLM/BJrwlOsiIBn9Q5K47N02aIu7KByp/FEA9EJEcY1EipSh+Q9Re9Wjbegsf/8dnTH"
    "cdSZvOHdedv7UV8vcOJcjSOuMuy4kOAn6gOKThGmdeD8HLR+/iihf70OPfc8rCz5Jhjxa9DuKVTrHdi/rVFf/ARqVFRtAoBKTgRd"
    "h6GnA3udJjM8QcGKk1+KccW+PqKnL5i9MjMlAleKprAloFWWK3UOxyzOPHuGwgdaefMfDLD33bP0PLjId0eaqMZihO0MrU6d+eKP"
    "mTvwI2YOCI5H2MwCcxhg/b/+AxPZFDVRob7YyA7EqRoPWfxFD+tqG7slR+4/fp0cJw1k2jwEX5Juorc5RCq2hC7NYNVXkaHs7Xcl"
    "6LjpDjpuEsSo4IkqZq7hlhPogo2ELF32c2w3t4pVz5lGgq3rhKM2Kpn2de/DpqmPCkfZWKhS+b//Tv1sE72JPOfGCzz0Y8W7c4rS"
    "gq/It/+gS9+DFVpen6D+WBF7rWWgEcaoUp4GS6O4PKH5xCsem/svMPnkj2h72/tRpaIZkEmjwo5GjJ5+nRDZQpnp4fOM7n+C2f1P"
    "cuLIIY5Nr7Iokp2eMuCRduWRU3BqfokXazXeuKaH0qMP8pMDL7LtXb/GzjvvIRWLUisUqJuefchA6kMBvdQtFKmJokY4hO7uZj4W"
    "pkeCpBm7+MQF8aAw70GaMEvaCL1lE1VOP+NSsFqous2cnIoyNNjClnUtOLUSamaK7r1ih2TB+HFDmZABXHscEdkgu6DouFITE8XC"
    "996HumYKfWAMJR2uzW3Y460sfv8YD7mKERkUSmYpxtgnsppdXTA9DsMhi64nV9nw7Un0B25AT78K+TF/Zh3vA3cUq7eA/oN/gO//"
    "O94L+1ERC0ty8tUj0Hsv3u5m2sYKVCccVirQnayT3t3NibElpiWlHczw8rlFlmui0aIo2hjO5v6JZZ780ArXvyHJ+99g8Run8mzb"
    "7/DjBZtXdAQn3CF6q+R1lRLDaG8FT9/KQGuc3DpYWBasvBh8BE0hqe6layKNcEEO7rQIDzpUP/+nKOswKtxnilKdaEMLUKopQnPC"
    "JVmN4lFkcSlHd68id+I0XW88gFs5hDJVp0S9GCoaxUokoFsmzhlCdKDYgCaBMq3ZlAkQvsaCQNJkf8qq7SMy+3msaIWVWohvrUZY"
    "yVpkH3bYvVWxTdaIp+mMWPzwv+q8vccieVcTtSfyhNbaRnS2MVWV4q99nWLjz3McmMpw59lvMj38OvrWD+FVa5QqdVYW51m4cJbV"
    "kwfInXqR6bNHOD81y5lluJDVROqKIaXpVJpu7cMDJSNpVYqx1TzfPl5i90Ant1byrH7+4zz15EP0vukdbL/2JhKpJurFgmnpKkm1"
    "5D0GcjOx5mZOvXqIpz7zr/xWxJdavMj3aJChRG9qSmO/1eLUy3DkTIhqOkrdC2FbEWozq/Ts9ci+chLr3BmSd+/Cc1dQstZkA8U8"
    "0u2iK2uRaXeI/FISve0e1IYVvOPH/XblUAeqvB79hf08vgjH3YB/I0tDhMuenoM9O2BwRnHB8Tjn2vR+6QjxLf1ww0b0/AljFq2s"
    "H6Ejvwwrz6C9ErzndtTWXehHf4CXX0bNv4La9j7UUAa1eZa2ZUGJppmdOMvQ1g4KM2XO6zIbW5rJtUQ5vFQ3gVkG7umwQz5pM1f0"
    "eOrhAq/ut+nZZnP7vhL3zrv0T7RyZCXKhXKIMeNZIGem3KouogmbtgGXhfOB/qQUvw0UojyKENqiiG61KH32M1D9ATrUC+EuSGSg"
    "rRerXXJ0j65QlnCuQM2JUSlE6W4uMz+cY0O55pszC9HFLOWCX4AIAE6mOIEqmkQkc7DLIE5g2JaPERJgnfADQtHdFJ75C07/y7/z"
    "+Pg+soRZqoVx7BCzuRofvQDfl5ckitIy3Apb/Pcnq7zlkymib2/HeWwJSxCMUrTLYEzog+3wS+sVn3x6ntg97TDyZQ4fWotePk95"
    "7BRLo2fILc0wtZjj5JLH6RWLZYEaeQIX1Awov3BslV6AIRppWrWiW0GfUpx2XE6MzDC8nOd1a3rZO3qGsb//E86v38GGN76ZzTfd"
    "Sqa1DVWv4dVrxl3GC4XMhnjoM58kU6xgtdi40l1rINEFBCdSm4tC/7Rgh8XzX5PfHaE9HWelFCFpkOQV+ramKJw6RK/MpTJltDOH"
    "zh7zk8G0yKf4MIrI29tRD/wKinH0yEmfHbZ5AC+/gdAnnuPooQqHKxZ1S2oh6JDZiNzOyZrm8VnFG9bAwjnFjONxdsZm5189BF98"
    "B9bmKHp1FC0SX+5j6Pha1OR3Ye4EatuVqPXvQ+8/CotPC7EV1bYZhoaJjUF59AIdaztotlZMDV3IRchlS8RwaA5bRsVAOAajRZc2"
    "yzM17ERYcWHRxXvG5dGIoqtjjr5Ynt5Umn3RDjpKIQ4XY0x5XQbm7CqHtDCtWuyL3FODN5eMaFUT7of0lTar//Qf6Pw3UKF+VCKK"
    "ipaxJKcsTqArVUq1ZY5Vc7ilPAmnTBiPpaLF3LRHYXKY9BaheJZQVjBvMAA6abMGeZYBuV3ULzFFpqBxtFcRtzVCscvI//T7nPv0"
    "V3mq3MX5SpRitURJJyh7BdpjdV5d0vzDoMVf9iiiSx5rY5oLyuLRP17ixt9vIvP2bpyfL2AtiaCUtHE1XlTTtMXijp9V+P4rZd4W"
    "+S8WvzhivJ5PL8HZZZgs2CyXpHGhaMVjo1w55dvOSTJpINkB69+TAtrAqBVdMoxXcEFYZdkCPzpylqfbmrm6o40tF04y+aljTHzv"
    "v2i54RbW3HAzfRs20tzUTHMmxclXXmb+B//NOwQ7JYPGS1l/YY0leLMRCN8V5cyhOq8cg739NlPVGJlwgh4VZu2eNOGWCuH8BSI9"
    "CSF9Q3UcRA8oHoaEeKUpePcQvO8BtKzoxfP+Cb1zK95kK94fP8zk0RxPriiyAmGRGYGA4aUGEFSnCGy9NKPZtQMuz8Azq5rjFcnj"
    "LYZ+/3t4//orqPVJKIxA9CQqPgSde1DTw+iDT0P7Qayb70bn3uP3c5M70WtfReWqNM2Msa5VE+7SZIQwl7U4Ne2Q0HXWp2wWazCd"
    "rZjKf9t6m+UZj9GCZxSjhZsqcIDJKc0hiiTDRaIiiawVNWsDVuwWXGcttXqRpoFm6PDMBjDYWOGcLmsD74/vscl+9lu48//X+IMp"
    "dwQvf86Y2kj3u/GQYCBRxVASxITdhmVxexeTxpER0luvQrtVlBJlhWC6aZraryFo/AS3gcHzsUii8hBKbGTqy1/jpc89ycslixey"
    "ZZoyVRwvRNULUUeAfTXWxRy+PeXSvdPiN7p9b2jBa2ViIZ745zyXT3gM/cEG9Nl5vAPLvsdvwsJp1lx3mcXk50/x+1+RwyGEUIxL"
    "nsBXPFHT53KRYbSUSdTa5NQVPrLyhWMFyB2AN405YmOWKw+puITnu8ZSRtb+/FKWJ5eyvNKUZENrhi2TI/D10+R/+A1ObthC5+VX"
    "s/GGq/nev/4L2wsl+uI2TtjzIdsyuJPDMQneKSEth4yd0vd+LMA1i3hzgraSiIOFGGxx6b8xha7NEqnMYG/eaCQlvaWnTSvYC9ex"
    "NgygbtwIV4g/dQadO+jDQdbtw3q5Bn/z32TPlHk1b7Eg6h2BWrts+mapASTiipCS3PQfnIUPbYfdJxWnKppDRYgecuj+8H+g/+k9"
    "sPNKyB2F4gWINKN7OlGpJJybRC9/D7auRzVfa3i1tG6FgbOEt3ioskXoinVYVok10yOEkzbTS4p8RdR+6yyJbKb2eGlC0ZdUDIUU"
    "R1d96W4RDIiHJGoJGE+6KBYF18FrSkLmVqhuoF7x6BUTq3bf29Uot81CpNOl/fIwc3/337iT/46SIZFzDq8kDoMNIq0PTQ46i0Y5"
    "qCFXKv3puZI2HgZzp0cYulucMKtoVyZQDb3kS/yETBQNNoNhhfjeYaHIEJP/9C1+8ZVXeKUW4skph3i0Tr5UMs6ZYhNq2XEWq2Wj"
    "gJ2wNH9/3KPpdSHedbVFXbv0RTR3aZtnvl1kdP8FrvuzHkJvC+M9s4IerhnKpDsEv1S36TniMe4JBkvGGv61y6BMy0Dus/TeJU7J"
    "opcFIUYoPmRa+2acDcGZYGNL4BaviEEtaFLNWaUYUTCSL3IsX+RAOMRApokdIrN56gDdCy/z4snPMf7QPL9inAZ9eIlZ/IKdECGs"
    "MZliW0SGFM89XOeFok1rPMrJmTidcYsNvR5bW+tEWhPopTHs9WHUoIx4xZvup0avU916F2qLgqZ+cLeC8xwCa1bpfrzvPUvln59j"
    "bBTmBcxpazZGlPGjlmbauhBkBM0gF0CKgbylmKxqvjOs+OXLLayXPSZqmqOi575f0fl7X0V/+A1wzxWo8mEMk11sPOIVuGwLamwB"
    "fXYY7X4C1XsDKnEZep0H2Yewp+dw5Qps6yN0fIzMmQm2N9nk2mNk4h7hRZeZeoixXJ3ZZYhHFa1hxWpd0xr37W5yZZNMIHbJ0gQo"
    "hhS1tr1QDFNYqiDeyqR8pQLxHI60OGy/NszZv3ocd+QLqK4NWPUTuLlDgaRKkLk09PAD0cFGe9qRRSHzvZxnILXzp+TYrQQ+YMLY"
    "CZCkDXf7RsxsSLTIDzJj9zQn/vBznHhmlufLYQ7N12mVOxCJEo7EEN+VdCpFHgfXKVH36jSHNYN1zccecym1W3zgHtCvembxvn7Q"
    "4shkjZ+8f4zt96bY9EvNMFDHO1XGHa6i+jxulMJyxUeEqoZpt2Bgqj63w3H9UlxcQSUAyro0JZNYiQbu8g24kQQKX6fA7/d1okz6"
    "JOnVuKU4q2G07jCzsMKBBXg5EubhlSjZg2V+reIxKMKBUgZJ9yqAbYmUiS2yJptCHN3v8GnPojViEQunTOHbmw6zJV0nLRCQ/IqB"
    "2Xh9YeyWqLG10k2bsG66FpU4j1bXg3sV2ntc2FPoZRe++SC1b5/m9JjFWAVWa5qdabhcgJ9ixxUWGwLF88IHkJ0vaIKCp41YkHQF"
    "Xh7W3HG9TetzLsdrmlfEHeaATf//fgh9Zg/qd+5GJabRVZnGzaLmx6GnB9Xbh86NQu6nBhNPQpw97kRNzaAWT+DNHMe6IUJGZbji"
    "F6tMTBTZtKeJyJE6h2cdEi02hZJnwEyC8ZA6b0X0HF9z/iRiazrC0BxZYaEtRsm1KK7kRGkFMQ9x6xaxDodtW8Oc+cvnKL76WWL9"
    "QyhnmMrycwEHq6Gw6R/0vpZCMEEN5AolGtZE+rCimaxZzI2XqUytEO2Koeui+CCngC8V/pqotH+qGDKIbBBHrvAW4rtv4eSPv8Vw"
    "1qMrJV5mIaxIwiASLRU3fgC2JbKIKeK2R61eICda97bm49+ocWbJ5i9vt0gNiHecYncGOvNw+McFjvysyI4b42y5oZnwlTWYz+Ok"
    "pd8MrgwJJSUU4QJJCY2ptfBgFfG6IiIDwWC8UBUsTeAEGQxpg/fRsFj1FfrkHcpGGDDyJwrR1li2FNMWjImxeq1Oea7OGhR3G4Sa"
    "qazNzTRK0ssQHgix7Comj7h8r81i/pzD6wYSVAVGH9fcPFSib2OMUNom1HkWHV7EGtyCSu4z6nyW1ALeMFq/w5crt46iQgNw/Fn4"
    "5g/xXnSZm7XIOf7cQzIiSXV7hmyu8lyezcOBsmZJukASIBpdQ0k3sqYe8EyP9LrrLTa/4DFb0YwIDWzGZuALr8LION5v34favRG6"
    "HXTlMOrIaXSyBdZ2QOQMqBulAkXXHoOOPqz0FrRXRKtXYEeOyFyd1tUQ8Y2KTeOahVVRE9dE4757RySIwFKXNVmKVMwygLBywaM1"
    "JM5DKww2lVhY7qJQLJCWCJNQxJtqXHtlhJf/5DDV5z5J3/pB3OoF5uceN+1I//EaPMtf/L47fOPzUgAaFUNPdO9dxlYs8jGPhbMX"
    "GOjrxJNCX8gw8n2GUumL75pHQ6+08XnvAOs+cC+/3NVC9E/+jelVhdeawbGaKKmQoUGKukE0HCOsmiiVa7giiGVXDNS4PQaP/Mxl"
    "/KzF799pcfV2Dw5DSxluiFqcrsKLT5Q48kSJjetCbLrRoumKwLJVRA5mXLwpZVRzdU6c4AN6l6OxXBXQrwVf69tAiY6PqYsCzN2l"
    "TIpGnWzChSn4fXh8h9Zs8fzTJCeSKJbfSo3HNG7MJ+wIbzciXlu7Ixw54rKw7DF5RZiRx2pckQ7TFosTJcK1mxw27SuiE6uoTa3o"
    "NZ3QswGrcy3aapWjEHQH2L9j1LDhDHr5AvrZB+HgKPaoRW1F+AHaiDjIpm6JwLpuRcu1cWbOlbhQ9Y06DGehDR9nJfmhbFSjEmHD"
    "Ogfu7VdcdmWI0nMuC/Mei2FFV0jR3+SJQz3ee69A3Xc1dNRh+kk4f9ZgOlRfB6y53hTD6AIsP2S6SETWY6WvQ6sy6sizOA+PEYqG"
    "WbgAp84pJnMOE3nNqSJMlyARU0y5Ps6jOxNmwdJMLznsabeYcS3uu+0ZEqV9PLNnlY/+bQd/dd6hNxLh+b89Q/krf8em9Rkq1THO"
    "jf4ESyWNUps2Oh0iIOhHOLMBrKhRwmikMRI1xGnE8qqEvTqtKY+39Xvc+fa13PBH1+HMH8YKCdk3iPSNxS4fGyXq4BloF+p6Cbvz"
    "TZRHijz3sY8xdjjOQnKQJSfGUtkmW1dUHJeaU6RUWqVezVN3SrRSMf7Esj0r4l4ZVrz+SsX7OzRD50XVWLFcFCdRsVpSjLoisKXo"
    "aIKh9RZr1ygyLdqkOKYgkF0u00jpMBQsWHRNl0xwMMafTVKkwGBQNrSPKQyscy9RfJAf53PytUGg+KrbAa2xEUaMX54m1Aq25O5D"
    "YeasMI8+XqFjI6TuSPClzxUZsjRXbIhhexnWxOJs3VOGfb2wZT1s6vZXr5VB6V1GAVWOMiWCBZxHl76Ld/r7qCdehVEJgGFWfu6S"
    "z2qDql0Sspblu2yJTOSOhMe/TyiOyknlSl8OxDPRbABJN0QfNImiVZTQbZHS0GxvVmy81iZ2GiZPO/J7DO56Y7OitcNDXx/D+pW7"
    "UVcIaeVVGH8Cb7Fo/J9Uusc3QE71+1c3OwzeFCq5Fh3ZhRpbxXt5P96Fs1SOg5u2OC0FeBZOLXqEY4qDsxq5RzlLkU6HWKp61KqK"
    "ZbfO37/9q7wudCv/J+1y/d8NEY3BX/zJWdQXP8bOwRQrlWGODj+Mp8P+QhdxW1PtSo86iTaGeIL8jKBCYnPkoN1SIJgrEn81UtSN"
    "J9pbNnjcsjvGO/7tAdzCiygjtXIJn7jBLjOLX8gSwb+Zv4fR9Tx25hYI72Tia1/m9HeOcTLXyxQRlsuuofSV62L4LcXxCrVaifZQ"
    "GadaM1gX2arlmn9j0xnFW6TgDSvWzCi8WZcpF6akZhGLK8+3XpJELy4bQqKgkJniitYENDdbxNIhQgkPK6aN+V/U9YkzonbgyBj4"
    "uGPqBeOvEDjkvFYX+AddQ5fLRFKp+aUlm1DYsujF07fNQscVoyual056LM953PLeMJXtEb75jyX6tGZzk2LvLpt0XzeRjf2Erk+j"
    "13eiMyJLI60iUfe4E6VEz0m2nsxcfoxe+TT61WfhFeCsTPc1q8Nw8EktB58h0HUmYL6iOVmELVFfP+qnRY+RwHtF8HdKwJwNvkWD"
    "WiJzljYULRasdTVXRxVX3mARz3sUj8KFsvFqYW2TTWezR2yTxruvFXX77aiuDMo7jq6eQ0nKUxernC5U0w5UfLvvOe6E/dQhlIfa"
    "HHp8EbV/BOvkSVaPZpl14cWzlvBBTEF8LgfPZz3qwv0V9pJIDOLxid/+U9551X18af9zfPBQK60dcfYeeYje1hjnCiO8dO7RhgXC"
    "JdmrXFhJZJtR4Va8as5UaFayh2gshSuAt9ysaV9alInbdTPuf/0Gl5s7XN7zmTfS0nMeryKRyH8fPpFEFnxgjyTyGWYDCGjMl3RT"
    "VgTtFtDhddjtv0zlxDGOfeGLnDtcZcppZ9pRrJarFGsCWKjgVErErBKVaplqzTNmkaIzbObQvn8e4ra6qwXucmFXVRMpKLJVmAAk"
    "61m0tCHal0XVw+R4vllcg1Ys82vZuFIqyMMOaxZFar3H4s1dHhVR6hBhrouSJ42a6bVE0nxfFOxdEhktY6aecxTzFYuROY/RaU29"
    "ptnVrLn2Q2GOuRF+8PEy2zs8rr4sQueeEMl9GVjThtDMtNBkoyGIXYVlfxgsUfKTayzYoym0+ylY/RqcX4GDNnoevFc14UFYmNS8"
    "8HNBKWtWi4rhKpwoaVOIp5Riqg6HPM1kkN4ZUYoGMy0whTR5nH/EacMpXbH90bH3c5f+dYq+7Yor5mFl1WK16jE7q2krhEisLMP8"
    "d1CXZ/BarkINvREyIyhv2JCyvOqIke9S8Tsg/FaUKLK5UiQegg3PotdEcEdbSOxfZv25SbqZYnhYE94doXVCk57UMgFg/6xHSFCn"
    "osgYOon3S/vYcez73PriaT56fT9zW/fwlQuv8tK5lwxYy2co+TfaLESV8lWNxYxaZ4l178GOtVFZncJxFYO77iY3fQqrskS9NEs5"
    "P2O4z2eyHtujMHpgmpb703iVaeywL9dixWwDOzCngkg5erLgZXMIZDRIFgS4Y4VR9WHcqb8itv5tXPGpz7P+6Z9y/rs/4tyxMtOq"
    "mWzcMop7Iv4aFY2laJhcuUapJgjOwBAkwNM7dXhuWvOEBT1x2NWk2RVX9FX8FLbP84GyokO9HMhvis3WggzMLctMf9u1ZzbJpKeY"
    "FgNO7dEy5vH6NWFCAv6VcGn7JHdfey54BF0uuQ/2esV3xuDcrND8pf72iOByGXB7AtbfYaHeHWZpzib6aIk/+BA0b7YIDcjMyKWu"
    "F9HFaeMpYiU2QfIesMXLQFbiASO9iTVoOowUnzd4KiriLRZEBIHll6AtodnYKXLr8MKC5kxNEbclW9BMe9BmQ1ZqrsCYUDpfRnjA"
    "0NoMuVCZOsAQDKX41JBRmoz4BmhNtwubYoprtkJ7ykIvaFYWZKwszCaLcLdC3ejAFrDScRjahepoB+ckXm4WJZNICVsDbege2Qg3"
    "obz1vhAVp9H8zGwYVizU0SyFn5zE0bN4Cy75gsW3jit+PuGa/rFd9HjLr93Kr3/mBr531b/QFM1w3S0J3v+YxfePHcNS4UBl/TUO"
    "sbKlH5fCJKaicRoOkdn+BtYMbSau6sxMDBu3xdWZE3gC7BNhIqdOMTuDtlb5zc0uN+5r5c1/sxtn8Wks+Xlhi+rEIPGNIdzaBZTM"
    "CEQQy0R/uaOBW4x8bMg2Dd8xqQo3YXW8A6/SRPaZnzDzk0cYPbbEdD6G2K9F7DLzBYd8pW4INBLds1WPkhhnulI3KAo1bZoHIleZ"
    "lxpAbIAEwiD3zkx5FaJyKTpOS0qxrKXJ4BozDMmBN8lgTGtWxLNZgCVKYPmaN6cV190Spfx4xeTPBnh3yczPcIyM3ilEr7P4nec9"
    "XpVIr2CvdIcs2Cber3daVActXJnLzHnYaY0WSyTRGRIKagdYW0Ft60P1X4NWu1HFZqMUTXQJnVtBtb4FwklY+ZAUi7AaEXUGeLEm"
    "0DRs+X45JR7VMK05kYf/HBP/NW1OPxEdkGn2eUtx0BGhnteQMibta5wCcjTKnqtrybuVGY5ILlV0NU2y+0O+e8yRU9DS6tE6YLGm"
    "W7Q9LZOnmkLyFQtLerx7yyhnP7oWQY9GsUVgKFJBTy6gRhZQvafR/Z9Fi35mqQfSe1Atl0HzW6CtjHfLEZLXpNFnS1jHxkg8eZ7d"
    "xRqJZsWsrYwKdevxE4x/fZSrusrEb1f82s+m+f6xKjGRZhcOqk8BCRp9Al9IY0U6SazZRlUUicMdlEuKqZkF7nr9nXhWiBce/jYh"
    "PY9TWfFFRdyyQXVqN8aMV2V6eIWiGWRFjMmFHe3m8x89zTVXdXL1H6zBZdwQFVQk4Tu+S91hRf0TwQgFC2lezGqTUB/Hm/pbiO+j"
    "5a430HLrvQwceo65p18gM/sykWLB6N8UxQ7VUCBD5CphpnIuowVYKnnGeV6M+8T6p1R/zbqo4CjmPMV5efvGWtUzE17Je9em4L5b"
    "trH3yhjf+O4Jzh2rITzxLk9gepqk9Mizmu1Zm6ZrYjgvVwilpYUabIKA6CJcZZEXrzXbdNRcXq8Ud0YUOzoVxSHY3wzZZ6Bl3GVd"
    "XCMm706/Rg2Bvc4isqVJ2jPo2CAGh3q4RH3k23jROULX7oEzg6jmDdAl3/gEXtGBWQ0HK8Z3WPUpLNlQomZSVKiUfz1SBUWX5SFA"
    "T+lm9ovsowUHHL+gb3CmjFN8Y/AjS0Xaf+JPLbWADJ1kzC6eUXIqyORQjsoTDsxZ0DkDfQua1QEY7HCNv4DRfpTtNKwhbfs94A0D"
    "WM059P4F9JmQ6ePa4ggyHgLhY8riGptAi6my/RME26r7d6H7t2ENbkAKf2/XekLXbuaOq05x65NnmDolbCbF6Mwcn/5zMalUnPts"
    "jVenNW0yKdaiYxqiroVz0OAKJ9E6iVu3KY4NQ7yfnst30NrdQcitku5Mkkin8VZXqCkRj8/Q1t2PKk8TqqfI5mY4tFBhq9JMHF5l"
    "y0094E4wf9jmJ0ccHjkyxR/O5rj9jzZB1zLu0qjPQxANDwG7S+FtR9CyESwhqJSNrIpxzKkewZ18FRXfQtPVd9F09VtwJfJNHqRp"
    "6kXcqSMoNY6drVM7C33noNeFBbknIcGBKYO6FXVmaXJVhCZY93v8Uoo4KemBp9iyt5+NN61n4+VdxBZW+e/PPM/3jtfMqbHW07xP"
    "+2KRElzltNj/Uok735/GHa/6ngYS8RuVcCAvbvdZLDrQJZPVDLwc0vzI0eQPQUtJs8OGLRst2rYquErBxjhkktQ9i/xSCo7YqMow"
    "zvJZctkWmpJNNL15Ld58O94pReS+PYZjgXvMFw6WiCyORSPgHNSEdirsWxUsWzhHxVjcMl4Vt8WUGBEZbYTruxVfK0Ep60OgjQNu"
    "QBMxNYCPyHyNvdnokpvBRYAmFszIomd49UYRzrW18RVYmARnWrNlpyK1NoTbpNFlF29cY4kqa3cZve9e9M6voys11DELb1TK8Dps"
    "UzAYRhU8UQtHLyl0qYzLfqzUfgHFw4Z+vG0DWHsHsD74Bux37WHt40ep//AskcMO+So8ck6Z6WZvBFPoOIYi4UvEVomZVMVTabCb"
    "TMdHCxeXONkzRwmp3XhelK985jt09Lew+4HfIWEVGD7yLMXl8zSnMnS0NUsTncl8kVyny9SBaTZf32fSnce+v4Qb0lzebfHjp/KM"
    "jB7i3vdtovvWq9B6BDc/53scCBcgJAg9SYWCpxTLtqgAx1B2HFUdwZv7MkT7sJKXobddDdvegy0zYG8OvXgY+/wRes+font0mNrc"
    "HIWVvF8jlP3JdS1sGw5FpLeN1vW9pPo6ae6JkumPQJcN51cZ/cJjfONbk3xOxGQD5ugF0UOw4BpPevmQtuB4WbP5hRprbvL5CEpO"
    "AVkopq2KUWRgvUV+xuMZybGLmhZL0RuHbQOiP6VI9yjsFhiPK2ZGLCKHHOami5yYgly1wmXb1rLzjpt5ZbJAenmBbVe10rJxM6vf"
    "nia1LwGRDlT957j5SYO8NRqiMkspadPBsUXq5Dse3v02zhaLyLP+KSdd32sS8GReU8tCSWjpl6zzxrDPTIYaHfBGttwQG24UPDKI"
    "WhErzECERJDt0kkf82BbDDIpi9UpzcqoQ2KNRfM1Iax1lpE31MenoddBDbwFtfg9vym7CPq4h3dao1oVWgoO0c7PapwFmVAKgRzc"
    "kw61x0aINI/gipnMUDvhGzZg33YNkU9dxeDRw7Q+doHux3O8OOYX662EyDsxlt0kq26UJS+GF+tB2c24wmOUjk202UhBFuZmKUzO"
    "kb7hXiqlCqmuTn75XTejKjVObt/J849+hwtn9rO6PIdVk8uaZMSFpeElisU+QpUenn96hAOORZcLN/QrTk/B0b88wz1Pp7npHVuJ"
    "7RiE+giupEXVMiL9oMLCyBLwjt8iFUCKks1h5BVlsefRpRcQ2p2Bbdvrwe6EzmZU573Y1z5ACJlRrJCsrdItQplijCrtoZDANATv"
    "IFDtKYz3kFSqY0sc+/RpRn4ywYEl+HrRJmZ52OKcLqbtwEMK7giZ2aYZF3TYiqcPlxm6MYO1I2TcFHXSV6OQFWYO1zWKpbOuaaEL"
    "t9yNKibDmrNFKf004cN+nbBYVnSH6vRn4NlKK6VonL7ezVhbLuNEtpcztTHuXhclem0f2YNhlCg2bNiJp5ah8ARMjqAqq37hUtPY"
    "Es8GwLkAy0c8ms/UiF9vIz3O1GnNMRF9zvgn00hV0WHMSl4L9I3HxRToIqI3EPOV3dKwkpzxtGkjSbSQYljafjlxRxHjOQ+zKERg"
    "QWYJ20+7NIvAkdA494RRXU0w/wJq4M/Q686iVw/DoItaDsGixi14yHsUova5WYuaMIscgQGIYZ3w2i2SKkR2yqF0eJHQQ4uku14i"
    "uaONphvWkLrtMq65vsqO/cO88NQSL41HOJxvxrPjxO0UITfFqtVCSVTb5AzX0p0RAFodJTSiplaaN/YRj7gs58I8+MP95CbPYYVi"
    "9G25mvmZC1SzecpukqZInVcWa9zfXUOdLjJ2zuXQsi/J8eCkx7Gij8ptqSt+8WyO40f2c8NNney6ezOxrXvAuoBXnMQrF/zZWVj0"
    "Zfy8wuAvg4GabwQZuM0b86xX/I6ZV0IJGE/snox9sE+pMs1NyX0EJ1MvGM1p24piEcMdi3HhsQmGHz3FyHien9UUT+dFnV7avD7w"
    "Te61DK4OufClGPyLhimRTpLPAUceLLLnAylqc6u+pVBDtl1EBLosXlzU/FReT0FTEjBioNQkbVZh/bkqQiISo6U9xMPlJkZ1hrbo"
    "Wl53+V04ba1867FxMlYHC5v72dDVRe67z9O1L47XvQO1+hX05AnUfB4l1b8IUol201qbwises2NQtBWJYSjOurT+ZoK+J6pMPe6a"
    "9XNDC/xwUSbcAZQjWOiN08CcAMGJZj5onHANaGzjdJCSUMTIJBWU40WC9pWdcGIFTpc9Q+GTz7U0Kbb2QPmYQ3LGQe2KwI5ZdMdh"
    "1NB7UZtz6OqoIWmrl0RWxcLq0sRbo7i/cJl2XNOyG8v6NZdIhUSX6xSM3qRFm6ewpjXRqSUSP18i2QRdm1M0b4iy87oUAzsVrSer"
    "vDrRxnhBRuZxwqEUE24YL5REpbp99baaVI8R7PZuZvefwFmtoOcPM9bfBvUCzI3Qsm0TVcejVHQJh5Jk0g5LixVKG0Tvc5IffqvK"
    "UYl8WqAjijMr8A9FeMtGeMMmyK1Y/PiheV58dp7Ld7ex9aY1tOzbgtUtY9dJqM7iye+qlcGTWbycCDG/meDVUVIfGed5WYySjob9"
    "v0v94JRQokspO8FomUaxktL36YZslOKRVcYePsXIL04zvlrjdBieLlhcyEqLEqQHIPdWNoERVAiUYb5Rg19Ja67NKpY9aLcVz47X"
    "2TLqEL4+ij5RRXX5sphKUInRGBfmK37aLIvMDKE0th2jIIwKHSYdi7Gi0zyU6yUr70d30Dd0Ez2XXcdjL45yekFzebvN9rv3oKrL"
    "NLXUCV1zOZ4eRQ//EKZyMOkaLy/5nSrrUh/2mJswMZRmB855islRj+tP1Gh5u2bXBIxe0PRlxD5AsyjBVFCxRi5FI45KDSl58zDS"
    "mkE0kH8Qs2w5HnKys42Ujl8ZCBqzJtvDwrSbpHecF3y+FF9yzBQUmeOaeESxKQrRE3WoCob+/0LnN6HjftTQExAaw0ouY511seoK"
    "d43F9gsu5dOKSgRahX6g4XhJ5EvgtKNNOytT94caaekEiSCrzLFeKWAdLBOKJmnvjNHbr7nt8jyTxQjHpzTHl1PMumEzPNK5VZQZ"
    "UiVMu9KdncJORQhlOqB1I+7iEtd84N2cf+QJ5k68SKgpQ9PAVYSq49Tq5xjs7OCxGc21KyW+NS8ce4uwuDQGDQMpQL92Al5o93j7"
    "Jo/rupQ4PHFk/xKnX1lisDfE0N4BOvYMkdi8lUiHhUqIRJk4h4v+kRTJcb9esaWTJMl2o/0SKF8QxzLN6qi/ccoWerZG/twSc88f"
    "ZvzgBWYv5M19m0oqHnJsjkx5xLRnhpwNKU65o0ZeKagDJCqK6PFHPHg0CbGCFMWarKV45ntF7vjHNI5M5KK+MaG9LkypEmFGOrri"
    "MmNkmiwykTielyLvRmiKtZJVYXJkqHotxKMZNm+7gY07NzJZSfPySYekneb196+np9dm9hvP0HlFM3pgJwz/KYzOwZSFmlEoqS8F"
    "459VFFf81y5rdKoG41Vfmn3iv+u09Fu0rg3hLTnUin4QNdmE2ez+CRUgt/wToNEKlegvI26BR7+pXUbv8PNlbXBCAi7yPVb8IuOC"
    "VPoy4LKUmQpLG86fOmqSWUU6Kh0lzcaqRUs0jN1ahfPfx9v021AZl7Y/9XoKvXkFLe7fPVXs2+HaHpv9T3vGxK2n1eLxkjbEFMlV"
    "syJZKnvPqKMpQtLpEIyKHUaFosTrcapjCYrDcZLRmMHBtLaW2ddTobcY5mgpzkwN6qKpLt48RmVL4yxVULkiobUD2Ou2U7Fj7Lvv"
    "Lk71dTNz+ijr1jTT17QdtdRLRs9w6nid+18JcaEqagMm4TBpiBGkE3yM9JwXNX+76LGzx+OX1rvc0G/RlIXcqsPph0cYf3KEdJei"
    "abCFpnW9JPq6sbvbiXWkCLW0GCI9sRZ/dmDMtmWqXsUMAbJ5nKVViiNzrAwfY/nsJPmRJbQUfDZUm2E2Y/GLeXhh0he9kqgfmL77"
    "k91gQNjwrm5wIGSDHMjBv7ZofsNWrHpK6lzGcpqZB8v0/Faa2nOrqBYLe1cLi/sjZn4gvAOtQ4TsOKlYC0sVi6rwbWmj4CWwIm24"
    "qpP29bsIp7vYvLuPU6eWUcUSN1w5yK239DL8lQfpSS9j77kDii/D6BMwYcGodLcUTLvIRCs3r5hakoPPV9U7W9WsmJanIp9VONNg"
    "1zySMRDD0oEwSByWkkVOO1m/jfTP1ADBnNRvhQbmCo/P+jtFMtRGxJCUT1qicuAJG88UxgFYSmoTafrIgrwgY3pj/6MMsyo07dKS"
    "seHw97EG78PbeAtqoo73XJxqYj0nn5qkPlDlhjun0FHNVkeROKHwwoqbIopDnmfqiwYbty7ivOZ1CVlEBFBto5VvVTWeeOvaDgv1"
    "EO5ciuJcHDuuSSZKZOJhBmOKbChKwQlRrQfSjlKAuhWc06cM59TZ2c47PrSX81uaGD65jj1DTejVaXJTSRZGDhKdnCLvWKQTFqvF"
    "Mp6IbhkTL1kEDnUtmjsellYcmwlxTFrG7Q53D7m8YUixJynHtkW9rCmPLeNMLlNJHhd0BroNogMR7IE4OhLFmrfw5jzcrENlsYyz"
    "UMPJuZSLmADV6LR6aZhptXlqBY6Pa+aXNTnRvZHGjXRjLUhLy1QG0hakpGDVmnKQ45qIGJBhpNb7pxK8MQMblsTrQZMJWbzwWI17"
    "72rBfn0bzvASbOpg8SGpURpB1D+9xvI2VR1mU88glfAQhVWp91vI9Gxk9+61rORtJhc0z/9ihA6rzLvfvYalQ0dpLk2Rur0Tr7MD"
    "jv8lTEivV6EXZbqnDaLVm7GYWdIsiC+1rTlX8f3r5D32mg2rKU5jOBWy0ZMhzZYoPCerPshw/Ja//5ovFsGNNyH/KPFR2p2mj+zz"
    "js3GkM/L6xA7Jdn1sjFk18mARRakLP6iB2NVTYuwuMIwU9GkipCaVYTO1lFH/x7rqs+jt54lNC6COmF6rsvw0I+m6Nhus61wniUn"
    "SrRJsXZ3kmVdZNuix7OO4vmKJh/ovRvXd/O7RWfff9qWTcnzZxdCtK7KK7YqBktTrEWZz/syiJFQlFA0TSwa86X4pPOikyirjJef"
    "4fSPn+Nvzo7z+vt28Xvv3cLIhQLTXpWMu46Dhw9xYVlTzGZJxJPYom8kG9CK+0A7A6kUA7w6rrxKZYTkmVoM86XFEF8Ke2zr87hB"
    "ToVBxd4mRX9CkU7ZMnY3tE666sb82ex4uXFyMwQdK0exQMHbbJZqoiOqOF3QvLKoOTmsmVhwmRdZU7lPliIeC3LyqiYVV6RM2Avo"
    "jq4mmbJx65qZsl8XNDIBqfFk6vyXSfhBSmMVJMJrwnGLl/55kRt+uhe9ux/dciWjw982Qzq5pk4tRqHmi/+GSNHZ0svRBcnkeolE"
    "u3jv269nbLzA8rLmlZdmqC2t8K4PbCFZX6J85AAdNyj0vhtg/mH06dMwF0ItihsLBq0aKmnKixgarci9nKkozklGFOB7JSAvytpc"
    "hnSfolIRZRZFf6cZKvve1v9DrDFIgS5thTa4oGaAGEAkZOFLnivpze3r0lzWEuFTryyyavmzAXn4WaomYvv5ecHRLNcVXQ5MFzQ9"
    "WY/0YhjvxKuodQ/BmpuwdxbxXlmiLRxm8851PHUoyYZfSdExf4qydghvy/Pq0TAnKh5buvwO1Lm8ZrEAK65FQaS0IxblmmyAKAXX"
    "9zOruxISymaOIZh6wf6ooA0m3RVJ12qiq228eJMkOjuNw3z27JiBb1dXi5x7ZNSYcoyvvIHZ0RnjermzN0KybT0lfZiCk6ScLRCK"
    "9YgTGtoWVxohneSDTSD45aoR/5JyUynXyHR7dcXJUcs8vyCRNa3oa/cY6lYM9ckzSntbhNZui6So6S3XcFar5AouqzmYndeMz3os"
    "LPlKfnlZGCY9FRUJIX/46ahEREFC7ogphgRF4GjmXMWatEVvJMzG3hgjiyXOz4kunF/nGb+NILBJ0PvxKvznGsUH6ppiF+zdqHnh"
    "eTjyjiNs+ey9hJqLDJ8usIJIjcdRtuCsMlRJGbj4gWlN1YtCJMVNt+1l3WAb3/rOeQa6WsiPTXHrngw3X5Nm4UffZ/v6Ely1GS27"
    "7+y3YdL2U55lhbfqw5alre7ENLYgZ204UfHlWwTfZPyOpSCWGlVyUEGw1rRBvrT2gHfyoo/gJS42vnrmayp1l3BjTT0QfCzTYVGO"
    "k8/tnyywMKuMu6Vo0ki0lbpBfpAQH7Kepk94A2FxcpGTQZOwlRlRJ0saWxBtR/4Z7v4FbNlBZOkY5ck4GzZq5l+FEzMJ9t2xSDjn"
    "oO7ew77HH+FH1RCvjNusS/gU9lRgMKHCIfJhOFtWZlCXtMPmdVWkZairKDtK2JbcXPQwJd8v+UbXDaOtkIMKp3B1iivu3McJFcVu"
    "DqObM7CyzPyJs/zoEz+k76a97N6Y4qVXR1C1OOmWfvJL85BoI9KyHmdZgHVB21Jam650dYQ+WfT/rmvmRHAMF0F8hqVisExEyufg"
    "ZM7ixAU5KVyDBI1TNqeqcDPE5aWGuJv4tZbPXfZb0jJKEGGEdEhRlF5DYIvUHPURnDIdlq9761VRnjnncHbapS2iGIw50pg36m6C"
    "lWnMf0wgDKKktMCFNP+xebj9Zos1tsfqq5ptgkI47pD/0x9wLAEPTYQpqzAlJ0rVjuCIYyZJ0pkhim4bEddjaF0Hm9a08OWvn4ZK"
    "gfJskQ1Jhzuu62LluWcZSsyT2hPH69sHs59Bz85jMM2S8ojWk6ipCN7JUsYXQF7iiYoiq7U5JAXn1GCgymnbLLMKmQJLTZaERKs0"
    "avxNLoPk12ycghSoURFfWh03PtfQnRVYhByTwzUPyVwELyJmaFJVC9hKoo6kJDJaFvJYWJgSwoCrinaoIiY3XfKXTAq2d0H1O6iB"
    "+2HoAqm8g5N1WdeW4MSjFbbc4xmsuje+yrV/uJW7F+o8fWLC9JO3tdu8MlZhQaK7eTdhfwF4dSxPhjthoqEENaKI6pA4IF5cNiLl"
    "Z4expSiPRqnmpb6sUF0c48TjDm0bBula38fIhRIb7tjBrXfv5sUHX2Dm3Apb33EdyZ39PPPEK/RvuY3mzs2cO3uKVPduCtlhdE3M"
    "8cQuSbo3JXBl8QsMooxxcTBYAuEfOL5UYTB7lxsmG0Ja67KwZRNIQImjKeCSjghVVSH+zy0hyzDIilWfxG6EsV2I2T55yOjh2xZR"
    "+Xk1j7YwvH5XjMfGFPk8vGVrjO0xh52XNWNXi7zvYUWlbpEwRogySfYtkQy+P1CanC9o3jeq+UYL9Ak0eCtkPmRxtCPJn/xumeGS"
    "OIbGqElPLpIBN4Vlp6l4aaxwnES6hRuu2c667jBHRFQ30cT6jOKG9WViqyOk8hfoutXG234ZVA/AxM8MnVNIOkIAskKapWmYuCDQ"
    "ZanxDA+IkQD4JxAdOe1kU8gJJuR/V3b9oqYsEI1ezemYZTzr5I0ZEeyLetXBBrj04UdIHzf+Wl3gs4PkmGmoBkinqNm0/7QZiklT"
    "TlZ8UikGIzJF9IcP6ZDGWfGI9FpYb46jr42jF+ewcv8IG7rwdtyMyj9KuqRY5ySZe36ZV85s4urU8xQffYnU6/t45/8aYvWPVjhS"
    "LDG+5HH7UJRnxx2mPBE7rZOS6aqyKYiLu+sYSZBkyDORsxqSWiFs7HNc4egqEbJycNwSkaZN1EXzpL7I4ulZcsUil1+7hRgeE6dG"
    "adrUznv/+K2cPz7Fl//tRX77vVt4z/tez49/9Avmk2n2tg2xY+8uCjdUefKRV8gX8zjVEp54TtVXzcDNWCBakhZVULpiCDe+nLZv"
    "nyjnqiimSb0Q1KE+VEJ7poZZ8er0SEEnwgBiUyqdUpOu+DZJibrmprVhE3SOTjpsSrnUY3B3f5idV/bwnRfnOTpa4fL2EFdtSdOz"
    "ssJApMqrHW0cXFwkKZo9RqDfB/n4xbDvX2zoskrzzBmP12UsPnIZ7HijxXMzmkf/IMt8WeFaSSpenLqV8Bd/qAVLFEPsBLYVZuvm"
    "9bzh1g3kFldJuFl27WpGTR2hqebQlVtlaGcJxwGm1AAAWz9JREFUb0cLqiUN059BS0dOVq5ZzYrJZzzOLiimHGiPwnBJptaKHktz"
    "2g1auCKPaGk2yhoNQTqmqeUVlq2J7o7wyhk5HcWM6rVs51IMnBzeAXkvkNAO/gxk9P10SI7EYAAmSFFpccovlu6MRFhj8atEXUzx"
    "q72QEjrjosfupGLnGyNERLZFwpVogwpFabOFkrn4lu/ijZ5HvfIqlLtYfHacg1Mr3PjWYSIvnmUpEeEHDytWlmMULZeJco32cA0B"
    "BgrjPx0JU6grVpCOUJy8AQlY1IQ8HWolV5PisYWalaAstkHRZkLJDgqz47Sv30Fz7xDLy3kKKyKIVURFI9h23JhHeCRoGVzPxsvW"
    "099t098Ro7s1YuxQtw3GzLDnwKlF9r98gamZMudOTuGKYWA9Hwh3CmlBIn8FHH8TGACNUbWTOkVStf/XSFdEWyOyLXC9Ir3NNp2x"
    "kjHZyJZcBlpscx+aQopC0WOwzeLmrTHyuTpWzeGeD2zlwLFZXn6qwK/dFOI/flDgZN7CToQZtOsMDEb54VnN4WyEYl565wJ7lBPA"
    "n0b7vbtGMvxaW1c2g1QzmZAi6Wg6LItVK8aSEycW66Qqqk9WEiVqe5E+1q3fRqKplQ0D3ezb1ML5k8O4pSrZ8VNsaK7yph1RtvbM"
    "k7wthN5wDaryfbyzj8PkKrxQxw4rFl/UvPwqTFo+E04GsVOuMqnhWtkMnma0KvvEhzoI0f/2dbB7r2L1IIRiHtEPp/mjvy7xzJzD"
    "tEDAg/fhS7/8P3OA17QR/I1gSH9B90cikOTZeTEiCE4HuWTyg6T7I11O5WjWCVehDr01j/V746x/dxJ7qYj7szJaxo8CXZWINizn"
    "/DKU/glrzd/hrY6h5ot03tjDju+vcv7QADuap0iXHBLpMBMXCiSSIXq1x2wRWvujZMYKtCqP9QmLkbJFwbZ9S1FZ/Oa8qxlTD8vN"
    "41WLNCdbWMmPEI85pLoGWRx+lfLqBfp33Uy5UIZwnXp2gv+vs/eAsizLyjO/c+99/kW88DYz0mfZzPJV3V1V7WmDYBrhWggNTgwg"
    "xAwSMsPMMCzNGkmDNIIRaoQAIUAgZFrdtAHUvquru6q6fFVWpan0mWEyM7x//t4z6z/3nsxX1Q2z1ty1YkVmRLz3rtlnn23+/f+x"
    "yK9y4xRHDjFzzx7mL81y+bUtfuZvPsxdh/q4dn2XcqXCSF/Exm6NE69F9A9XmN47zsL2ItWpYTZFVNpcw4h/3cnFampf3edsAcj4"
    "pQ/qdGbTSpFj6knadASZzpUIkxrFgTpxtU3FtnhgxjiQmjRMSoHl4X0htSTh8HSJF3diKoWElxeq/P4Xu/zMh4YZ+9l38TfDT/Lc"
    "c3BmI+HF7Ty/8pQETiIKxJTFm5kxZzvlmSDmvinLK9c6dJ2+Wlrg0DSZctOCvgtuVAhYFK6KGmFQoVIdIEpqbDfLDNXGGByepFaK"
    "2NqokxvZIdnqOHHElbkLTNhV3n/8MIcKFyne3cLueS8kz5Gc/3Mlc6IpTMUJNy2bK4I5wEpLO0Bqdy0XdsP+BG5XQzRK55ZVpHkg"
    "gtvugEQztKo+/nDAy9cT5m90XUld89W9ZX9doWuEefiD/65D3twzAzhdBidE7BAqbkhb3VjXBLIauki5JA9UAh4yCVNBxF0/OsbA"
    "O7p0Pr1O/GwHW1DFJqPJ0IiSMrYBYeQ/hzkyQnD3z2Of+23iaJTphybZ+Pxr3Piue9lTf4Y7hxMaeZU3O7S7XTeIHS81eXg0x/x2"
    "l5GCdWW613abHClbbrSKbAYdmnbXeelFEVCZgPXNptOgWr9xDsJlh9XfXWly9qt/lsKVy31EQ/ugu0F3dYtctczDD0zTuXOIF56d"
    "5ZkXr3Fttcn0RB+vn59ncrDAvj0DHDu+n6Udw10PRPx5q82B26YoVQo898kv0WjvpgpWCvK1OiXurPGlJDV2sUjre8ovqt8nBLmQ"
    "JBxkfK/hzgNvcGM9YrLS5MN3G2phwOyNmHKpzMxwmULQoZXEvDbf4s7DNb7xqdd4rNLknmnLxpe/yNxaH3sHtvniRpWPn0/IZ6J8"
    "KnJriEb05rENyIcx90yHHB42nFqUVpcoRZSbpCGa8g31dIaKBdYaBWJHD9lPmKuy01AI1uTwzD2MTh5ic3uD5sYm0yOjTA92mTt3"
    "mctnznC40uGDxwa4q3SN/kM7BEcfhOIKybnfwl5vEVyX41F8Z4mXrdvZXZ6TEXhpF1LRsRamDBSCYctOc6HhNg33zFgnJBQ/byg9"
    "CMkHp3nxZxZpO+R9avw3J9puTj72tIX94XxRli2rzq8M4wMDeYYLAZ9fbLohafU+vaKoJD4HIji8m/DYg1WmfmqMKL9B61+vsf6M"
    "uvWGPpWvhhWXpRQdVC1c7qaKe9f+CN5xBO75PpJTnyV812EOz88z/9w27b9ygKONM2w8V6Brug4sJ2/VEb11tcjtQyEz5ZgrS5bB"
    "3Y4rwzZNQi0fckYlIWspm5CmQFm2S+zmc/XwFJtL51djjEL1adC5genkoHqQiT0lGpsLfPrX/h+mj97mvNupT3+B448f4/rhQ7z8"
    "/Fne+eF3k6/08cWvnOTs2RXufuAAQ1MjvPjkJSaOjtB3+DaYvUJDpR4XaErRTQC4oqNYTNU4tAOoaqS9NBXRtVJI75vg0F5JLcXk"
    "cxEHR8rsPZqwKzIb6blNBQxELV49b1ndaHLwYMT++0bZe32Ve0Zjzr3a4LVnt0iKEfPViN98JaQiVyZNg0QqODlaiajNQyJT5z3H"
    "hnlkj+GzLyzS6ObImcSt2VyoXCB2njdvlBuqHpkj1HMwIYnJUYyqzOzZ7wahmpsLDJUGGRqoUuuvc+PyHHNn3+D2Wsj775/i4ek2"
    "g+MLBHcdxEwNY0/8Lbi4jZkTlWXaaXU4sUN5gufartHpRri1ZAPjch2RNqwrTXB4JkNNrNY5GHm3wVwxdCcSin93klc/G3LmXJst"
    "6bB10yqmP3zB5yYYrvcXCoXcvGSW2Cr204f35wL3JiPqKjr6DJxBqgq0t2V520dq7P2+EslLV2lciJl/wrAjRUnRU6gCv2sobljM"
    "MSWmCVbT27MJjIUY+48w3/nHhAfeQXL5WUrfd4SZT77C5tf7GfqOUe551ybXv5juBLKVJUncXK4z0x+6+F/dzUf6LK/W2xQiSz5J"
    "GA/yLHY1IZZzqMTUBJU4WxJ5W7HbpSCBtEYW5Im3VsgHJfLD+9y+f+PcGZYvnSVfncAk27z25Sd47SvPOlXxz250uHz5QZqba+ye"
    "fJrnLp5KuUdzZRZeuEAuhENve5SNlQab16/QWJvLAJ+pMqHz/u4e+8a8upfiIipTHdvL5NAKjU4/U9WAwaDB155rOzz8kgD77R3O"
    "UiEJ2jz6+CATQy1OnlpiYS2gnh/l339+leNDhqmhfm6sbBILXKeSNRH5KCRMctx7R56DfetsLe/wyFSZwVrNda5zJkdJNPPS7pJo"
    "HgkDuYBDQ0WubuUphHmCQolGN08xrHJ0zwQPPXAXL524wn1H95MvFljcusGlk1dJtrc4PJDj/fdOcv9Ui+GhBYLby5i778ee+wXs"
    "mVXM1RBWhXMxOEqLByOC4zUmPr1MbTcFXgodLLjDmDhbVfvPeKPU3JtuWKY+GBCpD1SKKfxIlfXVSZ76/VdYrxo2lOv0RDp+TjCd"
    "fe/JjH3d3zfD9AcKffRHn15rMSpyaMWEsXX8QFGooQbLI4Hh+36hxoG7LZ0/vuGUDa98zTjZeomC7HQUtxlKqlntgrk9xH4jpjsb"
    "ENZSxXABHU31pzHv/4+E3aMkGxcpfPQezH97jfjSNKMfarP7csx9mzHVwDjipQVtiS3LmkmYLBnuOlxmaqPJc+frrFXKVAc62I2Q"
    "thJjo7qxwtyEtlWFSHJbMVZxuSNzKKlC7yo4zRsbzC6dpTw0w8DBu9nZatDZXkz/NioS1foJq+MMTO5l9txlpvaNM3DwPhrdiCRu"
    "0tlZd1pcnWaLs08+SWVklMpgFRNMUV8V44SQE8UU2alqsWOYdvqdqUgf6mKqdJxnvG+SvYN5PnL7MuXxHMlmnctnF6mNlTm90M/a"
    "lXPMXm2yerlLWN/lPfdP8Mdf3uZqMyC3EbPR3mZmT5GB4gChU6hXM84y1Bfwrv07zC9skS+EtLc2+PVvdmlSdiVuLRQhUAXrkETX"
    "gf4+7prpZ+XsDoOjE1Sqw6xtN+gvjPCdj76NVivmB9/9MBs763z9+WfptmJKdJnsg++4f4wHxrcZqa2Tuy2Ce9+HvfgvsK9ehLkQ"
    "lhOsIMCLWRFmPWH5V1e4uKmisGUsgpmy4bzGQ6XL7ByYcV7/UNNy28MBffcGtN7okvuRMsnkfXz1b77Mpdiy1BZeKCvkZIsgpXpM"
    "f3ZzAfhcwB+OKygbhXSY8Yw/Ut14QcI7gaXZggf6DT/xd4sMDbRo/EqT0oMBCrHP7CYUC8bReSjFkxijqpDa0vhyh86FwIGV3GLT"
    "jMFWiH19C9P3M/CoKMwbJPll8h+5jc6fP0d3dYDqAw2G3kjnVk/PpcSm11UeM1YOkZOv7vCDP3onxx4r8i//w6ucbhpySeQ8sbxZ"
    "NckRmIim7dCnpo2x7MQdhykKgg5WNAvKBYyaZy3qK6eprxQI8v2UxyaIk2Eqg0PsXr9A8+pJ8tN7uP3dj1OIAr77e9/J7/36Z1le"
    "6zIwOcHmgk5QTbFddhbOsXMtITe8l6A8SBB1iZtNrHr1ujuiVnFYIq2GNkGpj07cR3H4Ye4vf44Xzi3ysZMtfuKxaxx9dJqh8jA7"
    "NxbZKsSYviqzZ1Z5/J5+jvzo4+w+/zr94QBxWRQp19g7HHJtN0cUVSh1O06cu1JQ2BLQ2Nh2Rar+IryxO8j59aKbZFU/R0UE5QCF"
    "fJl8EDG3btlsRAyUxzm4d6+Tqz08Os6R/YfY2FhmeXGN9cp1XnnjvMPXjJRyDJsm77hnkgenGwznr1E4VIb73g/X/hie+gZmPsKK"
    "eFXGv5RaXrgHbnzdcvYyLBqhCdKeU7cJi45h3Tpe/7G8YW8bpo7BxEcNnbkuuR8qE0wf48TPn+Tkwi5LgsoID+XJunxhpwf97LkC"
    "33T4WQAtAoXRbrVkaqSqCg3mDYW25e5DAT/10ZCB7SYb/85SHgnoDMDJEzYFy3XSHsFUwbCvahwk4lALFl4M2NhKmK4Z+mNLUXz0"
    "LUknRQTn5jGT/wBz5Dch91VstEj49v0kT61RPTZJd3ST8oUNjhcjCnMJ8ZbVhBxNLbDQ8uqX5xl/cJjD/QbTlO6Z+EW7lAN1BeTx"
    "U7aIfBjQ6Fo3/yowQKfbJFBMa1X+zPRs3YBKl6TTpbG4TVAaJB4coDQyTTRgmX3ha8y++joz9xxnMP8IQ1NTzL/238gN9zF06E7a"
    "27s01m84g++0u3Sbu+THpok3FymXAsLKCLvra8RavT4902JQU213nT945iC3PT7Nj78X/s8/eIMvPpswdbBEsrPG8kaR+laHh46s"
    "88ieEuMfOk58YYdXZivMN7v0d2OGBwaZsxVeOKMG7A4DpQIzfWUGjWFybJvpSp5DpYTdoMzHTlRc8y0SdYsxjA8oV5ABVYmEq9Ko"
    "QgQHpmc0fU8xqjCzZ5RXXn+FpJMwPTnFG+feYKyUd+HKADs8fHiQx44YhqLr5PYC978Xu/F5zFOfwVyJsNdirJqRom1sGHL3W7Yv"
    "GRbmoSE4fpyOlh8UmiKxPFAwbvKsEBhqdcvw20JqP27ornXI/VA/cXsv537uFM+/scOsMdxopPanQ05blSxf2FHw6yOdm4mxTwx8"
    "F1grRTVXjwlSIrInNByOLX/lbRE/+D5D7lSH+VcMIu3Z811wyYZc+JOYq1FqfEqmPzRgOJqXoiIMjcCry6lelN7/0ABMDEjcPSA8"
    "YOFoiDnawRx7N/bor2DXv4BRbf2lS07DqSGU1hc3qKzs0h0MePmFhDMCyCmvrhgWdhOWNMjRH6WCbwdqzC51mWvkud4MCEt5ttoF"
    "V2GIjaJbTSyFKDjoqj+rVECQiq6gB6qIZ5GiwqdiFdu3H9PtUqhNOjKteGuW5uJlaBfZ+8CdFAYmmT95CVqrJPlBhwpV/ttpaGDb"
    "UBwfg90l2rvLVCcPUN9qkdSXSJopl1uqbm8IS33Eg/dz14EVXv/fTnL+jTWe/uol7pjMMzCZI9da49AHhuHe73Gw4eR0iy/8u1N8"
    "/Go/byzXubvfcq47yjeu5hybdj6w7C0nPD6U57F7Q46NLnN6Pcf2+gZPbuzlky8FDJRgtD9y0GOtwUgD+7ofkWWz3qEvX2G0v0bQ"
    "7TIyNMLRAzPMzs0x2F9hp96iuashnQZTpQLHJ4q8/YEaI0PbRKM7qX5E8xX40m/B1RA7J+ZwUTGqpQ2BFoj4e75s2ZBkbxdabSfr"
    "y+EatDPaRiV7USum/FiB/I9Bp94i99hemieKvP4PLvOlG11OxAHzjcSR3wpL6Dy/0RwJrCdpAVJfjhXizb7/1qrwqZlnEXPcQYrn"
    "Y8tjD+f44fcZWp9us9A2vDYL98uV9oe0T1sWsJxQ3OXASTCVN2w3LNOjhrkGLDYsJa1qtbU3rPs+OZSknJVSEbyRh+rXMBP/DAb/"
    "ITb/Ncy7IniqQbF/nvgHQjr/ISBoWA4eCOmci7khqK+KLGHovKuqRLvNhKuXNxkYVNVCgysRq502o4USlzFsd9tubqDRjdntpiNB"
    "MngRKUZEFIUutTEd11MWGdcOZvM8Jl+kMbeIic4QSCBOM7i5Fa6//hRBcZyoOMLIvhorszdoCqhni0zfcz+tjXU2lxbY98ADToF9"
    "8fIs3d0tB9QLVWBIRN0o4IukTDsErHJqcZQXtt/B3XeeZfLMNbZbLcq7MDxiifv64cYmVz45y4lnGpxYGeb9x6u8d7PD/TOG/3Sx"
    "y3OzgobE2Ng6udpiIcTmWxTGSowsLrE2OsXTz5cZL6UYJaUiG/UWpYLQrTHdrhZuSCWK3GBJ1G0xUK5Qsk3WF+fZO1BxGnE35q8z"
    "VioyUTYcHAl4+4NlRvrXMAN1gnd+F4m4L7/4W5jLIfaaxW6n6DupX5ojgaNo7D6RULCGAZXV84Z8PwzU0hmVvOvraIQ6JvjAIHxg"
    "l26xQu6u+9j43Ru89E/P82QbXmwZljtJCqTtGf6RLap/4Ju8ek+f337LoRWj+qqbEMoGptV+byaG75+2/HCly+V/B4NVw4n5jOtJ"
    "+8tIQLOVcDnrLOs99jpUHu7GyLbPbFrnofNtNc80rAHxpEIg6M5ZClOa/JFLL8ClT2HkGYZ/EZt7GvPYDjzTJldpYn99gu4vLjKQ"
    "JBybMeTnECOPY2hIBHIvw72TAa9cj7l6XVz4UCvn6a9WWG02uXO4ypnVFv35iMTIwNv05fuIbYHtRgPCLgUbu6RZkIN2oGF7yeu0"
    "MjpF8X3mibup5IRcpdttG6u0d1aZXWwR1PZQHBqnf/owpb5+Hnjf23jj5dcJKwMEpkx+Vfyb2gF2CUo1ku2lrDqUBqG2vkXf4CRD"
    "UxXWZ3dZWg/40PuOMHxAneo68YUL7J791yyfHeXl+givdopsXtjk779znD2PdJlolJ3avTBbalYubISsBjn2L65xbfsGtTvv5Ikn"
    "Sk4Saqi/QrPdYrfRoRyFjqZdzSXtgjL+wWKeakGcRjF7atolYgphh76S4fyFc0zmLXvzhnuODnHHoYjawCb07xJ8x/dgO2fgKx9L"
    "Pb/AkI5iRaooYKbAjBjiZxOCUsCg2JpD7YA25QcQNEeYoL4YMxli3nsUjgkPMUW4O8bS3znN859c5HljONmCtY5lO0OR+zkWX9zx"
    "3V8H+87inm/ZAXwY5P/A/T9D0X1oDH5xzDD7vGUtb1xGvtSE/YV0jFHt/Z2iRrFNqk6SlUxHByy1Q7BwFU7saqLMUDWKN6HbEmYs"
    "IDpiWP7TLgOdhMKWwbQ6sBZh1j4Fx2PMyC+lWIyHGyQnW5jGItEvl7Af23UqgXfWEnJvwCUHysOxKYt15NGjRa7PtbnS6NBtpOrv"
    "w31lVjc3eNvoCOeWNxkJ8w7eoaR0oK/M0cNHeP71E1QKVfJhyE6n5erieYVJrlwqr67mlVTq1NHNlCN1O4X1kW6AuqztJUfzInDO"
    "4pUOF7/538j1TxI3lHyuUhgYdJUiYxOqw9Ns1Tex7a10WF4TDqbtcqm5uZiZ3RYL13dp7hYIZ+6i/fITLH5jkyvNGZ5ZDrmwFbNw"
    "bZFuOc/vfX2dgY0D/P4Xt6mEXfqjEn1hyHanxXpHBMfDbJsBnvmvEQtL24yUDXFr1+UAtXzKpDZaDFDxWBNXChTvv20Eu9um2W4T"
    "t7bYu3+KnXaX+QunOFIMmS4HHDpS5fbbQ4qVXZIRS/Ce78W2XsM8+TFX7UmEyW+lumZC8ZkDluAoJCfidNb3gIcnpwRfsdQmK10C"
    "ScHdNYZ54DZNwTh+2e4X5ln4P77O65diXggDNxex2BWA8BbrW6/8VYrDfTP9z80qkA4f97tM3CMCM/UQjTq+s2b4W2Mwf8XyQstw"
    "JGfZFQm0StqiaJS1n4K9MwEHn01Y1wCF5mSFF9JqfjjHxVc7jsxJH6ZOu6a4pO49d8EyoYaLlDuWIH9S9D0CHoG9rnb9ZzF3NGH6"
    "n8BIGXs/4CpGXcyP5Ii/3KbywYi7/3NM+axltm24rn7Repdc23DPwTzVuQ6Xt2K2tnax7Zi7D+3h6rVtxqKYwT7Vtatsqo5sE/aU"
    "LMU7DnPuyjLlco2tVpvr9XUqUnEhcrmCKkgp+1wGvk/3y7Sq4xQiA5L2No3GCs1G3dXNbWOZdn2FsDpBdWiIob5+mvkNdjaWaa/P"
    "klfcHxo6u4uOLiXZXmTlVMzXvtrHu6ITtMMcTz95iiicZWV5my+8UuDMUoOzOyF9keVH3zbMjN3lnz47wuyLDQraxYQkVS/aqqya"
    "c171qRcCQqu5iDq5yDIoTqIwrferq3q0VqCSl3aZod6OGRoqMUqTjZ1N9h0YpzBco962LLxygQMFw5EqHLlniL1jogdZIdnbT/j4"
    "XyVeexKe/B3M1QCuq86f4sHEx2nuzRE8OoxdzWPGReGy60Y6pWEgxKUGdoKhLhwpwx0PwJ7bHKExc5t0/s1XWfjjS7yyC6elCbmT"
    "jkQ2M3Bmr/6DL+j08l75n33bHMAtACfzk+KAtI2IXffvj8KZi3ClCxe7lsdLDjEgdXs3ZleqGnZOWfb+1YQrA4bclpEKkDt2tiH3"
    "WpeD44bD23C5raGNdMBGecXZpiV3wXBsyjgUn5qjwemMl0PCVGILPv9FsJsw/asppPqeEHvpGemJwpQSWUv4bjiwZqjuWobqsNQf"
    "MLfWYelizNEjOcbXEt64EbMcN2jfuMaHjo5ybTvPjY0OA8OWl+Y2ODY4yLvetoehfdP8yq9/jleur1Ib0k7Qz+zmOvlc1xmGwkHd"
    "I+l3pagZd8ccfaGw/5pV84lUFEj7S8tGlCaaOtuC0l0MD5do7GyTl4De+dcJiwOUSmUG+qdoNFrUmwnV4ha//SeG6NHbGYlO0AzK"
    "zD19g+uNAqfn2lRHBnlHv2F1aYMfeHuZUn6Q/+vrNxgsCidTpWQCQtMliWPX1c8RUCnpvDuOW7Rf/KgCkpG4pT1YyTNSSljZ3ubg"
    "RMl11PsGcjR3tnjwu4/SjYqceuoMa0ub3FONmCoFzLx9kLEphbMbmLunCB/6Huz8nxA8+XHsrMGKgkGNnokK5tBeuH+aYELkaUtw"
    "7Rpc3011CtQcrHaxw13MQQP3fAcc+E4cs1Z8hu6TTxH8/jNsPm052zVc6Vo2pCAkU8nY3lLE5y0pFA9/8EhQj3DyC+JNIZAPf2T0"
    "qvg4lKiBX+iXDp7lYtdwLTaM5FL+SE0YSptLGbXEEBaXLPtnEw5/IGTkU5Z2v0UYM4GZ1k5IcdGyPxR7hHHZuCC9glVfSwxba5aJ"
    "KTj4mGHtyYRi3ZDXMITGBB+M4eEIEz+H6fwIZt/HsLW/DnfmYPVVTPE8fKWLfSAkLIRMfarDYL9ln2CyNmRuO2HujQ6TeyMOly2m"
    "nrC+tsHZU3U++OG7HcX5zJ1j3HG2wu5VqcNvsHfPHn78fQd55Q+eYHWtwUipj4n+kJYbH1RfOZXAdmxsGShQE2hKogUvTkWY5Eki"
    "OrurDt58U0VCw9xrp3jlG5Js2nWkV7nSOGEY09xeJqqNUi6XKeVCJgZGWV9Z49XFcT75S+9yi7/5zVc58/k1Ou1NPnjsEK2LFzgT"
    "1vnEx+d4uj7EtbphomCoBKGLNhTL62GWAxgvir26y1JHMHLDRFF19g7DOdGYx+TjHXJ1w939hqFuTP9YGVtsMvnoUdYaCbMvn6Kv"
    "vcNUucOh8YjRt01SqInWvE54/C64/T3E839McOnzMCyBiw5hX4KdqEC1H6vRzysnsV+8jgaSpZ+i2Wmn0D0cY8QUKDXIme+B3Psl"
    "U0hw+tNw4k8JX6wTbAn0aFhtJK6qWFczMevnCyIhi3f6Zz1ohl7JaBf/984E+wzY10R9OCTDFwPD3+83FBuW323iMNhaaWNFhXCW"
    "YtFQG9QCMAQ5S12Yi9Mw/VHD2AfhxgvWEeqqASa5GtFXnG4kdINUR10lVpc3usVv2Vg0LF5IB56F5hsoGYalY/W0yqwWezSHWboE"
    "3R/DHPhVbOGHsBOHMJXT0P0knEww78kRm8C9Jr+ZcEcCtY5xc8rbC10O7Amo1i1zKwFJN+abXzrJeljg3ZurPP6Oo9iHbqfTEuvw"
    "6xyttfnBI0N84sIGpaBLPemyG3ddQum6pMo1YiERw3Q+2e2YXVdKFUbFLYYsqHTNJZP2GKQbrN5DrljDJiXXnOo2rjpwuTz1xlID"
    "m3TIR5ZcZ9MhK596foM//INFDjYWeOL1hNPbCWN9RRqXX+Q73znI1ldq/MaZcTY3246FQ5+829omyYdoGG5vIc+eYkLdNtiMuwxH"
    "llqYMBrFlGzHoSr7hiyF7Zg9e0KG+gyV/f102hH19Qatawuc/+YVhvtKTFS7DA/lqNw7StjXIhmyBI88jtl/H3brE4TBq9iJMWxz"
    "AxO2sK3EzW8mwiOrqiOjlcjLsMFIbS8Sx9AwjNwNExIReRSSTXj6Nwk/8Xnil3bQpOluENKIE8mgOfnaSLD8ONVASFuK6Vi1zEew"
    "Zz/ieQvWc2vu2e8MNxdA71SYPL9QC0cDeJ+1/OquK/OnPJIy3JJxTaRheY8hGGxJ9DCVwBQvTuVEl+g7cgyJ0+fFhEItxW/Md6yD"
    "MYzl02l+JdHCcmuQXv9+bssy/LwlzolWBa63LNNtw2gbimcsZQ1KiE5QcNLOT2AO/TLk/woMvBOOi+fnv2DPNzHvK2C1lT5h3Wcf"
    "GIKhJcPsuryd5ej9GiGMaK0mrDciqiNt1i7MciOoM35sH7m1Bhfmdvm3z29x7MAkB3JtJ11U6AoTk0JB5NAFDts33s9uK2BpSwMX"
    "UrRUs03M2oIRRMRZWTPFFKYyr4XQcmDEcH6lRcuNSQr/06G9U0870XonJdoqlW9dhlY/tfIgfYPTJGsXGaiU+OjhAQobSwzumeHf"
    "Xu7j/372KmGyQSUK3SxsWyU3DSdGBfqTkGHlAyrnxjGlXEIptIznuowVE8bLCVN7Q4J6GzsUMPr2HLmc1Otjwstr5A+Pc/mb80w3"
    "tpg6kGdkukxQy2NrDexd0wTHPwTRBvbCz8HiLFZsjKoNyGDUoewYzGgRM1zA9EmseD9WVNFujrmKie6C8F4ME1ixcj/xh/BfP4l9"
    "rs7qMlzrRNzoxjS6CdfE7xPBRmx4tZNCpNWsdV9ZGKRQTyHPhHpPkkLSENHNDO3Nh5ulFhzdj8L54RitqO8rwZ824JRjgkhZuMQ9"
    "pgJHp56KNQQVHKRBddXaEA4eoSFm+2qXyt+ICPMB5mKXaAwOiBlixzpJ1hGBm6zlooxJwmrWcKNlGQiNI0YoKyyKLdvK7tswtmmZ"
    "2jH0b0s6M49Wje38Mua2U1D4h9jqX5dMCqb6ZezsOua7i5i+BvE3tO8bBiUyXlNvwNKdhYkP52lf6rLnroRwaAS7d4r4UoPmi+f5"
    "2rMtpqb7STpNvnziCoUoTzcJGBMHkppso4ZmHDp4QLQtjL/kpYLM82tGInZwAC36QMlsmMK4pcXjkLRSL+zkKNg67U7bzVULHCgm"
    "Cy0ERy+QtN2IpBjY2nHsmjhXLre5vDvIE8sF2CzTaARce0XatzeIgogwkCp9OsUleEktF9Df6br3auUCIpOwv2wJki61vGWqmjCc"
    "TxjqjxkodjD5mOCBAsG4Ian1ERVCor4Ka19eYIo2/Y/0kz86SFyNSIYtwf0PEcw8il35HJz7Xaw0mlYiJ5YuWLNUdI3sfDrEDhcx"
    "1SJWFPiFjxLwiCMnS7Xqm9itz5A8809I/vwL8EyL7hIsNCMHqVmJY0T4KDyZaDjFfC3CYYGKU1bUWwRfWvaOJVtkzo5MWnthOuHo"
    "KCB7el3ySRKCuWn8vkmgmP720Ek88R9FKJQJLGhVaVtxvDx5SYhqARjyosrbgPHjsP2q5lBSQ7enuhT/dp7OVwNYbLHvdpj6WsAr"
    "q5ZVdVoTiXRLsECTSXpv/cy6kdAww3prDl7I4aGyoRUb4lXIXRJRVIBt5GDrv8Bdp2DwH0HxZ0lu24MpfQK3739vP8H0IubVnKso"
    "FZZiB87rbgQk8w3izQSzYQhGG7CwQjBQpzC4w8xYQnNnl//lQ2X+46c23PxpnwmdF2nnApY2ukTZwH27lbhyoehiqqWSa8CtN2OK"
    "6i5bNZdEjyKaQxmmmCHyVCox62urlDXy7vIGBUtidAicsQu2nTYiUzy+wq2tnRX+8Z8rtZaKm2beNp0oRJ9pMlyM2GnHLsFVnC8P"
    "WAkDJgoKfzpEoUSztSgThqOYY6NdCrGllIsp17rkqzHhVIB9MA/DVZJp6XIl2K9cJ3lpk0HpvR0RMW+ZZL/B7K0RHH4vVA6QnPnn"
    "BGefwV4PMOsGK/kq3ahqOiDl3G+fYN+at3g7JveTYN+dqdPJGv8QLv4r7OdfwnwTgllobeeYrcdcbujOpdgkkaKt6d76cCfr/qvT"
    "62ENsk0d+pnGd7VA5Mh7S6D6SC0EHeq561QdG7ZWg4a65LX0okcKhq8306l7NXl1OGo5DEsdS60Ka/MpaVlwwNB91pLbTRh8myG5"
    "lE367eK4JKMfK5BcnyRX7JLfXGbvN3CjbPJwfUHapFFS3HDUi+n4pagWNYG0J1P8XNBVqdwqHvoVQ1BIHAmy3Y1g7STm7r8Be34J"
    "8j8J+4/A9qeRIkPwnpMw+SK8HpIsiT/WEG4aR0CVHwkIxkpOp6D70lXMYEQwFrF/j+X5L9XZ6u/yvR8OeOKJBjcaAZXhHJdbIcvb"
    "qujJMEMq+YIz9GIc0mrXXdl3RFh79Y5Dqdo3qRVCqkRORGS6lqMTNVlpN4njnPPwicsNjAtPlFjnHCeEv+dqIOrdUq4fB0h3M9uG"
    "KEgYyOdodFrkhbYNBWDUIKcG7zQk32UojF28HyUJNY2uJl0kzz253xKIVDOQhGIH3j4BHzicyiXOLWFfuY69vEW4rwz7x7F7Z5A3"
    "MmOHMAe/G7t9EvvcT2Bm12Az5+AhDimp5o62K733qB7gCGb6A1D5CBaFORVs8nWIvyl+Qbj4cXgSzBuhEzjX1H9dJGAdqCfWiXys"
    "2sShpMVVKsS0WCDkFMRoIZvxBL/ljLpHNuSnFj0M2i+CLMd1sm6yfTV4zxp4yC8A3egJieQllq85PsU0nlVjLB2ZtLxRN5oZobxr"
    "qN+Ayh0QHga7ZAjvCQhmEuzpbOnpk1faBPt24Mj7SRrPM72zxOGvdOjKh+WNw+Vs2xSHk42FOMoVBc7zCvsjKLSsKEYdD2wxJ2+m"
    "ZluW9sc5TKONbf0SHD6Lyf/v2Oo90P4UtvhXMbeVsdGLmLN1zBUhPa3rQAZ7xFMkctmYpM/QOtMlvxzTN2p45wcNs681iAj53h8q"
    "c20RzrzaYW05ZlwcQir/q5MtktgoYkU0jUHk2KwHK1oGIauNplMqlD7GjU6HQpQjam7T6DQJQ7HS7VALck6XyzlDJdIixpX3dd5f"
    "eUA6EO9YJJzhB1SCKGXjzqeqPGESUwpT769y5oh0N8QDKiGTvGUoTNhblZ5Dh6GiRiFjwjFJWakkF2APDGAe3it8OCyehKV6ytP7"
    "tiHMvhFspUxQzGEnvhPKh7Fzv4M9+xkHX7abeaymVNQlFt1Kpevurb1tDKbeK40kEoU5q29gr/zPcOObGAQjSXcJeynEvAb2WkIg"
    "HYw6rLXhnHRW4jSGV3wtChTliYrz5aBl5HVffcsiE31XF9gnxD7cedMgTCqQ4Wo+sn2dRtfHRzpUwZ42Yh2TbpQwGKkvkmFqG1c4"
    "tLgDm32Gw2OwvZJQ2DZEB6T9FDjlDt4JRjR/V7KGgspcjR3YeA4Otoj+Xj/33l4n/586nF6MXWNpNIBdR7CaLjaV7sQyXMyS5J0k"
    "VSCc25XR4aCwubxxiZZRyu90b6Uu+J+xI69g+n4BCj+JjVfTuPP+P4Kp5+HyeYzOUXR75Q5mNaZ1NRXd011dPWExAwmFIcPoPRH5"
    "cVg/3WRnJeTI0YCpqYQnT8fcaFvqSUwniYk73bQULCVD1bJbHWpByLDIgYsBD+zpMDg5yOdf3eH1zQ7lICCwIbthh1a7zVCYd2Fl"
    "K05cP8ONprseifobxt0P4eL1/3IYcbgvz3YnZqWxm3IEBWLjiB1bwoAaWyZxpFq1wDIcJoxHCbePGab2BIRbdaJqByPajnsGsVPD"
    "OCo1sVTrKrTIDtyGPSAVT5nSIKb2Tuh/F6bxMpz/Mcz8MlY6XY6dVjioxD1vV+M+dDt27GFs/DBWgs8vfgpOPAXX17CCPohFoS9y"
    "OmFGJelcgmQbxR7TasL8Jrwmstu2qjuK8y312LomVwpisw4y5heCj0y0IDQn4D19LwNE5vVTB55trY7+H7raAV6QmEZGreJ+oeRd"
    "dHM3mwfZi1x65jBB8Np1uHPScm3eUD1jCb8vINm0jr3LyPt/l4F9BuZN2t0bsJidLezpDt1nWhQO5rn/F3PsP2E59ZTl6gXLPNZ1"
    "LR1sVc7J4b/T+6wy5rTa9AqDmpYx0e84oYYQu5Vgz0gO0WLHLWb6JPbIT8Kej2Ly/xPYhzVWAZNfgIGnMfu/4QrIdjfA7Iso/tma"
    "m09QPVqjmxtzsHEycWCsyn7D2YWEnUaX/mVD1BcwoAFtNZGE8pTckRQXBfhri7wpoB3AditwsIuyhk3ahqlRy3i8y3o5RyEX0mhF"
    "LKuhVkiI447rLYjPR4YeqncQC7wVEwUBBZujL5ejKFrHUOXNOtuNDrVshkBOqRZadz5DucSFOaNhwr6qZahkmZkwTEx3CYIuwSNF"
    "uHcQWxQGpQHLC5hSDbvnIdi5gJk5js11sDvXMcExGPjB1C1u/Br22p9hVrIHUmxjB8GouTVxCPpvxzan4I02/PsL8PVfhvPLbvxV"
    "jjNWdSonVo4EJz8qfLLUXQ6DORzS+XTM5TU43xLjeCr4LQIG2aEknHpr++mc8C1tO4/slKd/K/WJ7wp7dEPWnvTUaC+oWHEmWyFZ"
    "JfTWKvINA4+p0HfPrPXSBcv33w+5fsOlS4Y7r1qMNKCet6n29GyIeTxJg/j5xIknWMl+TPaRXO5gzrSxZRiaMjz+o3nuWzNceqPL"
    "/JmEzUVYbaTbmZJDlb0KeUEM0jBhsCQkp8XOWYbXu+THDInQB5oo0nDFZuh0pMzGf4KZZ2HwpzHBj2HtT0PpGBYNdHwGE+zCZL8T"
    "c44+v4pZCyiuGiey1l63ogti50LCRGjcULUauOsbMUcnQo6aiOWNhNW2JKE6VKvi9+xSJ3CNqA3h+sOI8ZzlwrU2z358g7Fa2TEV"
    "KxxSkKRQU1Xdra52ELEpq1ITUI06jn+pkzM0kg57oog7+kOGBgO+sVBnvdVyMxl9whBFhmY7cblUX6BztRwaiN3u3F+IqQ4HFAWs"
    "F1vaZIAdkuJjPRUsLFcwM0dh9IPKxqAmec+Co3Uxgz+CCfZB84+wm/8SNlqOxIKhPHb/KKa6D+K92OtV7Bc2MN88h335c3QubUvg"
    "hq5K4kZwCm0qah4mVCWaWcKR5Yr5rTqsmSGDeVeBjU7d9Ym2RdhrhZxIOajUyNMGr6xIU30yfhmz0g29jWzyrYpGPn/yI7290B6f"
    "/GavOaM46KEQvqlzk5KufrDfwgEDX8kE87x2gLJs7WDClx9N4F98IHDh0ue/Ag/PWKZ/NiApGezp1FjN28E+FmE2c9iVBjbSBFOR"
    "5AuG7u83yM3IDCztVevi/PyIITeoOeKAxbplbcGwNZewtmJpN1KiJi3KmnIUDUFXDCMSeRmEXBlCDcGouSKN0H0ij1HDJZdWNaJj"
    "BNEPA2/DGtEVfwlT/xx26xSmGGLXQ8zpOYdHkQKhMi57HjifVp4UJy7tWhab0j4LKNdC8uN5cnFMezdhba5LUoRdyXCakKEBCdfl"
    "WNqSyj1cEQG14y4N2FTuGRiGCxH7qjn3mqWOGN5yHBwss7LdIo4DxsdKVIohi5tdVrY11t91GByFR9JoU/yqmL8QxwwZ1fkTZvrh"
    "3jsLTrt499qmI5kaKcdUp1TW66Qd13f0E95zG3bsAYjuBPsOUrYdBRJprc8mz0D8e9B9DRNPYpP90K5iVyWV1Ma+vkry/FXM6WtY"
    "aX3spGj23Sh0eCY1rNQvcSyBUocVwlNzBSpj2hQoOVGCSsEwNm5ZrRuenLNuRFzVnlXlWCp1qvojis1M0EMLQIUZHTpbr2+go7fD"
    "6+P+Xo4r3xHWmlQdMVHkozkBaWFHsE8OVpUg3Yr7DDydGZyL/7MqkG66Ws4jwHuLhn/0gwFf/dNEGCXee8yw/1fKdC83CBQGaaby"
    "eBfeU3WdPnttm+TGGkE+R/yrxqEA84dg/aLl+lXr6ModBWMBBicMNcGchy0dKanGhp26dShPhavhLuRFlpRAVbKxfRDtsQQzOrkk"
    "XQAzjskpHUweVHxwCHLydh/FcfxxFtv5NOyexJQ0UHAB++I5uFzHrguJmoDyGNG4aLRz2dBpWtZ3LRsN6wSZxbo8ekdIe8By/Q3L"
    "+opBaIOtbU01Ba4WvST1IgKkBSgQRSEfUu8GtJNUbko062PFkFIpYrUeM1wtUMjlme7LUTaJox+8utPl+qZmGQxbbs5UO2pGe267"
    "zFQNY/24hRe3Yky9yWDJ0p/vUhhPCCYhON4Pjx7BHh7GFO/CmO8Ce4zEDroJCBWOLJex5nNq5GAbkrqKSa6twKVr2MtzmIvLqQqo"
    "FNq3NPEZ0GgFjmZdwz9CkuqalEuuZaVLDaYoCnZEtDJU52mhZOGOMoyLFK4uTBicaqW0oCJddjyvmQ0q5BGwTyVzwenl5XvLm1q2"
    "XuzdJ7+qaOrfbv47+1LhMC0zOIm7u10dJYD/moPv19+4AgKpgKMaX+oAe8IsLykjnYAxNfSs4acOw/vuDfj0n8lDW/67D+QY/t8r"
    "xGc2MWeMW032oCb9y5jJCexOGdYvESzu0v2nIbF060cMsycSlsX2K71bV5ixLheR/pZY0AZrMDAIxSHtEuo/WEw5EhUdVljxQZHB"
    "ByQqfUjeppKDYh6jklw5VWl0Xi43kvJ3RjUo3YYpf2eqx9V9CcMJbLKIuXIa+9rrzvDNbh67bkl2YoLz4iMNiTcSYhl4PW3KiPi3"
    "fwYG7igSHhyge3WHnbkmO01obkt1xVBX5zsRXFfzEYZqVXpoASt1SxQnjvezngvZikK2dy3jlZC8UV4Cs5sB662Oo3YRfENx/WQ5"
    "dGOCbtJrMkd/PkGcvrbeZed6ncH+hNq+gOC+PuydZRitwZEZjPA4wSBE78aY96lom4UMO7hyTPdPSVZew87OYTbmMfPr2LMpMsFI"
    "jUcCh2uhS2hFcBe3LVHeOqORGksr040TnOVCR8pG1ikIidtHqu3ypC6iUKMwsXx4wjhBvUX1EwM4L8Y/dW+zPFS7vqp9MmAlwGot"
    "ZHo5WWQiyElKeeKHtzwu1+8OvUA4tZXkh2L4hIUf8Avg53PwL7WopFmoBaAYa79xQi7uQ33zwCfJ2iWkt3QosfzcIyH3jBr+7ImY"
    "Vsvy3d9ToPZrfSSvbcEpzUFGmJGE5M4AM30bpvheuPEE9uw54l9vEyyI0jrgjZcTtwBE9jrbVc03vTgR7oZJyog8nkbw1PJQrEE0"
    "AIn2U51wJnMfDgauQRcXBUyT9GpaWQmqMcGY9Dwdi6reDKZGMcPfC5UPY6NJ0jLWK7D5KsydgsvXFMximyU428LsaFbPYNQ9Eapy"
    "JZGCKp1VTXEFLoQzVaEajWNIVKnUNBM6zcAN/9Sbhljjn5F1Y3/1jcQVyBabAdfaQbpNK0eMQvYMRGhjCmJLITKOFtwORgzmE9qL"
    "bQrGMjJVxkQxrXaHpJ1QqFhqkwHhoMFOpsNFjoLy8GAqKK2RzsGfB/MuXJfHLGCsJtH+A7T+EK4vOIOX57OqsJ0PYU4i6ZbkfIJZ"
    "Ni5WlmKPgzJ0LSvbloUN4zr2SljlXmXkldD1P13BTcaopNbRK8qTp36PI3k403a32O0SqgLKJ6rtozq/M3pfvBH5csZXpfp/oK66"
    "Y31Oo343AJNyBN8Mj7QwfAifAeG6QkYk8Hcs/LpfALfl4HWhebQ7udoooC624n51uLPCjHsTR/Amz2xcl5s7u5YfeCzgeB989uuW"
    "UtPy7u/P0/cvbifRhPPpNYzqyDOq0ogb9BFMeRi7fgLTjEl+axvzcp3mrGHjmoQcElfVPL2hEUxpPKXqJsXI6Tw64Y2BvrSiELlp"
    "53TEJ46M80DqFyhUiTqC/0Je1aMKTpJV8ZsdSuVZnW7uRAsjnIc0iUceh8GPQPG4uwvWnsFufh27/gZh45rTqbUrdUdKatUI2JQQ"
    "h0krX+K02tQgmxgO4pTTvmEJC4ZAnmQwpKvEupWwuxSycqFLWDbOsDfrOJxSS6XejKowMAFxR2qZloliyPhExMBEifJYQEM4o748"
    "1ZEyRqOFLsaWQmSHoN7EFi1mPIedLBLs7YND+zD9d2Cj+yG/B+IFsE9g7UW0lTk+z+YVmH8dLmpAI6UDsRI6f8ZiKtahNuOT6cYp"
    "FpftK5brO4Y1nftu2qSSsWnsUInsdmKYKaUcsbNb1vkmVXcEBVHFdED9nIzqUJUezYmsZRSMAmGqBO8zkls8npnSo0uGBeFOvX6q"
    "UXMrB3BYym9TEcoWgGsiWziWpD0wdz2aUX8uBw+q56IwSCtVHyDHqthQcG2/xSgUUulNu8AQRoqVTHUtP/Sw4c6RgKefExdswsMf"
    "KjPwzx8gqVyFU1dx9cE9suYujN0BGyuwsYEpVbAvdzBPtuBrXeJdS1Q0dCvQmLVoQrGRS7WDW910ux0sBeRLscNarW/DalPMyenY"
    "pTytVrJAe4WcOPQN1ZylVNFCEPLQYsS2JBekWE6VkQGBfGInxMDIPhh6N7b2bsiJdK8JracwO0/B7hXs8jXs6q7ATO7uG5Wr5ObW"
    "5I0il6VLJ1lwDDf8rdh6PaX+6NYTGtvyXqlT0VBQU8IPsfoKavqEtIMcbROwayP6hwTWy9N/dx+VAzWXsEfjFcxCg/aLi9jFJt1d"
    "zVDE5GYKREdVi68QCHe//z6o3qHuAFITTHa/CVtfwtbfSGfvHeW3rl/dugjzyqbr3dglCPYFWFn15RQIlrycuk3lYCpZz67AZiKS"
    "5BTIKJyivLb+LyClaPMj0ZmokpPAZC79u+tty3hgHLZMBGsnYusMXxUdJbdycNottCi84csWtViytqezvzvLhrGy4Qsrids9fHXS"
    "4/1TWZK0aigmwSwviCUymlheTOCRtNWa2orO86ci+G09tmKWB+hFii5cs8W1ntOVpR1CXzqpPhGUYtkXwodCw923GW7fa7l4XuLZ"
    "CUfuixj9Z28neUCzfS9gF3ehL8D092Gm7iI5fxbOrmJECFspkLyRwNMduBATKJzot7TmDSs3LI31NHVXf6AiRGACL9XTWrHqSW4M"
    "M0w5iMQVqty3IDVJzS2I8TBLDZQw5/UENJmknWDMYodwwm9mzGDHO5gJ7QrqZD0A+XuhcB/pgHID2uexrYvQWMAqTl6XoIPimDoa"
    "RbN6okJDHggx+2uONsQU2phGDrsuoFs/waoYbjsuhg62LEE5DxLGayiwjuiqQxsW6dQlrFGkqJJJt0OQD4gpEmibK6uMoikv7WZF"
    "zMFpmDyCKUxiRbzV3oDtl2HzaQcXkWHLuozE6zQxroqQEjp1W7WVnyWt4Gm3PAbJEzFmKnSIXnPNsnrDcHpWXD2WJDSumrUuPq9M"
    "fXFLfQ3H2pYG+Wn5MmUQd7UILZA4NdYHo9Sgv+hq/ukCcLpvPQACvY3gH5MlmN9NR47cjq7ItWgo5A0vbqUiLD4v6C3d+2S457uL"
    "/4GfTuB3Mqb5dBWosijl0yCl9ndYJl2MjFxfLqbLEmJfhnJlOC0AzZAaeFfFUEsME4OWj9wXUJekz0XLyGhC/08dhx9+CIrn4Nrz"
    "UG85FUQzcxiuz2Nfvp7ehSHx0miEDuzrEF8W7XdCsAXtNcPiIlxUOVI5QS7tHHtgh4NVZ2ohjj9GYboxrsyleHQoZxnvD6gVcTDp"
    "QImzLk4teeeSLBzWopMoW0CSk/pEkhqEQq3yDBTvheL92PAQRurtri5xHRLBgC9j1hdgcwmjjP5yg6TexoxVHCu2gwv0D6d3vNVK"
    "Ra21IQvUV++D1cgtkHili91UH6KFNQWnvBMVVeHqIzw6RLBvGPZMwsgIrpgeimtUgW/bNbBYfRmz8hyszzrBcu1QdifAah5X0ApV"
    "sERKttdi9qrjm94Ho/nUU104XsQF9ArGJVH0fMzqHMzfMM7419vGjSBuSFPVqn7kyN2ccSuO19oSgsAtAM1OZOqZutUC6qmM/c4S"
    "fEalbn0Ehq1MxsRXbTxoTaqVgwXDgsrP2QLorfjI+3seW98P8LtA7wLwjV61SzVhnKRkjGmvIFM40i7wqxH8guy9lKKe3coSDaH+"
    "rQWh736b8vqyfdol1T+Qxptioy4cq8B3PWjcYMXqWaXdMZV3VAn+1vdiHhmC3S/BkqDMgzC2L+X8fukyzIokJtua5eY74pCx2Nc6"
    "xOJauaHt1nC5ZVmxhrriQSNvr4GUxFWQdENcBcCmFVDNIChh1N8ol9BzHsqn/QPtBOYOgxu9VGaW7pvpopDR62lV1bYXPDX1Ag7m"
    "MdaHHTiM4UGIBelVV0dvJnELubpl6O6mYd7yOmZX6D9VpvpgZi/0V5yellHLV0LCnRz2uoboO9itFqYTEkjtQZP9xTzJQAXVOd28"
    "cansdIPM1gJ2fR577TXsjXOYzavYeoz6e0bIht0AW9f+ngpepBlhSkeijnkwgoMkBPdZ7OEc8mKCaNiq6NkW1H7HfiZm5wRIEerG"
    "lkrShuWWcdys692EljWMBalCkCjMDx80PH0hDXccEjPT5dUheIsM7n41/7A8q5qkdoyemN3H8ll10p2yjzq8kF+a1GrhCUmc7hy9"
    "Rt/77x70g16mSuyvAX9PLO/KBfwCcGq0AdwewGvKqfQJetbatmRMqvvrZJXlK1TVqs9oZd13/f94mOJSJKOqcOSuHLz/WMChaWgt"
    "icGrS3EEch8+Aj/0QcyMAEBfwTbmsNW9mHAczp9NvWgTrDQEGlJ2DAhK1pXelL9xXp2lmOY1y9ZG2jVey5Ck7kbLBjUFKOemi7EG"
    "OXPtBH0FQ7FoKY1Dcca4YX4hMt2+rGFsLWBtdSopamXr4pTsjEvQo4ydzLt4SkPktrkD9Xp6g7Rt5ktQHofSHsjtx4QzEI1jhakw"
    "km/TG/VlciJyKxL00Q1dw9Y3lLm7gRCn6B23MdIYa9WxO5sEm4vY5VmS1RuEK/Mkazdgc9cB7bRoXZe2ZejuhCQ7IrVNNQeMOIb0"
    "MLOOkPIoaYRrvWrc1H3dHcMHS9i934Oxj0tXHbP2Mewnl0i+HmCvW7akcRwHrEqLWO2RDcu1FiyrqZdFUYu6xwVYUNMy41jyJUqF"
    "0cLa6Tbp45XgLmcAN52fN2J/9HZ3laY4OPnN36Yz2IKLyya1CL6d10/rVCnhZObW1II4HuPEZVS3SEsOmUhaKFUjA78RwN/OGm+h"
    "Hpm+FMvpxIVV8atUF6PdQOGGFsAexWtu0CWdJe4L067yu2YM03us46MMmoETTAj3QfB9byd4/6MwIdnGZyHehOJE+jCbZ7HLS5qg"
    "l0SIowQX1aFUBJNyiAkTQrWPNwO4kdBdSGgtxsTC929Jn866GrqcrrL6qGycgw4V95cT5/lcgrQtFUlDoOTXSa9otUuqVB0qNTwK"
    "mOmio+PQQrGbDYwIKxWTuiejHkOIKeo9u2l3RwtIC0veIypj4hps17DXBcmOMRstlXycDoCbGdVcRdcQN2JMowNbTYyGqTd20pBI"
    "MWc2+eH09zq4hxUUA4IoRMwr9S3r5GBdVKL16IT4ZPipbGytYMlXIFIPZY8lUSlYOdb+APOQwSp/qP4yhh8nMZ/A3Pgf4BvbJN9I"
    "aF00biOb24arEq5oGVaalrm2RBG9tEca/ohGXcarzxaQUfai6ExAPaE39WjVC1F7RmTF29lcta/Ve4/tiQZSXOwt1hI/uaif+QVx"
    "S7AlPVILTU0/g0W4+o2Bf23g51L8byoX5uN/GbNnt5EpXFTeqJ8pfJPhq2Su/cOxaaWVNxcx+EPPut8Yl0iMu6GMVFChT7CJAtzt"
    "RsmgOhIwMGgoxAk2l2APAA++HfPwY6AubnglbVTZArQkm3QdbiynENRl0WerERO4koOUZhSru2RWX66FJ8vQGJ4rPGPbiaMUd5lz"
    "2zjAnjqctpluxxnZJEYq3xUNb2iCKYc9qKRSQxwx6nTZLQHURQGj16WplNHu4CoBSjLyWIGW9AMxW8zHJJdDzCWDmW0TqGqkeVGd"
    "nkprel3Giq6GknP222kzSRy9Hak+djV7HdBVh0jKmC6nsY6hrVRKaNZx1DRqDKuu52veetKqfBXyUChAsaqeiXFNQqnG27w0f9Pb"
    "rIzPfFeMfeQwFP5XjJ3BBr8Ppz8Bf9ym/RzMLljObBquCvIh+pHEOL3mFfHwuFp9anY3xZ5savg+vBCe53DZMDRg+ey11H5E0yKi"
    "W5Uwe0MYX+nxUIYeE+v16De5qg6VNBecVpcyeuGbi8CD27IdQAixQ0pdsq6wU0a7uQNko5B+F/i5AD6WRo8uVnIGLnSBnJtWsJoP"
    "vikhW5OXcQxkrjKEiwsnIsPdeZiK4P6DAQNDKqGJshsGxw17DkZEYoErJy7k6N52CO5/nGDfHdiiZkV1a+axnauYncuwcw2zuQHX"
    "G1iNjYk1YstgFZfJIKsGqyKzYl6nhxe4sqjjr+rhv3DhgC5IC6iUGb2GfYfHoDqBVcYsqrntDaQ/apIuVmVYNdby0sESFLXfKVSq"
    "5JFoMOh8nfD0BvZsG3ulTbKgmrwqPmmsqHgyKQZ09cAM1IUNkuEKJqE0IHabggtUBfzqdtM5ADkRnargFX0CBUppUTO/aqo1IC+S"
    "B20k2WifjFNhX0lWpt0yEB7HsqbPyYaM9Az3jBn6JizmOwzmJ0rY2l4IJ+D6Iqyfg1YOvtyk9dWA0/OWkxuWlbZxfKsinFU/UBAH"
    "eXxHBpBVcDQX7cGT8t661TdL6fL6mWXrWzqna1wVx4c8vYdPYnu9/k0Pn60URaz6O52D2yn8CsqOrC+mW/I/Ar+hzTPrBqehYVYB"
    "8mGQnJqiBtnNCxbudQRd6fbhqA6HNS9AClNwVC5uRPIWDNV3jEWKpXBoKoD9Kj8GcESeX4otAmIIIpCDPSpoHAwZ2gPFkW5aabwj"
    "Rzx2CIoPYIePENT61XrEaIJIA731eez2CqxvwZqGExL3BBzXfibFpdqo8/zZzJxR4ucbG1ok+nLt7HEYuR36xtKCdXwdOsoiixiR"
    "4XodHKVLK2XMQoS9uEZ8cpXk1CLm0jqhSrsbXbY0T+ApOdTFjpSgp7umHIZjLZOxpJuRS7r0f+Ur2kQUFugiVD/fzfSsZPB6yFoA"
    "MuD5Vkrw6uvciln1HnoQej4yOIEVhQZRmUO5mCbTVCqLAkt/wXCwBPsHLcX3gflogB3POSyCnSlh/6TthmmscFnLAfYcPPsavOyQ"
    "r6oCpUIV6uqqLK7P9uVLP5rYG874cDkTiU2NNavRZ6H3TTiz9/a9CbD30m/dCW7F96nF+0Xylu8+9Hk1hIdUsdVwpnyiL5em1DVZ"
    "gpGVmVzYrJxWfUBXik1RrM6J6h1l/LcFGe8n4vURbijlxElla9KRvQl5IivmsVRjWGrlIznD7UXtvJZLXcNmJ6WyGMkbpmowPR4y"
    "NNWldoclfwBih/CcgdodxLUDhGPTMNifEY5IU+dGWoZsLWEaq1ixcDWb6Tyqqr66XIenFr9NFUqjUByD3CREanIJMacgW9UxXUEb"
    "I1rixW3s5VXsqVXs6SXM+SXiyxuwspViYjQKWoZGASR0c6mZGod7uJlHdCU9IRltSpOlBlHa/UobLRn5nRMhl6HruygaRUXujSt9"
    "8On4n+rr2WRoGu7oEl3oY114pJhbY+aH85brXUtD2sJhKmRSUtXEWNe0fGAcBj6sunW6YuxqgjkYEM8bwj+PSZyCTEJ3Eza2DPMb"
    "lldXLFcb2gWUDBs2uukct+oHWsDaDXSuOi+/EPy/fY3e/z7d5W6FKr7k6UGXqfJompC671l45/LVjP3N7w7+6E2Qfeij0wtEQwXv"
    "6KZzNnpsTv7PfWXNSP9MbuKm5fGdzC/8uIHfy6UK9dFHpyOWdhK+upm4nEzJ7zE1vzKRdCnbq90tc3ISqqrFa7dwNXmN+ylOVGPE"
    "cnfOMJiHq5kCuNtdQuuqjmVr2FM0DA0HTN4GIw90026k4AaqDiUDMDbh6uCmJo3ZAZJqP6ZacJ1Sk0vZF5yQq1VFuoLRtLO473MC"
    "caQc0E5VY+0c3Jh38pzxlQ2S89dpnFime2GT7iI0FYdnd1m5kK45LIWsR4a5bsJyy3IjA2/pAeoBeUVyH5OnHi0ND3VPNPyv+Ffh"
    "QkaB5Fogkp6Vpwxd2db3MVwq47y+Qz9mKFBvXC6Ry6py0m2eCg07CnmcjK0khZRwGoaE+rCWu8cNBx5NG13uhfUAK722e0PCfxOz"
    "ugizy0ZVWmpFy/lVWFQ+kli3ay8oN8/oSJzgjz47MI7hQzAIb1wySIU36XmmIc7Ncdeeqo3fLVRe98mzXwCe1NZfq+6jR3X6xeTT"
    "XR/J9IY+IU6X8Scs/H4zRTfIJbqFpUXlX3vzH35wIPvuOsQh/HbR8FMVS/en90XRmc2EL6oFm6nH6IFp675D8X4RxzSmJaay/mob"
    "h/92SuaBRi6kJ5xO62vcTXgQXbjmPR0uW91CdW4lsJBzA0MMxpaZoZBgyDhWiX4RFsRdEoG1FG9koA+FE65G3x84zhpX8xwKHSZG"
    "QlKiJhGZbSylyItdh2FPFqAlav/lDM+u0CQr+zqyL9WthWNXYUgCccY6ikvfcFNI4/Hm/gG6GxwY2uo7ZGU/7Yr6uWJneXAlfrpm"
    "eXkHHhOfkKuXp8qbCt/VAXUlPhlZFvIoN5AD8QaUoipvUX5oNkO52HqSqXlmnPhjGG6z8J5DAdNH1PRLcy4l9AoZecAQXYDZjye8"
    "rGpsZOhXLIxlW4jOJi7pbTpKkuz5ytm5UcUUtCZfrRzlWqZxrWtXiOzLk37eW4umd2zxViiSMRFmxRb1cP7aeMSdQwG/cqbtUDSy"
    "qzcvgPRz/TPoCX8UsGrj+x11fVXzz1Kgb2mW+dfcjLt6pmdkk8IJJQV4pgJv04JQQKGT1g6gh66HpYuSHerQlnt3GY4XHFLZ1d/F"
    "xbMepwjAIUTIlFqGyw+VEKocppa4AjQrOm5LSf2eMN0l1EDRzPCRWkCtnDhOmmjQOKVC53F3rCud2iRxSUw3r6aodeclLyQVkuKq"
    "JbcO3RVVWMSt4IKddLRORSOHUExJJh2JldaTSVwyqfNRkSgKZdjZNIVaGEJRKzaP0lBH1ZimNaxLmaSbej9dmyf+kod3jHHunnl8"
    "Sop4TXeP9DloLFRh5LLCIUeV7h9cWnER7412OL2/8ngX9xtQL2tZw/kurE35cMYs3JMzvOcAjJYCbM262QAreoVqAocCwj2G0/+s"
    "y0sbxmHtNfwjZ+SmuVS+FE5J3LYZIZjgL+qSitNVElW6Jwrp5DG1U6Xe/5YuV6/n9g7G7443KzG3yvFu59LP310L2Vs2/OfrXeco"
    "fKXLG62vFOnwuWfW6pNZPmvgHbo9WrOp/ua3MkRnlapbK8knJtl3J9kmh6zBr8DwkBawhpH0Cn8Cenh+4fgwVzh+yVfu1aSNDFhb"
    "vxCbQgEqJs08/XQepjUUMWAoDFhaOUNZ444aS1RVKc3fCKPU8zkUYDmgNgFGtWzFJKL2mLfYy5aVeTGuqWpqnIdeRcmndp4USarm"
    "gCjHnXdPpC+cQmwdoZTzuKn31EOWF1PcXAyNk/0RR688ZruUAvU0wN7RDEPTOpjzdqZiovcSXNcZugTv5CmzEkX6EK2jh5SXcyrt"
    "Pp7PFoFuovJ6j4b087BpHpF2vrNLSft0DnqQXl8W+Lkq3HAC764aHr9NBa00R+ubECAvrUxF42J+yPPiH3b4+rmEet6moZZIdDXv"
    "nKRMflqMqiKrwqQEXv0VOTzV/TXj4PhRe/ITH+7o3FQ9EWfSz9+Z52uzXb68I6GqNze+eqs8sikPefCL5Bbvduog/K7Re2Tv4bq9"
    "Np1z/1CYbkI6Py2AN80FeNt90w7gs+/M6P3W4oEJgwF8AXgoC40iPSAdKZt9+uWaYy72T+c5ffbucSBK9ARPEM27M6yUNJihqmF0"
    "EAamDKVKCi12urSqm0urSljzVuIIs3ImcCiJoibCBHsOLTk1eVSe13pQgNcyjhvrxrY0wtKS4Vor3cJFZSKGZz1gnbMerF7ihL+z"
    "8Exxqw4H98jQr3rIrtKUxbbi8FFy6StvqvS4ZDZMiX/1d1pQbqdxgCXjypqaA3AVITkElY8zoIpiU/2dWyTOoNLXu9g5q/a4ECtb"
    "KOq5jerpqDQtjI+cDrA3tDwUGR6WNNU0LCxbpM09uc/QymC9hb2KW0O++LmYl+cTRDYXJYYVgdUy+SoHJtQ1ibJdn6sQSAtTu50b"
    "79S5GYf89IvUd2V9KKOj38KPHsnxjYWYb9aTdCH37BDeafpr663kKLrS/fDxun6n+MYX9/3OkUVWjuTBiosF1uXnFFT4PKO31Pr/"
    "uQB8XJV9d6FQytjPFxJ4KJvbcOGQb0D43UP/9xSLTmw5Q2vGovrIQifVoh2MP1tEqhopyVTSLONQIuSNy3n+mwssfdBO7tOVsNI5"
    "TtXDFfSJWUEhwK4eoqpPGfyvLcYGhTECgCimlgBzVsdWmKSHqofYW03wEA+3mLPfuXZCNqHkY3tvpK6KkTEu+SqHvz+q0KTsP+k5"
    "y9DdAHZ2PXpf/U95ge6TKri9cAA/1qe/0d8q4XWAs8zlCfQnr39cCyDCcfbPDBquqdzcshwdNqzsCMNvmVYP5o6Qz7+U8Cl10dWM"
    "Vh8i6/h7yIKmSHVMSohaaO/IOEIzLbZGlsBrF5MjTOvw6W7mqjduvYvSJU3G9Tfee/uyqTdqf/jKjodBv7XS41/vE+DemD+7LS+I"
    "iCgbJ9BG5Yzf5yG95dlvWQD+ZHpDIJ9ZZwatX+l1g134U+DRrAqXdtx7jb5nb/LvlxES3VyxMirFrUraVBXyBVslxloMMirn6TQ6"
    "l3kBeWAtKF+VkXtwlc4sEUqTqzROTi/2Jg7cXYvHNaU7VWpAKUArRZT62FV/66/BXVdWKva9tFse/5aRekRiT6Xz5gPUtWqx6HBV"
    "m+z99ckisxKPpxatjF/5gmc2e+tMq16nppLiUX2eYm9di4CsAnUqdxD7270lw0gRV2JW4+q+mnZjy6k1mBk1iNLn5BxOXHApUK6U"
    "npxieNX3nYKR6ycYyonlrx2p8Ph9ffyrTy66CRINKWnoxcGPXBk0TdjllBxlia4lAyPqcOFxVjLV9fsy6a37kP6N7yR7A++N8b3x"
    "9vYDPNmzJkUM9mngu2X8epRZAfzme/n39IvKv8/NEKh3Nb4lD7jpzTN71KpSnPUbFn7aXaBxsPbwvn7D8cGAj19NXPjSu0358Mqf"
    "tfdkil0VLjjYdcbRqKpSGu9nXVAlnJm6n7zKtiPUTSskavq4cqKjGFRZLn0Yos67eQMz+Ib6XilW/dZD0MOTAeqatQN5bWSfnOnP"
    "fTlOC8HNvvo6taslp17Oe6d0h0jP3b1nNjik8xS9nycX0/vos4RQ1aHrVTztKkM3c6r0d7qijHz7TeGmPlWGKji6/nIogDtFM5Lt"
    "JNptx/NwWxHOrqfSo8p9X6mn8zubGQ5HTkMVH1GtCFKgeySUhHILpVnvGQiZGsrx2UtN0Tzd6lFkgENV+hR7uEWZGbIPcXqft65E"
    "n+M7xTJ670xcaPMXxOm9HtwfWSXT+akgnWP5OYVB3vhd/+DboET98ZcugN5coDcfyC5Gqyu1bWN+0lgreKnQD90hSd+GxqgS0XOi"
    "N2+Cvxl+sfWGTAoxPNRaRuTq7Zkh6MZ47+ANq7cJ42NEH3bo/P3F+39nN8p5UL2vwix/Pv5B6BCWSWev2WRv+Prujb635KbPcCFd"
    "tmD1OtXFtYPJaHVTHEO4eMEyV6O/cYYZGCrGOkDYhnKcLKRzxqEFmeVRFafqku5knhJEXtcZvAixAsNybDkWpgNulxLDVGRd1Wx/"
    "0XCoZHlmw3Ciablg04EVIXYVDqoc65tSuge9i169irIRy5yhqMJARr6n85Vxu+6zGp2BYa2blnzlnLaypNgbs/fc3tDl5PxO6jrk"
    "NyEUPSXT7Nn4ZNof2c+17vT4teZEYiP4/u9mm7TzQ9/O+N/q+d9qnzeN0hunr0nfjOVvvsSdqKASTmlS8G7gN0MQLZYOYTSdnTgv"
    "n115b1znDx9v671vKtJ4ZHFPjuAeTrbkfaLkzucma3WakPUuKD9Z1OuZfaCoUMhvw+nnpTmFXq+HW1UzSRpVtxq3Nyk3fFjoF4/D"
    "omQlQFWUNjWymXluH5r5RagEdRzjGn5a4G6iMlto6bkb+o0aZppzSBNMPWEN/Whn8Oev/Em7pL/e4eyk1DBzcxkq1/VZjg7Ap5YN"
    "n9lJu7YyOOUMPvRUpUrvL2NWVUxTotoNtWD7hCLNSrUuZMx2On8e3sH45pV78D2dYP+8dfT+2+eAvlkow+z1/G+N2XvCIB/FaApb"
    "DuY5Az8LvJyZjGtKe0PvDZm8O35rTuFt/duuBv+ge3eAt25Zyi+VByjPDeBngF8SDk5vqEqR8lCFuL0359YCu+Vhs7+/+d0nhK6S"
    "0LPw/AX4uM1/90myv0O6yQqbVEr08A1/I/U3WlwKHfQ7Df5rQfghbD9M7c+p9/V+R/D3xgco3nMKOaTEPXV3txj29FkiyLsr1KCQ"
    "4VzLckYQ6ExJU5/vE0mFKIsaV3JQ4XRB6vDlTtX9lS9oAStEmTbGEUnJMx8SQUEejqlUUTZ8fNHy0naaQynRV7VG1+8YwB0hlGjH"
    "06qT3lNVJV2Ldi0xLetv9ZreWNznXxmW1gWDqhbpXnuP7Y3YVwX9Dtr77P3f+vPprQylxuuLBu5Pbkr6arLawD828Fu6rCwqTTdO"
    "nxS8JfTxv/NHbx7xphzAn6CLoXu+vFfurfb4LS3l7jVi69e/Zfy/FMBPZ6x2zvb99pRVEW9+Tm/FxRuR/5n3bm89ehemb5j4C9R7"
    "6EbqYboJwezF/nr89TnQcnbn/sZkkY/cUeXvfnWFNdXmHVwjvZn+uvWZyg+8p0o9fNovUBlTRhqIyDfbyVTxGVb4IAFwAd1c30HC"
    "4OlONdcRlDg1TH2OJg+FRJJ39eROOnzsq0OL2nUms+k7VWXEl6NQTSGSQre7C9BXgaebOMOXVbjBpazZqPK/3xG9Aeo+O7Rp9nmu"
    "8pUVHfQ7XZ8j5u0JV3T4kMndJ5d7pef71rjbh9MO4pF9vu8Ee4PVbqbwTruTM5gsxM4qztqcdeix/HZm/EvZ7uwLMzcX6V9k/L0x"
    "/1+6AN56+NDHn7y/IG9MmaG6HysfzbbEu4EfTeC/tzCuk8pOWDK72mVvvo03+N4T1NG7EHqPXu/v30Tn5g229+b2PpDe1wmnpAqQ"
    "HvaRyDBdCDi9GzsMky+3ZiHuzcUiI1GXV8tc8bGbtsoMS5ejhpkw7sLrTwYKJ9JQSOVOdVd13BfCgpCwGb2fSvIySn/ufudTYq0d"
    "xJUUexJFhT6i7xORhSo3mkaWp5bz0f0SOcBZQRayBesNTE09hVHapoVi6S0H6t75Eq+/Zv8svJH7heSdXqTPtGkDzIc3vWGOd0R+"
    "5/BG6Z9B78L2u2pWslQP0UWU3qnhSNj5Iwv/3sDJzAFqzbm38a/v/Sx3/lnVqed9vu3xLTuAP/zF9u4Eb976b5Xz/DJ0Fb3Udv2W"
    "JOP/iIUfC9IcQQ6sdwUqtHcOOjuR3hD7W4zdL7r0e2qEvfmDHuRbWQX8ze5dYP418nr+8M283nhRT8HveqknTRNSBZuCd+uPdcI3"
    "nUOWmalEpvPQsIh+f2ekkVLL6zFckH5x9vve/Mov4ls74S2IhHYKhWqK9eWdlTvI4+rNtYg8Fl6LSTubzssbpHYuuU7nZTUj9CY5"
    "0TQc0lv1FhB6ndK3u2/6iN4E1YdFvWHmW2PwHq/bWxxUKuBsxi+SzGD13+eAP7DwGUWF2XNyazIDB9w0Fm9Tvc+u999vPbxt99rT"
    "X3r0Gn5vOOGTRL/KelaTdgMZuyvQZA9VZJzfATwmVoyMeO7bhmC9i7D3+HaL0ecJvUl6T3j2pgXgP8wvAH94A/ZG6PMevwB8dUpV"
    "HRmgegcySqmouwGQrCaeGkAKnlMFxenBhcZxXb7ctRK6vPneOvy5+53Mf66j/sgaiDJglTcVHs25hFgePh0i8V1qLfzeh+nDEP/+"
    "6S6SLijv1f0CcWFcT7jlz6XXUfn7pvPzMkS+iOCfb29Y4X/WuyC+nUH2GKI8/xULLwLSjv0SGWt5dvhoN6MNu3W9b3Gob7LF3nP6"
    "i46/cAf4dsdb/7g3rPh2q8xvEm5CLu1L+QWk3fw4huPWckSgpayaeFSTuNoVMjaNVMCsZzvqHY72eUJvtcY/wDdtJW85erbdN722"
    "9/18oiwDUYlPJ6yKjzPSDACY1utT4iWf8Kl6MhSm88jytpcTlSbTE+iNm/15OphFlnQqLMtYWtK4PTNO7RjXery6D5l6w0R/i3qN"
    "zj+A3uRdR6/H/MsM6Ns9796Q462f5d/7rYafgUVvyhIB57LC3TPW8W/zmiQnUtHkm8atR+3XZ/YWbzb8Xk/+/+fQ6/9f3oG9jNC8"
    "ZmAAAAAASUVORK5CYII="
)
