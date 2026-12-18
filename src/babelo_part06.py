        self.entry = ttk.Entry(f)
        self.entry.pack(side="left", fill="x", expand=True, padx=4)
        enable_clipboard(self.entry, root)
        go_addr = lambda: self._safe(lambda: br.go(normalize_url(self.entry.get(), CFG.get("br_search", "google"))))
        self.entry.bind("<Return>", lambda e: go_addr())
        btn("Enter ↵", go_addr, 8)                                   # кнопка справа от адресной строки
        self.star = btn("☆", self.toggle_star)
        menu = tk.Menu(w, tearoff=0, postcommand=lambda: self._fill_menu(menu))
        mb = ttk.Menubutton(f, text="Закладки ▾", menu=menu)
        mb.pack(side="left", padx=1)
        btn("＋", guard(lambda: br.new_tab(CFG.get("br_home", "https://www.google.com"))))
        w.protocol("WM_DELETE_WINDOW", self.dismiss)
        threading.Thread(target=self._poll, daemon=True).start()

    def _safe(self, fn):
        try:
            fn()
        except Exception as e:
            self.app.set_status("Браузер: %s" % e)

    def dismiss(self):
        self.dismissed = True
        if self.win is not None:
            self.win.withdraw()

    def hide(self):
        if self.win is not None:
            self.win.withdraw()

    def toggle_star(self):
        if self.url:
            BOOKMARKS.toggle(self.url, self.win.title().replace("Video Translation — ", ""))
            self._mark()

    def _mark(self):
        try:
            self.star.config(text="★" if BOOKMARKS.has(self.url) else "☆")
        except Exception:
            pass

    def _fill_menu(self, menu):
        menu.delete(0, "end")
        here = self.url
        menu.add_command(label=("Убрать эту страницу из закладок" if BOOKMARKS.has(here) else "Добавить эту страницу в закладки"),
                         command=self.toggle_star)
        menu.add_separator()
        if not BOOKMARKS.items:
            menu.add_command(label="(закладок пока нет)", state="disabled")
        for it in list(BOOKMARKS.items)[:40]:
            menu.add_command(label=it["title"][:60], command=lambda u=it["url"]: self._safe(lambda: self.app.browser.go(u)))

    def update(self, url, title):
        self.url = url
        try:
            self.win.title("Video Translation — %s" % (title or url)[:60])
            if self.win.focus_get() is not self.entry and self.entry.get() != url:
                self.entry.delete(0, "end")
                self.entry.insert(0, url)
            self._mark()
        except Exception:
            pass

    def _poll(self):
        while not self.stop_evt.is_set():
            time.sleep(0.8)
            try:
                if not self.app.browser.alive:
                    continue
                a = self.app.browser.active()
                if a is not None:
                    self.app.ui(self.update, a[1], a[2])
            except Exception as e:
                log("панель браузера: %s" % e)

# ---------------------------------------------------------------- обновление из файлов, скачанных из чата (без GitHub и сборки)
def downloads_dir():
    return os.path.join(os.path.expanduser("~"), "Downloads")

def _version_in(src):
    m = re.search(r'^APP_VERSION = "([^"]+)"', src, re.M)
    return m.group(1) if m else None

_VERSION_CACHE = {}

def read_update_version(path):
    """Версия кода в файле обновления (babelo.py или архив babelo-windows.zip) или None."""
    import zipfile
    try:
        st = os.stat(path)
        key = (path, st.st_mtime, st.st_size)
        if key in _VERSION_CACHE:
            return _VERSION_CACHE[key]
        v = _read_update_version(path)
        _VERSION_CACHE[key] = v
        return v
    except Exception:
        return None

def _read_update_version(path):
    import zipfile
    try:
        if path.lower().endswith(".zip"):
            with zipfile.ZipFile(path) as z:
                name = next((n for n in z.namelist() if n == "babelo.py" or n.endswith("/babelo.py")), None)
                return _version_in(z.read(name).decode("utf-8", "replace")) if name else None
        with open(path, encoding="utf-8", errors="replace") as f:
            return _version_in(f.read())
    except Exception:
        return None

def find_local_update(folder=None):
    """Самый новый файл Video Translation в «Загрузках», версия которого новее запущенной: (версия, путь) или None."""
    import glob
    d = folder or downloads_dir()
    best = None
    for f in glob.glob(os.path.join(d, "babelo-windows*.zip")) + glob.glob(os.path.join(d, "babelo*.py")):
        ver = read_update_version(f)
        if ver and ver > APP_VERSION and (best is None or ver > best[0]):
            best = (ver, f)
    return best

def install_local_update(path):
    """Кладёт код (и расширение) в %LOCALAPPDATA%\\Babelo\\code: при следующем запуске программа стартует уже с ним."""
    import zipfile, shutil
    code = os.path.join(DATA, "code")
    tmp = os.path.join(code, "_new")
    os.makedirs(code, exist_ok=True)
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    root = os.path.realpath(tmp)
    if path.lower().endswith(".zip"):
        with zipfile.ZipFile(path) as z:
            for n in z.namelist():
                parts = n.split("/")
                rel = "/".join(parts[1:]) if len(parts) > 1 else n
                if not (rel == "babelo.py" or rel.startswith("extension/")) or n.endswith("/"):
                    continue
                target = os.path.realpath(os.path.join(tmp, *rel.split("/")))
                if not target.startswith(root):
                    raise RuntimeError("небезопасный архив обновления")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(n) as src, open(target, "wb") as dst:
                    dst.write(src.read())
    else:
        shutil.copyfile(path, os.path.join(tmp, "babelo.py"))
    newpy = os.path.join(tmp, "babelo.py")
    with open(newpy, encoding="utf-8") as f:
        src = f.read()
    compile(src, newpy, "exec")                                    # файл должен быть исправным
    ver = _version_in(src)
    if not ver:
        raise RuntimeError("в файле нет версии кода — это не обновление Video Translation")
    if os.path.isdir(os.path.join(tmp, "extension")):
        shutil.rmtree(os.path.join(code, "extension"), ignore_errors=True)
        shutil.copytree(os.path.join(tmp, "extension"), os.path.join(code, "extension"))
    os.replace(newpy, os.path.join(code, "babelo.py"))             # последним: подмена одним действием
    for name in ("starting.flag", "babelo.py.bad"):
        try:
            os.remove(os.path.join(code, name))
        except OSError:
            pass
    shutil.rmtree(tmp, ignore_errors=True)
    return ver

import io, base64
# ---------------------------------------------------------------- оформление: золотая надпись, знак PANACEA UNIVERSAL, кнопки-«таблетки»
BANNER_PNG_B64 = (
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAQDAwMDAgQDAwMEBAQFBgoGBgUFBgwICQcKDgwPDg4MDQ0PERYTDxAVEQ0NExoTFRcY"
    "GRkZDxIbHRsYHRYYGRj/2wBDAQQEBAYFBgsGBgsYEA0QGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgYGBgY"
    "GBgYGBgYGBj/wAARCADIBXgDASIAAhEBAxEB/8QAHQAAAAYDAQAAAAAAAAAAAAAAAAECAwYHBAUICf/EAF8QAAEDAwEEBgUHCAUH"
    "CAcIAwECAwQABREGBxIhMQgTQVFhkRQicYGhFTJCUnKSsRYjQ2KCosHRJDNTssIXNERjc5TSGEVUg4STs+EJJSc1NnTwJjdGdaPT"
    "4vFWZMP/xAAcAQABBQEBAQAAAAAAAAAAAAACAAEDBAUGBwj/xABJEQABAwIDBAYIAwcCBAQHAAABAAIDBBEFITEGEkFRE2FxgZGh"
    "BxQiMrHB0fAVQuEWIzNDUoKScvEXJGLSU6KywgglNERUc5P/2gAMAwEAAhEDEQA/AOB6FChVpChQoUKSSFChQpJIUKFCkkhQoUKS"
    "SFChQpJIUKFCkkhQoUKSSFChQpJIUKFDBp7JIUKPFDFJK6KhR4FHgU6a6TQxSqFJK6LFDFHQpJXQoUKFJMhQoUKSSFChQp7JIUKG"
    "DR4pWSRUKPFDFKya6KhR4FHgU9krpNClUKSV0WDRUqhT2TJNClbtDdpWSSaFK3fChjwpWTXSaFKx4UMGnsldJo8GlYoYpWSuk4oY"
    "pWKGKeyV0VCjxQ3fbSsldFQpW74UN3wpWTXSaFK3aG7T7qV0mhS92hilZK6RQpe7RFNKyV0gjNDFL3aLFLdT3SMURFOYoimm3Urp"
    "vFDFLKaGONNuJ7pvFEaWU0N2l0Se6bx30CKXu8aBTTiC6feTeKGKc3aG74UQpyn3k3ihjhS93wo92iFOUt5N4oYp3cNDqz3UQpSm"
    "3k3ihinerPcaMNmpBSFNvprFFin+q8KHVGjFGU2+Ezu0MVkdV4UAye6j9TKbfCx8UMcayeoNKEZWOVOKM8kukCxMUMVmejKPYaHo"
    "qu6n9Scm6Vqw8UMVlKjkdlNlsjsoHUpCcPBTOKGKcKfCk4qPobIrosUPdSsUMUuiSuk4oY40eKGKfokrosUMUrAo8UuiSukYoYpW"
    "KGKfo0rpNClYoYpdGldJoUrHGhil0aV0mhSscKLFLo0roscaFHihim6NK6LsoqXu+FFim6IpXRYoqXihil0RSuk0KPdo8UuiKV0m"
    "ipWKLBoTGU90WOFCjxQxQFhSRUVKosU26UkVCjxQxTbhSRUKPFDHClulJFQo8eBo8U4aUkmjo8UMcacMKSKjo8HuoYNGIyldFQo8"
    "UMUQjKa6KhSt3wo900QiKV0jFHStw9xo9w91SCEpt5JxQxStxXdR7hPZRiEpt5IxQxTnVmiKOFP0BS3kihSt2j3aXQlK6RjhQxSs"
    "UMUuiT3SaGKUBQxT9Emuk0KVijpdEnukYo8UrHhQxxp+iTXScUMUrFDFEIU90nFDFLxR7tOIUkihinNzuoblP0JTpGKGKc3KBRT9"
    "CUVk3jhQxTm6aG74UJiTpFFinMUWKYxpJGKGKc3aG7TdGlZNkUMUvdobtCY0rJGKGKVu0e724pdGlZIIoYpe7Q3DS6Ip7JGKGKc3"
    "DR9We6nEBSsmcUKe6s55UKXq7uSVljUKFCsFMhQoUKSSFChQpJIUKFCkkhQoUKSSFChg0eKSSKhSsUKSa6LBoYo6FOldFgUdChSs"
    "mQoUKFPZJChQo8GnskioUeKGBSsmuioUrFClZK6Tg0eKPBo8Gnsmuk4oYpWKGKeyV0nAo8UrdobvhSsmuk0KXihu09krpGDR4NL3"
    "aG7SsldIxQxTm7QxT2TXTeKGKd3aG7SsldN48KGKc3aPdFPupt5N4oYpzFDFPupbybxQ3ad3fChjwpbqbeTe7Q3acwe6j3TT7qW8"
    "mt2hu07umj3afdTbya3aG7Tu4aPcp91NvJrdobtO7lHuUt1LeTO7Q3fCn9w0Nyn3U28mN3wobvsp/co9yn3U28mN00N2n9yj3Kfc"
    "S3kxu0N2n9yj3KW4m3lj7tDdrI3KG5T7iW+sfdotysnq/Ch1ZoxElvrG3OFFuVl9XQ6qjEKXSLE3KLq6zepPdSgwT2VK2mJTGWyw"
    "OrPdRho1skxSeynUwVHsq1Hh7naBAakBajqSeyjDBreItq1fRrIbs7hOd2tCLBpHaBQurWDUqOiMT2Ur0VR7KljVheVyQT7qykab"
    "eJxuce6tOPZqZ35VXdisbeKhQhqPZTghK+rVkwtnt9nYMWzTngfpJYVjzxity1sm1AnHpERiKP8A/YktoPlnNXI9ln8clQm2kpYz"
    "Z0gHeFUIgK+rSxblfVq5E7LlI/zm82xrwQVuH4Jp5GzyyN/117dWe5mLj4qVV5myTjwVN21dLwcT2A/RUwLco/RNKFsWfoGrua0T"
    "ppOMuXF0/abQPwNbm3bN4FxcDVr09c5yzyS0pbpPuQmrP7JhgvIQAoHbWR3s1pPd+q57+SnPqnypQtDn1DXXlo6M2tbsUmNs8kR0"
    "H6c90sAffUD8KlbvRHvFtsjt0vKbY000N5ce2MOz5G72kIBTnHcCT4GqEtHhEB3ZKlt+QNz4C6uQ4pWT5x077dYt8SuHE2Z08mz5"
    "U4mxPHj1Z8q6Tek7BLCtaX7fqG/PNkpKUNIhI3hzBHFQ9hOa1cna3s/tn/w1sjsTSxydualTFe3CyU/CoJBhsfu3d3ADzN/JaMXr"
    "0nvNDe/6KjYGlJ1wkhiFFdkOHkhlBWfIZqxbB0bNrWoUoVbdAXxba+Tr0csI+85uipxZuldtH09cWXrK7ZIUZtWTBZtjTbLg+qrd"
    "AVjxBBrqXZd0stDbSCxabzJRprUC8JTEmPf0eQr/AFLxwMn6qsHuzWJV4h0X8CEEcySfKw+KvMonu9+TwC5ts3QY2oTglV3kWGyJ"
    "PP0qZ1qh+y2lX41tNQdDaDonTi71fr9e7+w0Cp9vTFvbUpkD6Sutc3inxSg47cV2/JlrSohW8D3VrHZmFbwJBHEHtFZjcRqJCCQA"
    "OQH+581abQxt4k9pXmfP2XaP1ASxs+1FcXbirIj2y8x2kKlK+o080oo6w8glQTk8ArJAqnJMNbTikLQpKknBSoYIPcR2GvTjX2xj"
    "R+sZi7zb2fyd1DvdYm529ACXHAchTzIwFnODvJ3VeJrkHpE7M7xpjaaLlMYhoTfGBcSqKvLKpGd2RuEgEAuArwQCA4Aa1ImtqyGt"
    "HtcvpzQztbC3fGQXPK2scMU2pGDW5ftr6FcUA+wg1hqiuJPrNkVUloXsNiELKhrhkVgFFFuGswsKH0TSS0ruqsaYqYSBY25RbtZX"
    "VK7qPqFHspxTE8EukCxN00N01mejK7qUIiz9GiFG46BN0oWDunuobtbEQXTyQfKli3OHmnHtqZuGyO0CE1DRxWr3DR7hqRwdLXa4"
    "rCINulyVHkGGFuZ8gak8LYztDmgKa0hdEJP0n2uoT5uFNWBg0x1aozWRjiq16s91H1Kj2VcDGwjV3+nuWS39/pN0ZJHuQVGtjH2I"
    "R0DNw1tZmz2pjMvvn+6kfGrUWztRJo1ROxGMcVSIjrPZR+ir+qav5nZPoqKf6Xqe6S/CNBbaHmtZ/Cs5GhdmUbBEK9yyP7echsH3"
    "Ib/jV+PZKodwVd2KtC50ERw8kmlehODiU49vCukk2jZ1FUCzouGsjtky33fhvAVkIn6aiH+iaS021jkfk9Dh8171XGbGSHVwChOM"
    "cmrmb0Qk8x51kx7HcZSt2LAlPHuaZUr8BXSn5YrjjEVuFGHdHiMt48kVjva+uxTu/LEtI7kvFI+GKsN2NYPfkCjOMv4NVER9nus5"
    "YBj6UvTgPamE5j4itmzsg2hO8TpWa0O98oa/vKFWdJ1hKe/rZ77n23VK/E1qntRJKuKkk+yj/ZKib70h8kBxaoOgHmocjY3rL9Oz"
    "a43+2ubA+AUayUbGLyU5f1BppjwM1Sz+6g1vl6hPJJPurFcv7pHAnzohs9hbPeJPegOI1Z0t4LBRsaSB/SdbWRvwaZkOf4BT6NkG"
    "n0/1+vh7GbU4r+8sUy7fXs/PNYyr+59bNCcIwdn5T4lIVdYfz+Q+i2f+SvRjSvzusLq6P9XbEJ/F2lDZ1s8b+fd9Su/Zajo/FRrT"
    "Kvyz2499MKvjmfnGozR4Q3+X5n6ohLVnV5W/GhdnCO3Urv2pLCPwQaX+SOzdtP8A7sviz+vckD8GqjCr059f400u8uH6dCYsKGkL"
    "UV6g6vPipUdO7O0ctPTl/buiv4IFA2XZ+OA0qo/auTp/ACogbs79c+dJ+VHD9M0r4YNIW+AT7lR/WfEqYfJOhB83SUf9qc+f8VJN"
    "s0T2aShf71IP+OomLk52rpaZ6lclHzqRsmH8IW/4j6ICyb+s+JUp+TdGdmk4HvkP/wDHQ+TdGf8A+JwP94f/AOOo0JxzxXn30r05"
    "XYalDqA/yWf4j6KPdm/rPifqpCbXoxXLSsMeyS//AMdJ+RdGHOdMsj7Mx4f4q0SZyhzXTiZ36xqQNoD/ACW/4j6ID040efE/Vbc2"
    "DRih/wDD6x9mc5/HNENL6NWP/c84fYnn+KDWvRccHnT6bkoDiqpBT4a7WFv+IUTpKsaPPiVk/kVo1zlFvDf2ZqD+LdJOgNJqPqyL"
    "4gfaZX/AUSLoe+slF24c6MYbhbv5QUJqa5ujysRWznTqz+bvF2b+3FaV+CxTatmVuI/NakdHg5AP+FZrbIuw7VCshu7I7VCpBgeF"
    "O/l+Z+qjOI4g3R/kPoo6dl6yMs6igHwcZdR/A0w5syuiP6u42l72SFJ/vJFTJF1a7aykXSOe0U/7N4Y7QEd/1URxnEG6m/cPkq7V"
    "s41GDhuLGe/2UtpX+KmjoHUjZO/ZJntQjfH7uas8TIy+YSaeadjZBSAk/q8KA7J0J91x8vol+0VWB7TR4H6qm5enLhEH9IgSmvts"
    "qT+IrXKhYJGQD3Zq/VS3AnDct9PsdV/OsR8l9JDy2nv9s0hz8RVeTZCM+4/y/VTxbTP/ADs8/wBFRCoavqmmzGIOMVcMuz2x1RLl"
    "pgnxbQWz+6RWmlaZs6yd2NJZP+rf3h5KBrPl2SmbmwgrVgx6N+oIVaFjFJLVTeRpNgZLE1weDrX8Un+Fa17Tc1v+rLDo/UXg+RxW"
    "ZLs/Ux6s8M/gtOOvjfoVGeqNDqzW4ctUxo/nIriR37uR8KJu3qUrGKp/hbwbFqnNS0C91qOqOeAo+pV3VKIun333EtobJWrglIGS"
    "fYO2pvZ9hm0a+ICrZoy9PpVyUYqm0n3rwKs/grg3efkOs2Vd+JRt1KqHqVd1H1Cu6uhWeihtheQFL0p6MO+VMZa/FVP/APJL2pgf"
    "nItha/2l5jj+NB+Hwj+a3/IfVQHGYBlvLnIsq7qLqT3V0U50T9p6R6rOnV+Cb3H/AJ1iO9Fba62D1enIsj/5e5xnM+S6IYdCf5jf"
    "8h9U7capj+cKgA0e6lhs91XJM6Ou1qCCXtAXxSR9JlgPD9wmorc9Aahs6im62O5QVDmJMRxvH3gKsRYL0n8Mg9hB+CtRYlA82a8H"
    "vUHDdKDRrfKs6wMhO9ju4038nEH5tO/Bns94LRjka7RabqiOyj6o1uPQT9WlptylckGqz6DdVlrbrR9VRdVUgTaHVckHypwWR7H9"
    "Wceyqj6do1VgUzio11J7qLqjUlNkdx/VnyppdndHNB8qhMDU5pXclH+r8KLcrdLta09hpcew3GUr+jQnnB3hPDzPCiZQulduxi56"
    "kHqztAFourNF1ZqWtaOmk5kyIsYdynN9XknNbBjSdmbIMm4Snz2pZbS2PNRJ+Fa0GyddNmI7dth8c1MzDpncLdqggaJo+pI58PbV"
    "nR7TpeOAU2cPkdsl9a/gMCttGmQopBh2q2RyORbiIJ81AmtuDYGd38SRo81ejwUn35APE/RVCzBfeVussuOHuQkq/CtxG0ZqeWAY"
    "2nbq8DyKIjhH4VbLeprmAEtz3mxyw0rcH7uKWq+3B0fnLhKX9p5R/jWnHsAwe9L5LQhwCA+9KfD9VWzWzDXbvzdIXnjyzFUPxrJG"
    "ybaAR/8ACF2/7g1YAuDqvnOrV7VE08iWsfSNWRsNC38/l+qvs2apD/MPkq4Vsp16jirR16wO0RFH8KFWqxdZTQBbkOJP6qyKFB+x"
    "0Y4qUbL0v9Z8lzDQoUK+errzxChQoUrpIUKFCkEkKFClYp0kWKPFChSSQoUMUeKdMio8GjoU6ZFihijoUkkWKGKVihinsldJxR48"
    "KVQwadDdFihilYo8eFJNdIxR48KXihinsldIxR4pePCjxT2TXSN2hu+FLxR48Keya6Ru0N2l4o8U9k10jdobvspzFDd8KeyV0jdN"
    "DdNObtHu09k103u0N2nd2j3acNTbya3aG7T26KG7T7qbeTW6aG5T274Ue7T2TbyZ3aPcp4Jo93wp91NvJncoblPblHuU+6m3kzuU"
    "e5T25R7gp91NvJjco9yn9wd1Dc8KfdTb6Y3PCj3fCn9zwpW4e6i3UO+sfcPdQ3DWQG6Pq6fcTb6x+rPjQ6usnq/Cj6unDE2+sbq6"
    "Pq6yero+r8KfcTb6xuro+rrJDfhR9X4UW4m31i9X4UYb8KyurPdR9XT7ibpFihvwo+r8Kyuqo+qp9xD0ixOrPdR9V4Vl9VSg14Ub"
    "Y7pukWF1VK6nwrODHhTqIpPZVuOnLkDprLXBjwpaYpPZW3bglR5VsItocedShtpS1HkEjJrThw4uzKqyVrW6lR9EIn6NZbVtUoj1"
    "an0HQ01e6uWWYaD2vqwfujJqRxNMafiJBkOPzFDsT+aT/E/hWpBSQN1N+zP9FkVONsjVYR7ItRHqVJbXoG83BIVFtclxB+n1ZSn7"
    "xwKsWNNhW4AW63w4pHJYbCl/eVk1tY7Wpr2R6PAuMwdiurUU+Z4VsxMYwX3QBzJ+/isKbG6mU7sLbqGwtlbwINxuVuhjtT1heV5I"
    "B/Gt9G0Jo6GR6VPuE0jsZQhhJ953j8KlH5Faibb37m/brW3zzLlpBHuTvGsJz/J9a3iL1r5t9afnM2yOXD7N4n+FWRi1FDnJMP7R"
    "f4AnzVcUWNVegIHh8VjNQNJw04h6cjrP1pTq3j5ZA+FP/LEiOnq4MePEHYI7CGviBn41ZmzG/dFy9Xhu1XiVeYk1RCWnL9IDMZ9X"
    "cFt4CT4Lx766rtOz/Z9Z0IdtOkrM3kBSHfR0uEjsIUrJPtrMqtvKCA7rInvPXa3mT8Fcg2GrZ/aqJB3kuP081wdGt2s9QrCYFru1"
    "xJ5dS049+AIrPlbLNdwksuX2HG0+0/kNLu8lEbfwMnCeKjj2V6CdaGmw20AhI4BKRgCtRf7PZ9TWR6z6htkO6QHhhyNLaDiFeODy"
    "PiOIrIf6SKm9oYGtHaSfkPJb1NsLTRD95IT2AD6rgCRYtC2vJ1BtVtIWn5zFsYXIV7MqKR8DWpe1nsWtC1BuFqO/rHa6+mMhXuSA"
    "fjVp7XuhosmRedk9x385Uqw3F7B9jD54HwS596uNL/Zb3pu/yLLfrXNtlxjnDsSY0WnEeJB7O4jgew1Xk20xCoFhJbsy+FlrxbO0"
    "UP8ALv25rpHSnSQ0Ppq9MFGxrTr9vSr84XFqdlY70rc3k58DwPeK7V2Y7YdnG0uzg6Gu8ZLzad520rQI8pj7TXaP1k5T415A9c4n"
    "tNPwrzcLXcmLjb5siHMjqC2ZMdxTbjSu9KkkEH2Vzlc99ad6VxLusk/Fa0EMcAtG0DsFl7WuSSeO9msRyVg/Ox7K4M2R9OC9Wvqb"
    "JtaivXqCMITe4aAJbQ73WxhLw8U4V9quwtO620xrfTjd+0jfYV3t6/00Vze3D9VaT6yFeCgDWe2mINirW+FENrOwzZ9tUZdl3KKu"
    "030pwi9W5IS6T2dcg+q8Ptet3KFcJ7V9g+vtlrjs25Q03SxBWEXq3pUpgdwdSfWZV9rh3KNekTrrqid1Kj9kZrQ3W82uEy4i5XKF"
    "HSpJStEh1I3knmCk8x4EYrTp2SNG609yjJBXlCtTg7OdN75IIVgg8weRrpzbjojYN6NKvemdX23Tl3SFLVAjNqchyVc8BA4sqPej"
    "Kf1e2uVVXWLgYSDkd5J+H86me7cNn5FOAVf2ynpQa52eNsWi6leptPIwkQ5jp6+On/UvHJAH1FZT7K7F0LtY0htPthk6UuiXJCE7"
    "z9ukYblMfabzxH6ycjxry7Tci4oIjsOqUewAD4cTUs0vb71Eu0a8syHIMxhW+y71hbU0fbn4cquUdJJUutG26Zz2sF3Gy9NZ1wjw"
    "klc6WzHSOZdWEfjVD9Je+aQvmxaFuXFqRco11HoCmwfWCmyJCckcUgBonHJW731RUG7uqmokX29XW8YOVRo7ivX8N44Az34NY2oG"
    "tVa3vCZsu2llptAYixkfm2YrQ4htAJ4DiSSeKiSTkmuuo9n5GubIb3Gf396LNrsRpmxFjXbxKrJ5vJOBWGqMpR4CrVj7MZjgCpty"
    "gxQeYBU6r90Y+NbaLs60tHGZ10nyj3MNoZHmd4/CtJ2DSSHRY0dVYZKkxBeVwwTS02p1RxjJ7qv9iyaHgAFnTrL6h9KY8t74ZA+F"
    "bBrUbVtRuW2LBgpHL0SK22fMJz8aJuzw/OpPWnnRUZbNn+pLqpIgWG4yAeSm46yPPGKlkPYbq57HpMONBB7ZUlCMe4En4VZjOrH5"
    "cgemTH3kDiQt0nh7zXdundm2zW46Vt9whaajLjyYzbyFLWtRIUkHic8TxrKxmWkwRrHSsLt6+nVbrClp2TVJIa61l5vs7DEM8bnq"
    "SG2O0RIzr58yEj41nM7NNn9vOZ8m+zyOxHVRUn4LNekKtkezhZyvScFXtKz/AIqgO1nYpoB3Z1IctVlj2aYlaSidFSSUE8PWSThS"
    "e8c+7jWdRbWYXLK2IxOFzbh8jdWH4dOxpcXDLtXFTVu2bwP830XFeUPpT5bz58gUj4Vnx9S2y2kfJWn7BAI5Kj25re+8oKPxqCai"
    "VJs2oJ1plOtqfiPrYcLaspKknGRnsPOtJ8qKUrG8a7Mz0zNGi3j8VUEZ4q239oN7ko6o3SUEctxt0oT5JwK1rsy4TAVqDjme1Xrf"
    "jWFsz0pdtf64gadtLZVJlOY3yMpaQOKnFfqpHE+4dtekendmGidO6ah2iPpy2SEx2wgvyYqHHHTjitalAkknjWNi21dPhQa0Mu53"
    "AWGXMqeChdPexyC83HnZyRxBSPKsF6RKBwon71eo/wCSGk8YOl7Lju9Ba/4a5q6Sm1TQmiGE6LtOnrJInSP89QIbW621nikkDIJ5"
    "cCD5VnUW3BrZRFHCes72QHPRPUYd0DN9zlzBp7TuotU3RFvslukzpK/mtR2ytRHfgdnjyqz2ejDtakw+u+Qg2SMhDkppKvLerp/o"
    "26Z09aNhNnvdnZSXr2wJ776lBayFklDe92hCcJ9uSeJNXBhPPhWRie3lRFO6KlYLNNrm5vbsIsrFPhTXsDnk58l5aa42d6z0PIDO"
    "o7LLgFQO4p1PquY+qoZB9xqspVzdbUQVnNeoW3qPpW87NjprUMhppU50CO4OLjLmDuupHgTx7xvCvKC8SCi5SGCpKltuKbUUH1SU"
    "qIJHhwrbw/aSSsphNI3dd5HrCpT0bY5CxpuFlO3VwknfrGXcVn6RrVdYpXKhuOnkDSfikh4phTt4rPM9Z+lRokLdWAMnNa7qne0G"
    "tla2SZiQoYGeOarevvccyjMLRorU0JsQ2ia/sirvpvTMyfCQ4WlSEbqUb4AJSCojJGRnHLNTQdE7a8tGfySkA9xeaH+Ku2ejfp06"
    "d6NOlo7je49KjGe6COO88orH7pSPdVr49lcxVbWTxyvjjY0gEjO/1WjFhjHMDnE3XlJrno77S9D6Wd1Bf9MyItuaUlDkjrG1hBUc"
    "DISokAnAz3mqSlBTLpSTjFen/S01RbbTshulvnpDjLkF0qbBwSs4Dfv39w15dTJXpD6lDzrRhxCSop2yygAnlyULoGseWt0CYW8c"
    "86R1x76AaWs8BmnUwXVckKNR9K8o/ZCYLp7KSXFVni2PY/qz5UhUBxI4pIp/bKW+1YYcNDrDT6o5HZQDHGnG+n3mpoKPjTgUqnkR"
    "ieQrMat7i+SSasxxvKifKwLCSpXjSwpXca3TFhkOfNaUfdWanS8w8mVeVX2UkpVR9VGFHAo9tKBIrfuadlNjKmVD3VhuWtxs4KTU"
    "pppW6oBUxniteFmjDihWQqKpPMUyWsUrPajDmlGHld9LElQ5msdScGk4IohM8J9xpWb6We+liaodtYAJo8KI4CpW1L+CEwtWyTOX"
    "30+iconia04SoHia2EOE/KWEspKz3CrEVTK47oUMkUbRcrax5ilLABNWNobRd71lcBCtUfrHAkrUpSglKEjmpRPIcR51W8WC+zKC"
    "Hm1JUDggjBrrHo0xv6dcSE8fQh/4qK0zVSQU0k5GbRxXL41MImDotSq71nsq1Ho63tzLg22uO4rcS+wvfRvYzuk9hx31V0qS6w6U"
    "k8jXbO3KKRsgJI/5wa/uOVxNdWVLnKSkdtS4diUlXSCd3vXIyVHDHl53Zc1ji4rzzzRmekjiK21s0jPnx1utx3FJSMqISeHtrS3S"
    "2PQVrSsEYq/00zW7xWrHJTySbjTmEZlNr4cKR1bbhxmtMt5SFc6yYctJdSFKwO2oPXmvNitZkZYLqSWjTUm6z2osJhx551QQhtpJ"
    "UpaieAAHEk91dP6K6JsSJaW71tQfTCaKesFtZUkOgd7rnEI9gyezOeFTHo8aCtehLFF1DdoqH9VT2gtpDvK3sqGQn9VZHFavojh2"
    "HOTrjWz9+uriESFKhtq9Ts6wjhvkfgOwe+uarMWqKuoNLQ+ywe8/if8ATyHXqeHXk1+LRU8RcTvP0AGg7efZ4pyErQui0GLoPSlt"
    "iY4GUWvWV47x/OK9qlD2VjzNWXiST11yeSk/QaV1Y/dxUIfuwRkb2K1r96J+lUkODgnecN48zmfErhKnE55nXc5TN26tqVvOKK1d"
    "6jk/GsR28NAYAT5VCXbsongqmflBajlSsDmTWmzCwNVmumKlzt3R3DyrEcuqFc0jyq4dmWxG23PTUXUOsDIcMpAdat6FFoJQeKSs"
    "jiSRg4GMZ7anEjYbs1eB3bPIZJ7W5jo/EmuZqNp8MpZjCd51srgC3mQuspNicVqoWzDdaDmASb27gVzI3elMnLTy2j3oWU/hWwZ1"
    "re2E7rd7mbvalbpWnyVkVIdt+yq37P8AT8fU9hfmLthfTHlNvqDhYKvmL3gB6pPq8eRI48apFVyBTlK8iulw5lLisAqIc2nLMaHk"
    "Vi1+GVuGzdDMLHqOR7Cp1dXtK6jSU6n0bp+6qPN8RhFf9zjO6c+0GoPeth+i74lTujb09ZZZ4iBeVdawo9yZCRlP7affTBuZBxvU"
    "+1elI+n8a0fwp8Y/dOI6uHgcvCxVyhxrEaQjdebcjmFUOodB37Sl6Nsv9qehvnijeGUOj6yFjgseINOWjS71wfDMeOt1w/QbTvHy"
    "FdCWLU8J9lu2aht8a82lLgX6HMRvpQR9JHak+ypdfts8DZxMjwoOlOrt0prrocmApqO28gcFD1U5C0ngoHwPIivOtuMVxHCY2+rU"
    "ZlLr5hwAHjn3Z9q9v2KxiLGQWSENkbnY8RzHzCpWzbDdYXFCVMaWuq0nkoxVJHmoCpSz0b9aqTk6akj2lA/xVNonSkszzn9L03cs"
    "d6ZSVn4iptYOkBoG5rSh8XSAo9r0ffT5pNfOWM+kLaSFx3qPdHbf4L1WLD5Q28UYd5/AqkXujrq1lG85pyaB+q1v/wB3NR6fsXuE"
    "IH0u2y2j3OtFv8RXdWnr9Yr6yl2z3aNLzx3W1YV908akhb32y26kLQeaFjeHkabB/SlXE3mgB7yfLRZs9Y2F+5LDY94PndeaMvQM"
    "i3gqbgpT+tuZPmajVxtM1okOJXw769NbroTSd4bUJVmYaWf0kcBs+XI+VU7rjo+svsOSLEEyRxJbCcOD9nt91ep4P6W23Ecg3b8B"
    "9PpdSQvo6j2Wu3T16eOnjZcFyW3Gjg5rWrfKTxq2dbaIfs1xcacb3cVVlyhlpZwK9Xw3bBlYwOY690NTSPhNisX03HbRpnnPOtY9"
    "vJJrHLpB510LMcdzWU+VzSpCi445VlNXEk8TioumQe+n25BHI1pQY046lOyscOKlrdwHfWY3OBHOoi1KOOdZrUjOONbUGJ7+q0oc"
    "RcOKliJiT20K0DT5zzoVoCdhF1pMxEkKn6FChXyEvOUKFChSSQoUKUKJJCtqzFjq0RMmqaBkInsNJc7QlTbpI95SnyrVVu4//wB3"
    "U/8A/M4//hPVBUEhotzHxCgqCQ0W5j4haSjAowKFWFNdChQoU6ZChQxSsU9k10WKPFDFHinTXRYo8UeKPFKya6ICjxR0eKKyG6IC"
    "jxR0MU6V0MChR4pWKeyG6RijxSwmjxT2SukbtGE0vdo8U6G6Ru0eKVij3aeya6Tjwo8UsJowmismJSAKG7Tm7SsU9kJcm92j3Kcx"
    "R7tPZDdNhFGEU5umjCKKybeTe7RhNO7lHuU4CbeTW7R7lO7tKCaKybeTO54Ue5T25RhFOAhLkyEUe4KfCKMIog1DvJncHdRhHhT4"
    "RRhFOGod5MBFHueFZARRhFFupt9Y+5Sgin9ylBFOGod9Y/V0YbHdWQG6UEUe6hL1jBvwow3WSG6UG6fdTF6xuro+rrJDYpQbHdRB"
    "qEvWKG6MN1lhujDdEGoS9YvVeFGGqyw3RhqnDUPSLFDXhTiWePKslLXHlWbGhKcIPBKe81PEwalRPlssJqLnsrbwrJIkAKSjdR9d"
    "fAVsIseOwAUthavrLH4Cs9Li1HKlE+2tGJx0aFmT1RGiVDstuj4VIKpCvqp9VP8AM1umZKWE7kRluOnuaTu+Z5mtWhWe2pPpw2uE"
    "05drokOpbVustEZBUBkkjtxwq067W777nqWSekqHhl7LMtGnJ9xLT8hYiR3VbqFuDKnT3ITzV7eA8a2r6dKWxRbZhv3ZxPNanTuZ"
    "/Z3QfMioydcrvG0ViNvbjb8R6HHycBDqgd3z4D31I9n170/A1S2L2EZW2rqOs4jrAR6oB4b2N7A8Ky6iunBIva3AfVdBRYTTMAJb"
    "vHmfotZc9XS7fHKLXbE2ZR+a+y03vj2FSDnzqtrzrfahADzzeqrjdrYTvuBTh3mvtAesgeIO7XSmvdY2C62T5NgwzNcPzkrb9XHj"
    "3Dx4Y51zJJksuTXpFtkudSl5YYczhRQFEA59nnWXLK+UXcTdb8UTIx7AAC1CdYN3lY9JmOh5X0ZCyrPsUTxpqQ6sqwVHHdTdzs1u"
    "uSlKeSmHJPEyGG/UUf12x+KcHwNR2S3fLCE+kIDsRRw27nfaX4JX2HwOD4VQe97fe8VcZY6LcLkKTwzkcsEc6tXZV0ktpOyh9qLa"
    "bp8p2NJ9eyXJRcYx29Ur5zJ+ycd6TVKMXSNKUEZLTp+gvt9h7adcfaaOHH20+1XGo94OHUpdF6lbKuk/s42qKZtqZv5Pagc4fJN0"
    "cSkuq/1LvzHPZwV4VcK1FKilRwRzHdXiWu6Q0DHXFfHOAP51fWyLpka72epbst6fGp9PoG6lq6OKW/FHZ1To9Yj9RRI7iKj3Wg5F"
    "PdemDrg48KhOvtnekNpdh+SdXaeYuTaAQxIwUSIpPa06n1kezke0GuOL/wBPbUM7fbsWnm4ueSgBn8FH41Vl/wCkvtm1NvhF1kRW"
    "ldg4AfeOPhVyKDe0z7LlRPkDdclLdsvRku+ztmXe9O3yJfbGyC44y8621PioHMqbzh0AfSRx70iudXJEVIz1ue48h8a291uWvNVK"
    "6m7X6RMSs8WevK8/sp4VhxtB3N+QplMG5yHUHC22YayUnuPA4qyaap0DLDm4gfFRdNHz8M1rHLmwhWEEH2ZV/Kt5o3aBqbR2qG73"
    "pa9XC0y0kbzkRYT1o+qtPELT4KyK20PZldhhT1hWyPrT30MjyWoH4VKrLsuuE6axBiTLSiS+4lpmPG6x9a1qOEpAQjGSSBzqzBRW"
    "O9PM0DquUD5naRsJ7cltLz0htsmpkq3Lg9GbV9QED944+FQedO1zfSflbUklaVc0qeUR5JwK7h0/0GNNR4rC9T62vMmQUJLrUCM0"
    "yhKscUhSt4kA5GeGan9q6JWxS2LSp+x3S5lP/Trk5g+1KN0VpNxHCox7Tnv7BYfL4quWVrtAAvM4aLZfVvzrk4fBCAn4mthF0nYW"
    "nUpTHD6zy61zez7hXptqnSmxjZHs8n6rXs/0y01CR+aQuGh51948G2kqc3jlSsDwGT2VwZedX3y6XqXcnpiYz0t5b7jcBtMdtKlH"
    "JCQgDgOAHgBV6ixXDnEvipBlxcbnzuoX0NW7J89uz7C09v0pNCR6FZJQRjmxGUkeeKlmmtA3K+akg2WJb4qZs15LDKH5LZUVH9UK"
    "KsDiTw4AE1EvSn5Tw9IfffJ/tHFL/E1170XtnDdrsS9o9zjgSJrao9qSocUM5w48PFZG4k/VCj9Ktafa6WnivFG0csifmom4FG83"
    "ke4rDtPRYu0YJ+WNaWqKB85ECG4+R71bgqVs9HTRjUYolapvrzuODiGWW0g/ZO8fjVwPO8/41qblcoVrtUm6XKU1GhRWlPvvuHCW"
    "0JGVKPsArAk2oxWc3dNbsDR8rq/HhNJHozzK5V2r7NJ2ztLE1i5JulqkLKG5CW+rcbV9VxGTjPYoZSeXA8Kp+ReN1RG9UzuG05/a"
    "bthuSbgtcS1XyOqzQo6jwiIKt6Ms/rdcELUf1lDsqlpsuTHlOx5Ta2n21qbcbVzQtJwpJ9hBHurvsGxeSamtUG7xqef687LLraRk"
    "DwWe6VJnr0cfOrWvXkkn1vjUccnKVwzwrEdmEA8alnryomNClce9qbeB3uGa9Iui7qn8p+jhZt9wLety3be5x5bispz+ypNeVPpy"
    "gvOa7i6BGrUvflbpF131z1FyZQT2cW3MeSK4fauT1qiIOrSD8j5FX6I7koPPL77121UV2jxTL2YXltPzkx+sGO9JBqT74z2Vg3lg"
    "TtPToeAeujuIx7UmvNqWTopmSciD5rblG8wt6l5F7XlqibZLskE7sjqpI9qkDPxBqN2lLkuWlCcnjUw6QMFcLaVCeKcF6Kps+1tw"
    "j8FCro6Gmxk6t1OraDqCHvWK0OhMVtxOUy5YwRwPNDfBR71FI7DXpdXiApi9zzk37AWDA0yhtuK6X6MmxxWzrQHy3fIyUahuzaVu"
    "oUPWisc0NeCjwUrxwPo1fPtzTAcGK0+qtV2rR+lZV9u76W47CSQCcFasZCR5e4Zrzmommrqgvdm5x/2C3GbkLLaAKH7bNq8DZhoR"
    "6SlaV3SQkois545P0v8A67ieyvLHXN9vmqdYGOx19yvl0fA3W8uOKUs4SlI55JICRVhbctsU/V+ppt+uLu8grLcOMTwA7OHZwwT3"
    "DArX9DvS7us+lzp+bLBeRbVO3iQojP8AVJ9T/wDUUiup3I8Lp+gaf3hF3Hl1fTx5LMY51VJ0p90ZBXHsXT0xtlWmUaZh7PrpIs7Z"
    "K48ea0y4lneOSkfnAUjOTw5ZPCrPuW0bpmT4imLZsjZguEY68dTn24U7XWiSkIACRimJ0tqDbJExeAlltThz4CsNuKE2BhYTzIuV"
    "cNMMyHkDtXk/tO2obWtP7QZkHaQbgnUrCeEaXu7rW8MpUN0lJTyPqk5xiqZgJlTFgK31qUcknmT31d/SdvMW+azbbKG3Za5rziXs"
    "ZUloDdIB7iog47xVr9F7oqflfaYmudesuR7A5hyHBSSh2ePrqPNDXdjirswOJ6SrnfA607/ZaBkMsyAbAc/vJZ9OGyM3oxm75Kjt"
    "n+x3V+u5vo+nbDNuKkkBamm/Ub+0s4Sn3mug7H0HdcymUuXS4WO2ZHFC3VPKHt3E4+Nd1Wez2mwWdi02O3RbfBYTutx4zYbQkeAH"
    "486yZc2JAiLlTpLMZhAyp15YQlPtJ4ViS7QTE7sDAB15n6K8yiZa7yuKJHQSu5jHqNXWhbuOCVR3Ujz4/hVTar6Mm0PRGoIEW42h"
    "D0GfMagt3GG51zIW6sIAVwBQfW+kAPGvQVra1syeuPoDWvLAqRnHV+mIznzqWhceXGStJafaXhSVDC0q45BHYaEY1WREGZuXWLJG"
    "kicLMPmmrZAYtdojW6KndYjNIYbSOxKEhIHkKyjjFFvVgXqei26emzlq3UssqXnuOOFYLWue4DiVeLg0X5Lz76cOslzLq3ZWFndk"
    "SgnA7W2xvH3ZLflXJlrs8mYRhJx41c21ld22s9JiLp3T0F+4S91MePGaGSt1wlZ48gAndyTwASSeVdxbDejHpXZjaY1zv7MW+anw"
    "FKkOI3mIivqspI5j+0PE9m6OFdjWzxUhAf8AlAAHZr53WPTNdM2445+P6LjrZ70UdpmsojM5jT5gQXACmXclejoUO9KSN9Q9icVf"
    "Nj6CaEsJN91sw0vtRChFwfeWofhXZJWlCSpRAAGSSap/WXSe2Q6JurlsuF+cmS2zurbgNF3dPcTyrLZidbUOLaZtuwX8Sf0VswQx"
    "i8hVar6DmlCyUo1lcUrxwUqE2R5Aj8agGr+hBqaHFcf0xd7beQniGFgxnVezeJST7xXTGz7pDbMdpV3TaNP3lTdxWCW4kxHVLcxz"
    "3c8/ZVo73soX4piFM/dm8CB8km09PILs8ivHXVuz686YvD9rvFskQpjBw4w+2UKT7u7uI4Goom1OF7d3a9XNvmyy27SNmU1xuGg3"
    "63sKet8gDCiU8SyT2pUMjB5HBFeeukNGXHWGtYen7HCVJny3OrbZJxjHzio/RSkAknsxXTYfWR1kXS6Ea9XX2LNqInRP3NeSi9h0"
    "XMuchtpiMtxayEpSlJJUe4DtNdJaF6Iesr3Hal3RhiyRlAEGdnrCPBscfPFdU7J9iul9mVnZdSy1PvhQA/cVo+ae1LQPzE+PM9p7"
    "KtHeFZtXtMYzuUjf7j8h9fBTxYaH5zHuC57sPRF0NbmkG63WfOcA49ShDKc+Sj8albXRv2Xso3U26arxVJOfwrM2hbf9mOzR0xdR"
    "X5Lk3/ocJPXOj2gcB7zUGsvTP2NXe6ogvSbtbt84D0qLhHvIJxVP1/G5h0ge63Vl4AWUppKFvslo781s7z0V9n1xaUIUq4QlkcCS"
    "h1I9xAPxqitovRRvun4D9ztRausJpJWpUdJDiAO1SDxx7M129BuEK521i4W+S3JivoDjTzSspWk8iDTxXnhR0e1eI0z7SO3wNQ4f"
    "PVQVGCUszfYG6eY+mi8fb5p9yC8pK0YFRR9jdURiu3+lls1t1imxdV2iK2xFuS1NvtNpwlt8DOQOwKGTjvB7642nxyHyADz7BXpb"
    "JYa6mZVwaO4cjoR4rmIXS08zqebVvnyKj5aHbT6Lc47HU400teBn1Uk4p5yOtCwFJKSe8YqeabjE2SKABxBJx2+sakoqATvLHZZK"
    "Wtr/AFeMPGarIsqCsYqbaK0lFv7jypbq0NtBPqo5qJz293CtXcra6q9TeqYWUNvLyUJJCRk93KrN2TW0venDd4gN/iamo6NscpMg"
    "uAqGN4m6KhdLGbHLzIUK1to6Lp+YwmK4txt5vrAF808cYz21ItkFpbnawisLYSreJAChnjjhVga80RMv2orPboAbStUJTi1uHCUj"
    "rCOymtBaXmaQ2v2213AJLhfaUFt8UrSpXAjPvqyGRhzpY7D2SVzTsaFThhhc+8hB7bXst3te2eR7fbLbfWG0JdW6Yz26Mb3q7yT8"
    "CPKp50bYZRNuQIH+Zgf/AKqatCfom160iN266pWY7Ci+AhzcJVulI4j21CtgkcxrvdQUgD0UDP8A1ia5+XExU4VMwn222v3nL4LL"
    "pnPa2GJ+lzbw/VSHbxGH+R8DB43Brl9hyuU7fs61JeOtulusU6VEaUd95phSkpxz4gV1/tpSXdlraN7/AJxa5D9Ryt1svaaY2S2R"
    "PrDCVnu/SKqnh2MHDsKa8N3iXkeX6LVYS6qMLDb2b+f6qD7K22YGyu1tIitNlzfL3qD84esIO938ABx7K5I2otsN6ruTLCENtplO"
    "pShI4JAWcAV15vN2u8zLW2lKUtz3UpRnAAU6SP71c/7QNmWoHDetTrjR0QmZTzm6teHFo6wjeCccvbWxhEjDPM97rdJpfjc5fFZu"
    "HVbY6j94dMu9c6yLbJMdUkNL6sHG/g4z7a22zS2tXXavZocxvfiof9IfSeSm2gXCD4HdA99XjItCHtmbcBplO4qEAEgcCopzn25q"
    "rdlcNxjaJLdWkpWzBeBBHFJKkJP8au1FJ7Q3DqbLpYNofWaOpeBYsBt8AfFddRtRvp0Rd7645h2S4Le0c8t/KnCP2UqH7VV9MuoO"
    "SFU/eJyo+zOxQwcda+/IV4nCUj8TUMdlk9tT4dhzRvPA1J8Bl8lwpe5zWt5D4m62Eictaj61YS5Cs86wlyD3031xJreZAAE7YDxW"
    "xQ9lWKs3Y3oNeudeoMtnetFuKX5ZUPVcVnKGveRk/qg99Vdbo0mfcWIUNlb8l9xLTTSea1qOAB7TXdmzvR8XQGz6JZG91UtQ66Y8"
    "P0jqvnH2DgB4AVyO2GMfhtL0cR/ePyHUOJ+nX2LqNlMCGIVgfIP3bMz1ngFMd5CEBCeCQMAVF7fr/Tl12nXjQUGWXLxaIrUqWgD1"
    "UpcJASD2qGASOzeFavadtEt2zTZhdNWXBxP9GbIYaPN108EJHfxrgzo87R75C6TcjVF7ecefvbq3pJUfn5+ej7nEeKBXluF4BNWw"
    "STgZNGXbr+nf1L2OerZC4MJXohqmw23V2jbnpm7o3odxjqjukc0ZHBY8UnCh4ivN+5QrnpXVdz0pegUz7ZIXGe7lFJ4KHgoYUPAi"
    "vSZ18JwULCkKAUlX1kniD5Vyf0utCbht21O1s4IKLbdt3t/sHj8WyfsV0uwWLepVRpZD7Enk7h46dtli7TYWKyn6QD2m/BUIqVk8"
    "DSBKIPzq0rcwLbBCs0vr89te4ACy8y9UtkVII1xW26ClRqew24usdlV/sE1gSZVujrvduBJBDjCcuoBHHC2d8Ed6E91VO0+AoHNW"
    "Vslnto2n2ht0bzMh0xnU/WQ4lTah5LNYG09Ayqw6Ztsw0kdozC2dn5HUldFKzgR4HI+Srq36m08ylITp62LH1nErWT5qqd2DWmjw"
    "UiRpe2pPapkuNn4Kx8K5ibujjWGwo+p6o93Cs+PfXkEfnDXzliuxlLXNO8DftP1X0jR47LDa30Xc+lta6FbcQtIkwj3pWHMfgatq"
    "37UozTSTHlN3OIngrCvziB7+PnXm5A1TJbIw8fOrE0XfNSXm+x4FkTJkzV8W22MlXDmfADtJ4d9eR436MvUi6qpZywjW5yt134eS"
    "1zV02IOHrDb9/wBnzXovA1Db7xbEz7dIDrR4EclIPcodhpD1z3eIVx9tVDs+sOtrK8zO1CIVuKvVfjh8OmQjv3UZCT76m0mUCtW6"
    "o7ueGeeK8QxqsqIpjHvg9hB+CzJcLgZLaB2805j6FRLals/t+urc9MhIbj3pCSUq4BEr9VfcruV7j3ilIfRYuF1scmZfr41aZqmV"
    "riwENdcsr3SUh0g4QDjGBk8a6IXK9bnSosnNwj8eHWo4D7Qrfwb0kY5hsAgifex1IubcvvNX+ieItzgPu3Z9heYt6heiyFIwRjv7"
    "Kjrh9Y1P9ocf0TXN7h4ADE+Q0AO4OqAqv3h6xNfcGFVzp4GScwCudxGINcbJIWc08lw99YueNKScVvw1BWLey2DbhrMbdxWrbXWS"
    "hyt+lqrcVPG+y3LMjiONCsBpziONCt6OsyVxs2SgFChQr5pXOIUKFCnCSMc6Osu1WuferxHtVriOSpkhYbaZbGSon/659ldVbOth"
    "9h0rGZuOoGWLtecBR6xO8xHPchJ4KI+sfcBWFjm0NLg7A6Y3cdGjU/QdfhdYGO7R0uDxh0xu46NGp+g6/C65ysOzrW2pWg9ZtNz3"
    "2Fcn1I6ts/tKwD7q3WptAam0Ps4UdRxGY/plyZ6oNvpdJ3Wnc53eXzhXZXPA59gH8qpHpLPMr0DaWUPNqcbuWVoSsFSctLxkcxy7"
    "a4zDNtKrFMQipjG1rHHrJyz1vbUclxOF7a1eKYjFTGNrY3HrJyz1vbUclzHQpxLDy0hSWXFA9oSSKMx30pKlMuADmSg16jvDmvUr"
    "hNUYFDGe2nfR3tzeDTm7jOd04xRXASJTdGBQA40tbbjeOsbWjPLeSRT3Gia6TRgUpDTi0lSG1qA7QCaIAk4ApwQhuhQApxTDyE5W"
    "0tI7ykikgU4IOibVChg08I0k8o733D/Kgph9Cd5bLiRyyUEUt4c0NwmgKVinRGkf2Dv3DR+jv9rDv3DT7w5piQmgKUBRpSVKCUgk"
    "nkAKUpp1sZW2tIPapJFFcJrpOKOhRgUdk10WKUBRgUoCnTXSQKUBSgKOnAQkpOPCjwaPFKAoghukhNK3aUBSgKKyG6QE0oJpQFKx"
    "TobpITRgUoClBNFZMSkAUYTTgTRgU4CElICaVu0rFKCaKyC6QE0YTTgTSgmishumwilBFOBNGBRAJiUgIowmnAmlBNEAhumwmj3K"
    "dCaVu04CEuTQRSginAmlBFEAgLk2EUYRToTSgnwowEJcmgilBunQmlBNEAhLk0EUoI8KdCKUE04CEuTIQaUG6eCfClBFGAgLkyEC"
    "lBHhT4RRhFEAhLkhpv1+IzWyZSeFYraPWrPaTUsbbqtM7JZDYrITimkCnUitOBizJM06lRBoXN986fUlpR/NOb5A+qoAH4hNBKSS"
    "AASTyFbRqw3J5k9bG6llaSkqkkNgg+3ifKtF0bXRkE2PBRRuMbw8cFV8mQ83LbeaWUuoWFoXn5qhxB86s2eYt7tce5JQ36PcGhI6"
    "sJ+Y5nDifApWFe4iqyvUF+Dd5EVagVNLKN4clDsI8DzqWaLlmXp+ZalrO/HV6cwnP0ThDyf/AA1e41yEpPSEFdfCQWAhJnQJjzJj"
    "LvN0XF5ejrkqKCO4jNY/o6WWUtJA3U8AmrD03oO/aum+i2iIHFAbylKWEpSnOMknlxpOtNl2ptGsh+6x4xZ4EuMPBYTnhkjgQPHG"
    "KgIaDbirjCVWbjeTgpzTKGZaOsSx8x0brjSkhaHB3KSeCvf7q2TmELwQmrT2H/5P5G0aFE14GlQ3Qvq0LyEuOBOUoJ/W48O3GO2g"
    "dYC5Vhi56uuk40neXCdTBkZ/zd0nqVHuSs8UexWR4itZC0DquepwMWaatLatxa0tHdSruKjhPxr0R2wRdhV5tUWx6e07bBKKt1yZ"
    "bYoZcYR2rChjG7zO96vDBriNq4oDyU+lekMMuKQ04lOEqb3yMp/VON4Dsyaperxv9ott1KzdwGq00PZNeXSPSZFvintEia2CP2UF"
    "ZqxNnfRzla01tb9OxrnDcekuDfXHjOupaaGCtxSl7oASnPHB44HbW7sMREt1KEJJHacV33sD2Wt6D0Z8qXCKG75c0JW/vD1mGuaG"
    "fA/SV4nH0RRSSMp27zWi/DIH43TBm/qVXth6Cexi2JSqfJ1Lc1D6LsxLCD7mkA/GrHs/Ro2F2MoVD2a2V9aeS5yFy1Hx/OqVVskg"
    "U2txKUlRIAAySTgCqLq6oeLF5t2oxBGMw0KutcXTRexzZpO1LD0/aYPUJDcSLEitM9e+rg22N1IPPiT2JBNeeuoNVXzUV5lXK93W"
    "RNkynVPOlTigkqUcnCc4A7AO4CrI6RO13/KPtBMS0SCvTtpKmYZT82SvkuR7DjdT+qM/SqjXHlFzGa1KOAtbvO1Kje4LdQ0tLWN1"
    "CUnwFda9F7Zf652iXhjLbe81a0LHzlfNW+PZxQk9+8ewVzpsd0JP2ibSoOnIwcbYUS9MkoGfR46SN9ftOQlP6yhXouy5Y9N2SNbm"
    "nodugxGUsstuPJbS2hIwBxI7BQVrz/CbqUUfMrZrUBWMteVYCSSeQHbUEv8Atr2T6fSo3baPpuOU80CalavJOaofbJ0xtnUbZrc7"
    "Vs81DKul/mp9FafhRVhMVCuC3QtWBvBOQnxIPZVRlM/iLdqIvHBV/wBKLawnWu0BOmLNJC7FYXFt9YhWUyZXzXHPEJ4oT+2e2uen"
    "HVFWSSajsjVo3cRrQ/ujgDJeCK1UjVs/e/N/J8f2KLhrdZPFAwNB0UVic1fGx3QT+0fabCsAK24Kf6TcZCeBZjJI3sH6yiQhPirw"
    "r0MSGIsFmHBiIjRY7aWWWGh6rSEjCUjHYAAK8odIbetoeg7TPgaV1C3C9PWlch9mChTqwkEJSFK5JGScd5JrDu22farf98XDW2p5"
    "KV80CWWUn9lGKry1DJXbxOQ0tn8EQBC9TLnfrNAClXG9W+GBzMiShvHma5M6UW3SwPRI2z3Tl+jTo7u7Kur8JzrUrAOW4+U8OY31"
    "DwSO+uOXpN6mqK5DLj6jzVIcW4T5msUqucU7/orQSOzqhii9aEdi1p8Plkntfip7bNRsTrvFhxEPNuPPIbTIcTuJaKlABZPMAZz7"
    "q2W0K6P3DajqCXKgmDIXPdD0c80OBW6snxKgVHxUajOm5zFxZcJjpQ60BvpB4EHhkVLdpBFxbsusUAFd0jejzTnP9MjBLbij4rbL"
    "LntUqunwur9gSXvdU6xm/Hu20N1D1PeNMOOE9tM9aD2iklYPbWhJUX4rNbHZBSzmr06I+sfyX6UmnUuu7ke5ly2O5PD84nKf3kpq"
    "hVHxrYacvb2n9WWy+RyQ9b5TUtBHehYV/A1j1RD2ljtDkpi07t26r2v9JPI8xwpaJI6xIKuBIBqORLwxc7bFucZYUxMYblNqHala"
    "QofjT4ldxGa4n1c8VpNlBFwuFtrmyu77SulDbdDWRotPC4yRKlFOURI3BS3leAA4DtUUjtrufSmnrJorRdt0rpuOmNa7cyGGG+ai"
    "BzUo9qlHKie0k1pbXpq12bWuo9Ux1F24X15C3XCMdU0hACWk+G9vKUe0kd1bxL/ID4CtLEag1bgeAA8bAFV6WPoG7vWfC62rs1qO"
    "wt+Q6ltptJWtxRwlKQMknwrg3pKbbk6rvsi2wJJZslu3k5J+eQeJPecge/A7KsvpK7X1W2IdD6fmkSFjMx1pXHP1Qe4HzV9nj55a"
    "z1Cq5T1W+M5mM0v11A5Dix+IHxPGrtFCzDofXJRd590fP74dqgmc6qk6BnujX7+8+xam83d++XdUlzKWxwbQfop/me2u7/8A0eOk"
    "QxbNYa8daIK1M2eMsjsA653Hm2PdXAkZALgKs4HE+yvWjo1aY/IPos6StjzXVTJ0dV3lDt35B30g+xG4Ky5S+Rpc43LlfNo91jdA"
    "r2D476g22DUqNPbJbjLLgSpeEJz244/ju1uxO8a5k6Xeuk2+12nT6XsZQqU8M9nPj7gmjwyjDqpm9oDc92agq5SIXBupy8VzZsw0"
    "Sjbd0xoWn7iFuWeCDIuJHbHa9dac9m+tSUe816lRyxGitx4zTbDLaQhtpsbqUJAwEgDkABjFcA/+j56iVqnaNfpBBm+ixW0k8whx"
    "5alfEJ8q7nTLGcZNR18rquUycMz4n6WR07BC3c5fRbeTPZiQnpchwIZZbU44ruSBk15m9JrbvfNX6idjm5yo9oStSIlvZXupUkcN"
    "5Q7faa9CNVR5d30HerZbkFcuRCdQygHitWMhI8TivH/aazMd2nXCK804j0TcYCFDBThIJyOw5JqzQsEMD5WC77gDqvc38kEpMkrW"
    "E+za/ao5+UU8v9Y2hoEHIynNekHQL1Nqu/7JNQm+THnbXCntxoCFqKghZb33AkniE4KOHeTXnNarDNuVzjwIUN6TJfWG2mGUFbji"
    "jwCUpHFRPcK9Y+jls/nbKujnZNL3dhMe8OLduFwZSoK6t11WQgkc1JQEJPiDUVS6fot2R197gfipWiPeu0aK6uu8aq7pBaoTp7Yf"
    "cnOt3FyR1KSDxHf+IqeCQe+uQenLrc2/SkXTjLuHFMdaoA8crOB8CPKo8MgAqGvdo27j3ZoKt5MRa3U5eK2HQa0Ew9YtQbZ7q0Fz"
    "7zMdhW1TgyWoyCN9Se4rVhOe5HjXYvWnwNUd0XHIrfRA0GiDu7iYBC8f2m+SrPjk1cAf71YqrVB8krnP1U0JDWABanX2mbhrPRb+"
    "n7dqaVp8yDh2XFZS64UdqRvEAZ765nmdAfTFwfU7N2o6oXvHJS3GYQP/ADqWdIzbzr3YjcrZcbbpSBddMTmtw3F3fHo8kHi24RwG"
    "8MFOcZwR2VRw6fupl8VafsbY+2o1dpoakxbkUgDdbXt4qGR8YdvOYSey6t7RHQk0lobXln1Tb9oOqX37ZLbloZeQxuOFBzunAyAe"
    "IOOwmupOuxyArz+PT8vyRhdmtOfDP8q3B6XO2Wfoibq60bNXnLFCQHJN1MFfo7aScb2+UgEZI5Zx208uHzSW6SVpt/1Jm1LQfZYf"
    "Bds3y4twdMXCa8vdbZjrcUodmBXOPRA0fbjZ9TbUlspMi83WVGt6lfooqHlE7vdvK5+CRXMGsOmvr/Veirrp6R8lRmJkdTRVFaKX"
    "PcRXXvRGnxXOiBpaMwtK3IheZfHaFlZV8QqnMRp6V7GOBLiL2PDh45oS7pJmuIsBz++xX+Xh2Hyqq+kHtLXs22LTrtFdDU2TmOw6"
    "o4DXDKl+4VYfX1QHTB2faj2jdHpTWk4js+42ySJS4LA3nX2OTm4n6ShgHdHEgHHHhVOiYxkzXSDIZ94GQ7zZTzlzmFrNT9nyXmVq"
    "PV9yvl5fmdctHWKKitSt5xfio/wHKsCBeLpGloeTIccCTkoXxyKyDZJDEtcaQ0pp5Kt1TbiShST3FJwQavPYd0ZNY7UNTRJEy2TL"
    "VpdDiVzLtKZLaVNg5KGd4DrFqHAY4DOSeGDtFs9+nlkI67/fgobxNb0bG3XfPRgbuMTotabTc1LKl9ctnf5houHc92Kt3rx31qIb"
    "EK12uLa7bHEeFEaSww0OAQhIwBRvzWo8ZyRIeQyy0krW4tWEoSOJJPdWLUn1id8oFt4k+JU1O0xRNY45gKl+lpcIadixjyFJ3xJY"
    "cQD2EuFI+AXXAq3oxuAKSO38KvHpZbUmL67b7NDdP5+QZYRnilhtJba3h3qUpxXnXMjUxRcC97jXpWAy+o0raZ4zBueq9slyVXH6"
    "5M6dumg67ZX8VJrh6MuG2VAEBwfgalmn1wm7ZFSkhKd0cz41WTspa0hJWcc8VvbPLUICU7xO6SOJ5V1VHWMdMcuCya6gc6ANvxVn"
    "6XfgNekIWUEmU7vDv9f+VZezibFaut2baSEAKGPABaqp6ZdpcS6veivra3iCdw4zkVKdndyW1OlqUrO82nn9qrTalkzzANfosLEM"
    "Gc2mll3r71viug2bo0NZxXVrSQm2lI9vXk1r71dWHNt1ieQQMIjp8nTVVas1ZKtN4t8mGUglhaTnt9fNYemtTTLztFts2W6VuekN"
    "JGOASAoYAFQerxsktfOxHisClwOZsRqSfZ3Su4bDekIlr9ccUHtqtdi14SbzdEhXARQcf9ammLbqNuJPT6Q4EJcyhJPLOCeNQbYn"
    "d9293b1v9EH/AIqa56PC9ymqQRqG+RKpUsr3wmQ/y8/HL5K69rd5QNnLaSRgz2v7i62egL0j/JlaQFfo1/31VVm127FWzps73Ke1"
    "/cXWVoK9/wDs1tWDkBC+R/1iqquwwHDGttnv/IqV1W9rBV3zPs+d1m6mu7TO1OSgr9VyU04feEE0/tHvbTugL+N8etHc4ftCq51h"
    "Oec13IlN9haUDjPJKf5VCtW7UYd201PtyetTJfBbUkowB63HjnwrcjwsWgl/pA+Sr0tHPUStdELhxBPVc/7qTRrnHVpVlKiDhCB7"
    "PVqI6NXEcv8AelMhIdIcyRzP54VHrrdn7dptlxh9xsqbTxB5+rWl2UXpQ15MjPOqIkwnVDeOcqStKyfbjNbE8sdO8R8XfoughwZ7"
    "aKomacvoc1euqVkadsKAeAZc/FFQ5xzjzqTXSQi46MiOtkFUJ8tOY7AtIx8Wz51EXF+tV7D2Wj3TqCfiSsqmbdoBRrc40SFFSqxy"
    "v1sZqUaF0pP1trWBpy2ZDslfru4yGWxxW4fYPiQKuTysp4nSyGzQLk9QWhHC6RwYwXJyCvDo1aDEiW/tBurGY8QmPbkqHBbvJbg9"
    "g9UHvKu6uinZalLKlECtfCgW/T2noOnbO2huFBaDLYB54HEnvJPbVN9I/bI5sl2W+kWp1sahuTgYtySgL3MYK3CDwIA4ce014BiV"
    "VLjVe6bnk0cmjT6nrXtGEYezDKRsI11PWVLdqWyjTW1uHBianud8Zjwllxpi3SUNNqUfpLSpCt4++q6Y6KOgrfOjTbXqbUkR6M4l"
    "1tSksOYI/ZHAjIPtrnu19M/aW1u/KUeNJHaUxGwT+FSBvpuX1KcSNMsOeJax+C63Kahxikj6KCSzeQ08wpJBSTu3pBmPvgu0bag2"
    "vTMC0qmuzlxGuq9JeQEKWkH1cgEjgOFYGobVbdWaTuelr2nNuukZcR844oChwWPFKt1Q8U1zfsy6V511tHg6euNgi26G+4lD0wLX"
    "vNbx3UkJJ4jewDx4ZrpN7rGpC2nBhSFFKh4isOejlppAZMnHO/Xfhbr8Ffjcx7d1umi82rxaLppPV9z0tem+rn22SuK8OwqScBQ8"
    "FDCh4EU2l810F0tNEBqfatpcBHB/dtd03R+kSkmO6ftJCmye9Ce+uc2V7yQa9swHExXUjJTroe0a/p1Lz7FaH1eYt4LYNu8anWzm"
    "UYmuLdMPKO715J7kJUv/AA1CoMRb7gAFTaNGNi2fal1E8N30W1SENE9rjiC0jHvcPlUuMV0cNJLvnUEeOSbCcPkmqGlo4/DNcuoc"
    "UsBR5kZPvrJa3zyFbCzaeuF1uDcK3wpEp9eAhlhouLV7EpBNXlpjot7UbtGblS7A3Zoyv0t2fTH/AHeKvhXhFfjlHhzd6qlaztIC"
    "9mp6R5AvkqOjJeBHA1YWg9aXTSF0VLtxSlbjZZdChkLQSCQe0cQOVXva+iMUpT8ra/szJ7UxIrr5HvOBUpidFDRjYHX64uTx7ept"
    "qEj95decY76Qdm6qJ9PNMHA6ix+YW3Swup3B4JBHUfoo1pjbXJT1aUXZyCo84009Ywr2KPL34qzYG1eA+lKL1FVEWRwfY/ONq8e8"
    "CsBPRf0GGsflVffb6Kz/ADpyN0cLJbji17RLsw0TksP25txs+4LGPdivEcUpNmqol9NOGnrNvP63XUx4tSS5VTM/6g0g99hYqYxr"
    "pDuUcSLfMZktH6TSs49o5isuA8VXWMnP6VP4iok1sQVBfEi17QGWXhxyqE43+CjUpt2k9VQUgm8WK5rRxQsPqYXnHDO8nBrkp8Kj"
    "H/00rX9Vxf4p5pKMsPRS+II+IAXn3tPlpe2p6lUjBBusoj/vVVAHQSo10TqTox7ZTcpdxd0m7PL7y3lLt8lqTkqUVfRVnt7qq++7"
    "NtVaecLd7sFytyh2S4y2vioYr7h2erKU0scUUrXWAGRB0C5OqpXVDj0ZB7DdQDdoxW2kWp5o+sgisBcdSOzjXXR56LCmo5Iz7QSE"
    "mn0GmQkg8QacQSK06d1lXAssxvmKFIRnhQrZjfkp26KE0KFCvBFioUoCk1uNMWg3/WlqsoziZLbYVj6qlAH4ZoJJGxMdI7QC/go5"
    "ZGxMdI7QC57l0rsF2fs2DSSNVXBgG6XNvea3hxYjnkB3FfM+GB31bkmTHhw3Zct9thhlBccdcOEoSBkknuApbbbTLSWWEBDSEhCE"
    "jklIGAPICqR6R+qXoGmrfpaI6UG4lT8ndPNpBASn2FXE/ZrwCMT7RYqA45vPg0fQeJXz1GJ9o8WAec5D/i0Z+Q05ntUH2j7c7zqC"
    "Y9a9KyX7XZ0ko65s7j8od5VzQk9iRx7z2VXTSluaAuDiypazc45KiclR6p7t7a0lTrZ7ZjqGRBs27lMnUEJKx+oG3lK/dBr2dtDS"
    "YRSWhaGtbYnmbHUniV7XFh9LhVKGU7d1osTzNjqTxKti4au2hbG9mWnoky16TciKbDEdtK3lPH1esUpY4DPrccdpqWbHNp1/2k3C"
    "6Iu1ntsWHDbbIejJXxWpWN07xIPAE1ibWdszmh9as2GHp+3XP+jJkOKllX5srJwkAfqgGq4uvSP1PMsci32ywWi0qfQpBkMb6lIB"
    "GCUg4AVjtIOK8/iwipxWh6QUbRJJn0m9a1ze+7rp9VzzKGatp94U4Dn5717am97KO2jTLW0rpDzoUFhLFreuD0l8spwlqMlZzjHA"
    "b3ADxVXWV5agSNC3u1wUs7jEF+IWm8YaIYOEeGAU8PEVXWxHSsTQ+zA6ivL8WDPvAS51sxYQlprB6pBJI58VkduR3VKtA2Ju16Wv"
    "UU6si6ldnS35T0tjdwlbqMFJwpXdn2Vn7TYi2qntG/2ILNbkfaP5jfTKwGZzytxVTGKsTS2a72Y7Aa5nib6cFybsusn5QbW9O21a"
    "CtpUtDroxn1EeurPuT8a6U6QOlhqHZQ7dGGQqXaHPS07o4ls+q6PIhX7NVj0arGJG0y6XRaRuW+IWUqPYt1e7/dSqrA2Za9Y1frz"
    "XGl7gsOx5Mp6REQs5Cmf6pxA9wSr3mt7aapn/FfW6fMUrWk/3HMd7depaeLzS+u9PFpCAT3nPyWj0uBo3oW3K7EBEm5NvOIUeZLy"
    "gyj90E++oTsA0KNSa/8Alyaxv26zlLgChlLj5/q0+OMbx9g76nm3lCLLsw0roGzIcc659DLTSfnLSykJSPaVLHvqa2nS8LRGxlvR"
    "zepLfY7lKYV1s+QtIJeXgOrSCoZwDujjwwKqHFTFhsszDaSrkdY55MGROWeQuMs88tFXNaWUj3tNnTuNupul+5Yu3BUa5dHu5zYj"
    "iH2SuO826jiFDrQMg+81W3Rs07Afn3zVVyjNOJgIQwwt1IUG1EFa1DPaEpAz41Ymq7NHt/RNnWWNdGbo1CtiUImM43XQ26DkYJHh"
    "zPKtHs/tFztnRIuDllhPSrpdWpDzTLIytW+eqTgduEgmqtFUCHApqSN9t+bcBOWR3czyyBvfmq9PKGYdJAx3vSboOmRt8hmohJ6T"
    "GqPTHfQ7DZRH3z1QWHCrdzwyQocceFY6NputNrGoLNpNu12RpXp7cxKfziULLQKwHDknc7TgZ5VBP8l20Qf/AIKvWP8A5Y1ZfR70"
    "ncYG1i7PXmC9Ck2yGG1NPo3VIW8QBkdnqBR9hrra+jwTD6OWrpGML2NuLG5voDrzIW1UwYfTQPmha0uaMs756DjzUi1RtR2r6Xvr"
    "1ulaPs80tth1ciDGkuMgEb2N/gOA591Qq4dIzVlwtEqB8jWZkSGVsl1pLm8gKSRkZVjPGpPq7VG3W4zb3abbpacmzSFvRmSm3euW"
    "CSkELzzKeOfGqbOz/WDF9tlom6fmwZNyeDEVMlooC1cM48ADk+FQYHhWGPiDq2KIPAB9l99BckjhblmoqCjpHMBnYwO6jfhc3HBW"
    "d0eNGNP3OVrq6ISmHbgpqKpz5vWbvrucexCe3vV4VNOka21K2RW+ayUrbTcGlpWnkUrbXg+/hUivembPbtkSNnUHVlvsAXGDK5Eh"
    "SN91sk9YoJKk/POcnuyK0u2qIgdG9ptqU3LRGchbshsgpcCfU3hgngedc0zE/wAQx2nry45yBrRY5M0Bva2ZJyByKyRV+s4hHUE6"
    "usB1cPG5XKdGBRdtK7a9uC7sowKUBRUqiCEoUYFHQp0JRgUYFClUQQlGBR0KPFEmRgUYFGOVAc6cIUYFKAoDnSgKIIUAKOjAo8UQ"
    "QlAClAUBSgKIICgBR4owKUBToSiApQFHilAUQQlEBSgKMClAUYQlFilAUMUoCnQlAClgUAKViiCBEBSgmjApQFGEKATSgKMClAUQ"
    "QognwpQTR4pQFEEBRBNKCaUBSgKIIEkJpQTSgKUBRBCUbafWrMaFYyBxrNYQVqCQMk9lTxqvKn2W1OKCUgknkBUgh2NAAcnuFHb1"
    "SOKj7ewUiE2iEhO6nedPBS/q+ymZtzTHkKDIKnt0AqWfVT7BVqN75DusyVN7bZalb1qSIKlIgQm4yEjjION4nuCjxPurUXWckKS7"
    "JekLUoEbqTwJzzJNaWRKeeQHnXlLUk54nl7Kyb0oLhodByArPuIrWp4RGd7iqjmFz2hxyWhvbcWWhM9LG6sfmljORwGUn24yPdWo"
    "stxFm1PGnLb3mULy6n6zZG64n3oJ8q3AW2tp6OvADqMJJPAKHFJ8+HvqMTypKy2hKt8HnjAT/OsXFog1xeOK6GhJHscleWmdpl32"
    "c3SW0w23KjLKQXW07xKU53VgfSSpKs8PCsbWm2hGp4bpXMXPmqbW0xERGUhtBUkp3nFK+iMk7o51UbFr1A1p2Ldbc8JEV9bjKm+f"
    "VOIIykg96VJUMdh8KwXGdUPEhKC3nuATXPvedbZrdjW/U4sNJyd4pSAVY5mtfMuMVMdTUiQ2hJ5grGa079hvLiN+dO3E963Dj41q"
    "3rVbmT+fujBI/Xz+FQPlcBp4qywBbqbq+VIgrt0zV94lQVDdVFVKWpCh3K+sPAmsa3LfvlyZh2uO6GEkb6zyCf8A+uHvrShNibOV"
    "zwo9zUYq+KjWQm+RGWuqiO3dSR9FDoZT5JqsJc8yFYtdd4dFnZmLzqFesr9FS1YrQsJZMj1USZIwQOPApb4KP6xSOw11nedqmzXT"
    "qSL1r7TkIjml64NhXkDmvGFWob/Kt6Le0q6qhoz1cZye8ttOTk4TkDiSSaZbh39xWWrZHbJ+l1AJ81ZpnsErrm57P1SDt0L1avnT"
    "C2A2Z1TX5bfKbifo2uI7Iz7CABVHbaOmxYtR7Np+mtmlkvvpc/8Ao7864NpiIRHP9YEcSd5Q9XOOAJ8K4kasWqXxuuS3mk9yFbg+"
    "FZTWgZb6t6TKUo9uSTViOjzBYw9/2fgo3S8ys+Xra8FO6WrNFTyAU8VkD2A1qndVSlg9ZqMtn6kOL/E1u4uzqIni5vKNbhjQlvbA"
    "/o2fbWrHR1L+Hx+VlVdUMGp+/NRazbS9W6fRLa0/qfUscTAlL5jyOoLoTndBIycDJOK10+9alvjxdmC5TVqOSqZNdez7cmrOY0vD"
    "ZHqRmx+zWSm0tN8m0irIwucizn5ffO6j9ajvkFUTNn1A8R1URhjxS0M+ZrN/JO+vJHpE5wDuCsDyFWkqKlI4JFMuISkchTjCQPeJ"
    "PeiFVyVbI0OkneeeWo1mNaPhtkbyc1MnAM8qx14GaduHRM0ai9YJ4rRt2G3s/NYTnxFPi3R0j1W0j3VnKPHNNqUAOJqUQtbwT75W"
    "EqMhPAJppyI2tJCkD3isxSkUyVDPCmcAnDlF4yUWTWTW8QiNLBZcPdvcj7jun3VYUJhV70LftMqQTJbb+VoQ7evjpPWoH22C57S2"
    "moPqOCqTby6hJK2zkYqVaauFwjLtGpoiN99pSXik8luNnC0nwUOfgs1Wp5BG58XA5j77VMDexKrsK9bnkdhpwEmpRrDSqbNrqdAt"
    "yVKgKUmRCVz3ozqQ40c+CVBJ8UmtYiyyyODKvKtFj94XuqMpDSQtSQaQB6+COB4H2VvDY5eP6lXlTK7LLT+jPlUExtxTNdfQL0y6"
    "PGpzqforaMuK3Ct+NGXbHznjvsLKOP7ODVmh89prirou7bbDoPZ9ctA6lakJfXPVcYKwQELCmwHGwexWU72O0ZxxGKtyZ0pdHRFq"
    "S3Z5cjHcoD+NczPXQQyFkl79hOvWBZXYKOV7LtGXaFfgfJPA1BNrO0hrQWjXFMKzdZSSmOgHi2Dkb/t5gewnsqq1dLfTQPqaUnDx"
    "Lyf+KqT2tbU49+iSNYyrm08CerYgqUA51hHBG6DwTgDiOASnv52qKemlku82AzzBCjqIZWM0z6lUe0/WMtUt9C5KnLnN9d1wH+qQ"
    "eHDuJHAdwGaqRCN4inpsyTc7o/OmOdY+8srWrx8O4dgFLabxgkUp6h1bN0jtOA5BHBCKePdGvFSvZvpF/Wu1HT2k4ySV3S4MxDjs"
    "SpQ3z7khRr13fUyzIMaIkIjMAMMpTyCEAJSB7hXlrsA17Ztmu3W06rvMRDzUdt5ppx0kIjuuIKEuqxx3U5Occs57K6xuHSsjwJKm"
    "FaagrI4b6bikpPiDvcRSe5rDnohDHPNwul23FuLS2nmo7o99ef8A0v8AU5uO028Jbcy0yEQmsHz+FXDH6WqVPAiz2iOByW5OSceP"
    "zq5M2632BeNVsuW+5RJokqcmumO4HNxSjgIUR2jj7sGnirYgyTdPtWsO82SfSv3mbwyv8FIOibtah7LduKTe3y1Y70x8nTXOxrKt"
    "5tw+xX416eNyEusNvsPodZdSFtutnKXEnkpJ7Qa8TBvIIUk4I4gjsq+9k3Sh11oGO1aXbyXrajgIsxHXM+76SD7OHgKhhLLbrzY+"
    "SOVrt7eaLhengeUCCScg8DnFQ3V2yLZXtAu5u2rtBWe5XFQAXO3VsPuY5b621JKvfmqKs/TKtU+OgP6YYW4RxXFmgpJ9hORW2mdK"
    "iEIanI1qhMqxw9KkAfirHwqtPWQQn2ie4H5KaKklk90eYV36U2fbOdnbbszSWkLFYVobJcmstAOpQBxJeWSoDHPiKlCJaXWG3mVh"
    "bTiA4haeIUkjIIPcQQa81Nr3SNv+sELtsjUSTbd8FdstyyW3gDndWsYGDyPtq0h027i602puNptpotp3GwVILad0AIIxwwAB7qAV"
    "UThvf7pGmeDu3C7bS8pbgQDxUQPOvM7ph6uOoNs09tt7eZbkllAz9FsY/E/CrYb6Z09awpc3T7QHZlR+IRXI2028wr5tClzLfcEz"
    "oyjvpeQFAFSzvqAyM8Crdz4VPFWx9HI1nvEAd18/go30rw9hOl/lkurOhd0gLTp6xubM9XzUxoSnust8xxWEMOK5oX3JV2HsI9ld"
    "3ofDjKHmyFtrGUuJIUlQ7wRwNeHcGfKtk5EuIvccT3jIUO0Edoq/NnXSg1hpCOiHG1DMt7CeHo7qTJjH2JPFPxp2yRSt9s2ePA/Q"
    "8+aYxvY7LMfBeostiJcba/brjEjTYUhO49FlNJdadT3KQoEKHtFVTP6MPR9uU1Up/ZbZ23FHJEVx9hH3ELAHuFUVZumpIUygT2rB"
    "OXjiW3epJ9xxW3f6aMcM5RabOwT9JcxJH41SlnijOfkrEcEjhkr/ANPbGNj+k3Uvaf2aaZhvp+a+qGl9wexTu8RUk1YzAuWg7taL"
    "3cWYVvmQnYqnZCghDYUggHjw4HHKuJdTdM29ORVtwb5aYe8OBhtl1Y8k4+Nc9a123ak1bMUZV8u9z3j82S6UN+5APGgZWNuHNBuO"
    "J+yifSm1nuHdmoPraAzatZSrchLaXGD1b3VY3CsE5KccMEYPDhxrozopdIRrZxLcsF+Dr1illKZAQcqjrHBLyR2jGAfZVCw9Ga31"
    "m65d4enLnOSshBdhwnHEDdAGMpSRkADtzWzj7H9rMWWiVbtEam6xPzVN2x8/4KsfisTZXvNt12o7/iFF6m4sa3O44r15tF4tt/tD"
    "V1sk+PPhup3kPR1hQI8ccvfWZ1xBBCsEcQRzFeU9r2nbRtlNyTbbvHv2l5oSlwthCmd5J5KLLmOBweIq0bP01NVRWUok3iBNwOcm"
    "KttR9pGRQmpi1bmEYpjoTY9a9AXGoT8oSpMKG/ITyeejtrWP2iM/Gspcx53ALildw51wTJ6b2pCziO9YGT9YoWs+WKgWpOl7ry7M"
    "uM/lZIQ2r6Fuj9V7t5WKBtQwn3beH1R+rEauHmvQ/U+udL6Pgrl6jvUWElIz1a1guK8Akcfwrk7bF0pIkuA7HiIXEtX6CHnEieoc"
    "ir6qBzyeA7MnFcfXjahfLpLXISpxUhR/zqW6X3PaM+qPKoqtyZcJq5Ux9195w5U46oqUr3mtmgqY4Xb7G7z+HIdfWeV8u1UKun6V"
    "u5vWbx5nq6vvRSC66guepdRSL1dX+tkyFZOBhKAOCUJHYkDgBT7BO6K18OKQAcZrcsw3lp9VBroKWQgbzzms6VrQAyMZBEFVksS1"
    "sJITxB4043apKvoHyoO2uQ0nKkkVpR1wabtOaqup3OGYWM88t94rOATW90zchAmrLhIQtO7kcccc1ogysr3cVNtHaMnagu0eFDjO"
    "vPPLCEIbSVKUTyAHaaMYs2kf07joo30JqWGEDVYmqbgi5OxeoUVdUhSScHtOaZ07Odtl3jywBvNOBYz3g5rqy09Du/SoiHblcbdb"
    "1qGeqeWVrT7QgEDzrT6x6KuodNWZ+6R1xLjGYSVuKhrJUhI7SkgHHiM4qgzbzDpazKYb3K6R2dmZTdDbJVDrLXpvUKNFjMmMELK1"
    "lKyd4kYx7KkexqWoXa4qKucQdv8ArE1V14tTkKapsg+qcVONlMhLN4ltKVhTkbCR9YhaSce6uzp6sVIIboVw+L4ZHQ4c+GNtrfVW"
    "BtXnb2zrG/j+mtHn+quqdsWqpkOaxEE59EcvoK2w6Qg+sM5GcVYO1KUn8h0sqcwtUpCkpPMgJVk/EVQTr6kPZB7amfP6q0AKHZig"
    "bUUJa8cSumb/AHRgmRcJag239Yq592O+ucbtLSbs+42o7qnFKHHvJpS9QS1xEsLfWpKRhIUokD2VopL5cWVE86r1lewxtZGtzAcB"
    "NBvb7r3WwuF9efiJYUs7qRgDNam0X5di1RDuzYUeocypI+kg8FJ96Saw31qIrWvk5rm66vlc4PvmF18FDFuGMjI5HvXS2l9WQot1"
    "cjT3+stFyaDa3k8d0HBQ6PYcHzFbi6W1+BLLTm6oEBSHEHeQ4k8lJPaDXNunNVi3NC23LeXCzltxIypgk8eHak8yOzmO0G7NK60E"
    "a0Nwp7aLvZlZ6lTbnrsE8y2vs8Unyrt8Kx2HEB0kZs/8zePaPvlexC8/xnAJaSTfjF/n2dfMfZzHVFKjk1sNNbStWbOLy9eNL7qn"
    "HWepcTwCt3O8MEgjnzB51mJs0O9MmRp65MywecZ0hp9PgUngfcfdWnmWS4RVFMiG8j7SDW3L6vXROgeQQdQfoVQpJzTSNkIsRzyU"
    "yY6ZOvGyRcLMVq/VZa/8qp/aNrvVO2DX5v1861EdlPVRIq1AhhvmRwAGSfDurbuwGio7zac+Ipr0JKOKUAVj0uy1JTS9LGLdy6uT"
    "aaSVm5ZRxuzMpbAKBmm3LMwRkoFSRTOOysdbXhXQ+rx2tZZja15N7rT2VbOnNURLruL6ptW68G/nFs8FY8RzHiK64tvSu0E/bI6L"
    "xKV6Y20htx1DqR1pSMb5CsYJwMiuVHowWCCM1qZFiYeUSWx5VzmM7PR11iBYhb2G4z0Hv5rqLav0iNnt92MXvT8NsXGVdI5jsMFx"
    "Ki24FBSHSE53dxQCgSRyxxzXMtseLyUkjBrDZ040leUo8hW1YNstaCufPYYQnsKsq9yRxJqDDsMbg8T3PfZpzzOSkr6xuJPayFlz"
    "1KfaQg+lTW28JJJ7a6EgbCjr3TCEalmu2PRyC2651eEybnuneKhn+qazgBRBJAyAMg1VnR1hRNa6tVd5MFSdP251LSG3k+vcpB4h"
    "JHY0ngSPpEpB4ZFdG7SNYSpt0On4rmGI5AfKOS3Pq+xP4+wV82ek/wBKbWVUlHh7rlmX9x+g+wV6jsrsxPusYRYuFyeQ6uv7CwoE"
    "jRegrf8AIezLTcC0sJ9VUxLW886e8rVlSj4qJ9grFM6ZOkddLkuvLPNTiio1pIyTkFXOttHHKvlfE8QqK2R0tQ8uJXqkWHQUbN2J"
    "ufPie9bqGrhxNbhp1KU86wbTZrncGVuQoT76EcFKbQSBWeuzXZkevAlJ9rSv5VhyYfUPaJBG7dPGxt4rJqJIi8tLhftTnpIPImiU"
    "6ojn8a17wkMZ6xtaMd6SKsrZ/Mt920O06I0dTrTrjD3qAkqSrmfaCK2dl9kn47VOpuk6MgXzF75gW4c1m183qcPThu8LgKvVvqSe"
    "dYq5pHbU72rIjWvZtLvUWCwHIjjS1FCAk7hWEq4j7QPuqo25xkMpcTyUM1LtHslNgNQIJXBwIuCBZXcJcK+Dp2tsL278j81v03Jb"
    "at5CylQ7QcGs5OqJxjKjSXhLYUMKZlJDqFDuIVmokp5QplUojtrKpjNTnegeWnqJHwWm7Do5PeaCsTVuyfZNrlpapmnU6fnr4ifZ"
    "AGxn9Zk+ooewA+Ncw7UejvqjQ0V29QXGr9p9PE3KCk5ZHZ1zZ9Zv28U+NdT+mkdtZcG+vQZO+2vKTwWhXFKweBBB4EEcMGvUtlPS"
    "rjeCyNbUu6aLiHa26j9clWnwZzm+wb9Rz89R8OpecD8UtqIKeVMBvB5V1Z0gNi1nhWA7S9Cw0xrS46GrnbWx6sF1XzXG+5pR4bv0"
    "VcBwPDmB5koWRivs3ZvFaXHKKOvo3XY7xHUesLiquk3CSBbq5JhA40KdSnjQrrWRZKiAoFW0gOadTExdIt0cf3j60Z9tCMdnBSCc"
    "++tXQr57ewPFifDJYL2B4sT4ZLfddoz/AKBfv97Z/wD2qmWypzSqtsunhEh3hD/pY6tT8lpSArdVjIDYJ86q+tzpW7/IGt7Tes8I"
    "ctp5WPqhQ3vhms+voelpZY2E3LSBmeIWbiFD0tLLGwm5aQMzxC71GMDnXNnSDcsidpUIXaLdXFfJyOrMZ9tCMdYvPBSCc58e6ukk"
    "LbdbS4ysLbWApChyKTxB8sVRvSQ0u9N0/btVRWyv0AqjScDk2s5So+AVkftCvF9jZmRYrGJDbeuOWZGXicu9eJbGTMixaMSG29cc"
    "syMvE5d6obrdG/8AQL//AL2x/wDtVcWwrTlq1I5dHrBc73Y5VteYkIkkx5CiVIdbwAW8DgpXYaoGrp2Ea8sOgLVqK5agMvqJLsZh"
    "v0ZnrDvYdVxGRgYFeq7T0834bKKW7n5WGt7uF8jcHK/BevY9BIKF/q9y/Kw14jgcjkrTvvR5tepr89eb5rW/TJzwSFvKZYTkJGAM"
    "BIAwBWvR0XtLIcSsaovRKSCMtMkeW7xrbjpJbNT9K9f7l/8Ayo/+Ujs1+tev9x//AJV5qyXayNoYxrwBkAGCwHguIbJtC0BrQ8Af"
    "9I+iy9U7H3dW2pmHqLaBfpsaMoutM+jRm0hWMZwlAzw4DPKq3lQZmyO8S9P6Rv15LKrebzMWVRW0hKCUfSaVx7uWc1fNg1XbdV6V"
    "avVsZmNxZIV1PpTPVqWAcbwGTwJBwe2ucto2stPvbUNXWy5uT0tuRI9qbkQUIcKA2sLdGFKA4q4e41Ls5NX1Uz6GobvRsFyzdFgd"
    "4DQAZi5Pcq+E1ldU1TqR/tMYPabYZHeA0AGYuTbqTGhX7/boaRo5y8RE3pt+WU+lRSpwMeqoneYO7xUQkDmc1p9P29Vgcjawsqbz"
    "BfbiLnIeVPj76Wy71B3klkjKlKIAPMAnsptjaPa7KgDTzE9K4dvjwILj6UAnEjrn1rAJA3uWBntpOq9oVku1uukWywZcRuSIjDDa"
    "wkJbZaUt1Y4E8S4vyFd02lq3TOHQ2bIRc8S29vazz9lwtf8ApcF1bY690xHRWa8i547t/wA2f9Lh/i7qUnus/UkvWibxeZlzVcdP"
    "zEQGZT0uLuIdc9YBsCPheBlROOAGa1epkx9Y3iNLv+p27rISgsoWi8RillCQVEkJjgJT3nHMilT9q1jmbQbddGYk+LboiHpJCEIL"
    "q5jje51pBVg7oCcceytI1rOy2m7Xa922Tcp90mwTGQ5OhMNtpUpSQcoQSkp3EkYxzqOloqlm48Qbjw0WsLWJOYvnYfmOfG1ic1FT"
    "w11muMW67dFrXyJNiL52H5jnxtY6qYRl3uLohvScO9PHTciHIcKm7lEVHSylYDm84Y+R6ywPaeFHpjUWobbMt+jNI6lny0OIWtpu"
    "JcYshqOkElW8pUf1B248fGo0NoVvkS4kk3K62lbFtbhLRb4MdTTqipS3fzajupTvbuMDjjJxWUjaZpmJeZtzj2ec/JkIjROsy3FV"
    "1LWFLWS3w31rAykDGABmo34dUOa9jqcOvc2tlvE2BN7AmxvcG5sRldROp60tc0w7xNza2W9fIm9gcjfI52IyupDL2na1hW+5TJN7"
    "vSWrfNEB7DsMkune4JHo/EYSST7Ki8DazNtd1uVyg3LULUq5upelu78RRdUkboPFjhgdg4Vhag1TpS+WG5xQbvHefu0m6NBDLZSt"
    "SwEtpWd7IwM5xnnVf1r4bgVJJE7pqcNJyI3bZZeOYv4clsYbh0ckbuni3TytbLLxzz8FZ0/bjr1T6Ta9RT22t31hKajrVnwKW0jF"
    "ad/arryVqGHfJF9Lk+G04zHeMdr82leN7A3cZOBx51CxyoxyrXiwLD4h7EDOXujQ5HhxC1GYfTMFmxjwC2l/1BeNUXxy8X6aqbNW"
    "lKC6tIHqpGAAAAAB4VtZO0HV03RLekpV3U5Z220NIi9UgAJQcpG8BnhjvqMDnR1dNDTlrGmMWZbdyHs20tyt1KUwRENBaLN0y07O"
    "SMc6Mc6IcqPtq4FKlDnShzpNKpwgKVQHOhRgUQQlGOdKHOkjnSqdMlDnSu2k0qiQpVGBiiFKpwhsjFKHKkjnShRhMUocqVikilDl"
    "ThAjHOljnSBzpVEEKWKUKQDSxRBClAUY50Qo6IIUsc6UOVIFLHOiCEpQFGOdEKMc6IIClilDlSRShRBCUsClYpApdEEJCMcqWOdJ"
    "FKFEEJSwM0YpINKFEFGUsc6UOVJHKlCjCEhLApVIBpYNEhslo5ittawDKGeYGRWpTzrZ2xW7NRjt4VKB7JUThmFnuvqS+00FHd3w"
    "o+JrCup3ZxI+kkGtpMhrcUJEcbyknKkDnw7RWtuqS4tpSUknBTwq/TEEAtVIt3ZBda7rTgjPCs5Sy/ZSgcVBPAeINNsW5KwS6vdP"
    "LdHMHxpp2fGhMBDSd9wcSlJyAfE1pxv3Rd5ySeA8gMFyFiGJIJG8kI+0ePlWFdGG3YDTyFBSkZZWR5p+GR7qRJuEt5ZO/ug9iOFH"
    "a1rdfdgqAxIRhP20+snz4j31SnljlHRgHtKvNY9g6QnT7K2eiZIfi3WwOqUouNifGT/rGQd8D2tKX9wVlXOQmBaJE3qgvqkFQBPM"
    "9n41Gosx6xajiXVhJUqM6l3d+ukfOT705HvqS32EwmRMtzbhcjOD8ys/SaWAptX3SmudliLCWraheHAFQFmzXXUTxlynThR4E8h4"
    "AdgrasbPWCAXnlHwAqQ6bWkWltvdAW3lC/aKkAWgJ51WZSMIu4XKuiQ8FE4ugrU2craK/aa2rOmbPGSNyG1nvIraqkJAOKYXKHLs"
    "qwyBg0CMvKZTb4qOCGkJ9gpZjtJ5Ckl8Y502XcjnVlkQuonSWWSltHcKzI8dC1AAeVa1tYJ4qrcW5Xrg4BrXpKYOICzamoLQSpVp"
    "LSE/Ut+jWi2RHJEuQrcbaQniT/ADtJ4Crrc6L+rWYAcEi0OP4yY6ZWFDwyRjPvqutlGvntJbVYS+CGU7rizjitvO6se4KBrtW5zd"
    "1/facCmnEhxCh2pIyDUuL1NRh742QtbuuF7kXuQcxw6ly7sSa7pOlvdpGh4Ea6Hjcd3WuMNR7JdUad3jc7HMjoH6QtlSD+0nI+NQ"
    "uTp99CSQ2SPCu9UXt1gEIcIB5jPA+0VqbnZ9FX9J+WdMwHXFc3mUdQ595GPjTQbQC1qiDvafkfqqbcTbf2ZLdv1H0XBEm3OoBBQR"
    "WqkR1pz6tdoXvYPo+6BTlkvsi3rPJqa2H0feThQ8jVZah6OusoqFuWyHHvDQ471ueCz9w4V8K1IqvDqnJsm6eTsvM5eBV+LE5OV+"
    "zPyGY7wuaH0KT2YrAdURnNWNf9E3azyVMXK3yIjo/RyGy2ryIFQi5wXGCQpBHtoqnDC1u+MwtSlxNkpsCtMt3HbTCnuNE8N0kE1h"
    "rXg5zXPTMLStmOS6yS4kmjQUqXjNa5UgikiWUqBJrNmeQFaZmptY7G3dZjcQJ6xTqg2lA+kpRwB5kV3dp/oqbJbFYWLe9b7pKfSE"
    "LfdXPUAp7dAWQkDCRnsHcK4l2L6t0tYtsmnrnq6b6NaYksSHllO8N5AJQD3DfCcnsrtub0odnMF5SX2L4pWclSYe8DnjkHPEeNeP"
    "ba45X0tSyGmLgSL3AJ87W5fZXT4Zh7qmMmNt7arbT+jjskuQh+mWKasxGPRmiJ6wer31LCTjngrVjuBxRs9G3Y20MDTUo/anun+N"
    "Rj/lb7MCSEx76ojs9Ex/Gr0iSTIgMSVMOMF1pLvVOfORvAHCvHjXH/tVjUIAfM8dot8QrFRhQisZGDPsVcf8nHY3nJ0q6f8Atz38"
    "6Sro37FljC9HqV7Zz/8AxVaG+MVTm0XpJ6I2aa4c0vfINzelIbS51kZKVIO8OXE8CO6kNpsWnO62ZxPV+gQwYaJSWxsGXYPislzo"
    "v7CXFZd0KF/anyP+OtBqvoxdHe1aOud3kbO2gmLHW7kXCSCTjh+k761iemZs4WcJsl/P/VI/nWr1d0gLFtO0ZI0npaLMjz5i0IQ3"
    "JTxf4/1aN36R7B21BUYtiu6d9z+2xy69OGq06TBJHStDmgNvnmNOPFefOvdKtaZ1II8SRvx30l5ppZy40nexuqPb7e3FRZLKieVd"
    "I6w6OG3DUWvJc1vZzfDFQEssr6tI3kpHE8VdpKq1czov7XrVaH7lP0BeGY8dHWOLKUKwPABRJ9gBNesYVVwClY6qkG9a5uR59nFc"
    "/iUY9aeKdvs3y/RUazG48qzUtYFWzoTYVrjX61/kxp2bOaQrdXIS3uMoPcXFYSD4ZzVkSehdtYj21yUq32s9WgrU2m5NFWAM9+Pj"
    "XQHF6Cm9mSUDvWS6nmfoFy4tBAOK1zrCt8kJ+FT2dpObEujsB6O6280strbWgpUlQOCCO+rC0j0atpmr223rZo66qjr4iTIa6ho+"
    "O85ug+7NTVdTTbgc94shiZKDYBc+CO4eSfhT7UNeckV2bbegxtBeSFTZVhhH6rszfP7iTWwk9BrWjMYqj3TT8lf1EylJJ96kAViN"
    "xnDGO/ii6tGGYhcUKYOMYphcY91dB6+6OW0DQkZcq+aalMw0nHpjWHmPetBIHvxVPTbQuM9uKBB7q1mVFPUtvG4FQFkkeoUWUyoH"
    "lSerXn5tXXsx2Ea02rPTE6UtjchEJKVSHXn0Mob3iQkZWRknB4DuqzD0INrW7n5Otee43Fr+dZFTXUULyx8gBCssjkcL2XJIZWew"
    "0r0dzuNdE6i6MO0TS+qbbp+bZDKn3FClxmLa4JalBJwc7nzcZHE8PGrK0/0G9eT4yXbvKs1mJAPVyZBccHtS2lWD76qyYvQRs398"
    "WUwpZeOS4sEZ3PzTTqY5HMV3HcuglqiPCU7btRWK4OgcGUrWyT7CtOPjXPevdkmotBXpdr1BaX4EgDeCXU8Fp+slQ4KHiCalosWo"
    "53WjeChkppALhVEY+RypsxFnkDUujWNTz+5jFXXoHot7QtcQG7hb7KqNAWMpm3A+jtKHekq4qHsBq3W19PALyGyjhp5H5rmX0R7s"
    "QaIxHxzQfKu+bf0EpxbT8q60tDCu0Rozr2Ped3NOTugisNn5P19bnF9iZEBxseYUr8K5x21GGh1ukHirYo3c1wEIrh5jFbaz2tLs"
    "tJWgrA44rpTWvRA2o6bivS4NlYvsZsFRdtDweUAO3qyAvyBqBbHNEPal27ab004khMm4NpeRu/o0q315/ZSauOxanfTPnidcAE5d"
    "SUdM4PAOi9LtjumfyK2C6T022ksqj25tbyEkj84566s+OVVN9908Otc4/rmm1dWlZDfBA4JA7AOA+ArAvVzZtGnJ9zdWEojR1vEn"
    "gBhJP44rxuWrcZDvO+xx+a0QwyO9kZk/FeZ/TK1SxqnpH3Fpr10WxlEFKyckgZOPj8a5vEdaj6oqZ36ZcNb7Qrjc0NOyHrjNW4hK"
    "ElalbyvVAA4k4xwq8NB9ELatqVlmVM06myxHMEPXh0Rzjv6viv8Adr13DpIcOoo453WIGfbx81VrWdNO50fu6DsGQ8lzAi3yF8km"
    "shFnkK+ifKvQWzdBaE22lV710wlfaiDAUsfeWofhUjT0KNEIa3U6wuu/j5xhtY8s1Edq8OYfeB7woPU78fivONqyOj5yTWxjWzcI"
    "yK7nv3QmeTGW5p/WUGUsDKWZsZUcnw3klQ8xXOOuNl+oNA6l+R9Q2x2FJI3074ylxOcbyFDgpPiDXQ4ZtHRVOUTwSq0tA45jNQOB"
    "AKlpBTwrozYXsIO0yTJcenpt9viI3nJHU9YVK7EJGRx7z2VtNjvRnk7QNEnU0nUMe1Ry71bKDFU8pzHMn1hj411tsu2eRdmWjV2V"
    "q5Ce44oKW+lnqs8SeRJ7T8Kwto9txEzo6N43rkHqAvfxI3e+/BWafDWRhxl1tkO23yzUEtvRR2dQ0gTrhdZh7dwNsg/AmoD0gNkW"
    "y3QeyxqXa7VMZukiUllh9ctS8gDKgpJ4Yx3DniurS5k86qfbJsdd2uuWlt3VnyREtwcPUiGXy4tePWJ304wBiuIotsK19VGZ5y1l"
    "wTpoM7d+nerTaWOx3hwP6LzmksMNSjuK9UHurq/omPaZtt1TdblJZFwlIeZhrdIAaKcJOCeSletx7hjtNaraR0V7RonZndtVK2gB"
    "1UBkuhl239Wl05+bvb5wT34NYWxXo73/AFloB29XLWKLPAXIxHhNRPSV5KQoqKt5O6eI9UZ8cGuu2n2mhxLDt2kqA07wv12zt5An"
    "MZZXzF1hOHxRSufUNO4QRccCdD9/JdyB3eQFDBSeRTxFQbaftB05ofQF0mXiY11qoriW4oWC44VJKQMc8ZI41VI6M1/Sz1LW3LUk"
    "dnkGmIe6B5u1zx0j9lUjZl8iJ/ygzNQOXFTilx5cXqlJCOS94LUVcTjjy7K88wfC466rjgkqGgE8LknnbkevQLTmjpoWOfG4vI0G"
    "7Yd5J08zoqxul4E17O/k0i3Oy230rYUoEHIIOCKa0zYJ14nNR47C33XVBCG2wVKWTyAA4k11ls/6LF4lQmZuqVs2RtQCgy8OsfI+"
    "wPm+8+6vpV+19LhTQZZALLz+XAzVX3hquYbozdbmMulxw4xlRJPxrQO6ZnE5LS/KvR2D0ftmkJpIlNXCcscyXAyk+5Iz8a2R2N7L"
    "A2Ufkyo/rGW5n8a5rEfTHhzpNSe5WKPZcQs3QvMGRZJbI9ZtQ91al+O4gkEH316WXzo47M7qwtMM3O2OqHBYcS+ge1KgD8a5k2ud"
    "HTUOh4T15YDV2s6TxmwUn8yOzrUHij28U+NXsI9JOF4lIImyWcdAcrqeTA3xi4XMK2lHspldvccHBJNS+HYJVwvbFtiMFyQ+4G20"
    "ZAyT4nlXW+yvoo6TvmhVXnVd8uBkF8soRbUoS2MDKuKwSrjwzwFaWO7W4dhYa2qfYu0Gptz7O3sGaOlwqeRhkaPZGV+vkuC3rW+k"
    "8EHyo4Mu82iQXbdJejqPztw8Fe0HgfeK9IXuh7srcGE3nUyfYpj/AIKr2+dDRibtLat2lLxIj6fZjIXOud5CVlLyifzTSWwC4d3B"
    "PIDIyeOK4xm3+ESy3ilLSM72ItbrV44TI9pDhccbrlC07S7zDcSZtrakEfpGFFhfwyPhU6jbdG0MhDrF0SoDH9IQh9I9+c117Zui"
    "PsctEdIuaLzfXgPWU9JEZsnwQ2Mj3qrIuXRf2EzI6mk6RnxFEYDsa6vBQ8fW3h8Kjd6X6Vr918jnW5tv56+arjZWNwsxlr8vofou"
    "NJG2tp4nceho8FxFg/xrUydrC3AdxdrUe8x//KrR209Ex7SOnpmrNE3R682mKkuyochsIlxW+1z1fVdQO0gAjmQRk1ytKhqYcIIx"
    "ivRcF9IEtdAJqJzXN/uuO0F2SxanZSmidaRnk36KymtpNxkSghEe1PgcSkNYJHuOamVnvFl1C2G2nRb5x/0WQr1HD+o4fwV51z0A"
    "pKgoEgjkR2Vv7bqd6OEt3BgSmx+kB3XB7+R9/nXX4Pty7f3a7IcxmPDX49yya/ZqJzL04sRy+mh8jyKvF+3vMPFp1lSFjmlQwaSi"
    "FkjeTw7ajmmdcuuNoisSWrlHH+hTODiPsnmP2SRVn2X8m70EJbuItcs8DFuXqAnuS780/tbpr0mKvhmiE0Z3m8xmPLT5Lh62Gpoz"
    "aRt+z6aj4daoHWk++WXWNwtMubJ3G3N5pKfVSW1DeQR4FJFRNVwfcUVYA7d48VedXt0hdJxoVn0/ew8x8oNoVBktIdStS2gd5lz1"
    "SeHrKR7hVFwI/X3FhjH9Y6hHmoCvEtpKqqFRIJH+zmR2dq9R2bkZU0cUsYsSLHhmMl3z0bIrdisUGIB6tqta7g/277yhvEn9pePc"
    "KlgSpx1TzyypxaipSjzJPE1F9jPDT+r5Of8AR2Y6fYXMn4AVKVHBr4fxyd0lZIScyST2mxK+isOiEZc1vANaOwD9VkNkJrJRKCBn"
    "Fasu4POkmR41iGLeV90O9qra0PtU0Tp3SaLbfb9HizuucWtlZwUgq9Xn4YqwdOa80tq6S/H07eGp7jCA46lv6AJwM1yRebFbLwQq"
    "bGQ4oclEcRWx2Vy7dsy2mtXJtHVQZ6PQpYHAAE5Qo+xX96vYNmNsmsbBQytAaAG3t3Dj45LlsX2LhmZLVU7iZMzu5W5208M12BKl"
    "MRYbsmW6hphlBccWvkhIGST4AVooms9Hyx/6v1JZ3Qv1vzMhHrePDnW0UppxIWCl1pxORniFpP8AAiuL9f7DndD69eXZZUmNYbg6"
    "p2A6y4oBkn1lRzg8Cnju96cdxr0fF68YbB61ubzRr1eRXE4BhMWJzmmkl3HWyy1tqOGf6rsSW7Y71bnoExcCfEeTuusOLStCxzwR"
    "njyrXJ0hpBDQQ3p6ChGOAbBT+BqgNlmx+73K9RtQ6ovt1kWKKvrG4jr68TnEngnBPFsHie/GO+ug71e7fZLNLvVylIiw4rZddcXw"
    "AAH/ANYoMPNPjVMKmppxu8N4A5c8xoixOldhdR6rSzl547twL8sjmf8AZYTuiNIu/wDNC0Z7W3nB/GqZ2hLs9g2mO6atoeRuRGpJ"
    "S6re+fngDz7O2qOuu1/adqvaBdb9YrzIgW+Q+fR4iVHcbbHBPDI4kDJ9tZ1pOorhqF6/6luC5c51ISVq7EjkB4V55ta3A3UzoqWF"
    "rZAdQ0D4L0HZ7Z/EYJBNVyktLdLk2OXPLJWAZWTzovSePOtR6R3mgJGTzryzoF1wplYekhDv0S56RuyQ7b7xEchOoPZvJOFe0EAg"
    "1593+3u2q/zLZK/r4r7kdz7SFFJ+IruDSs0x76y+lWChaCD+2BXGm058P7ZNVuoxuqu0ojHi6qvqL/4eaifoaund/DBBHUePje68"
    "62pphTzl40dbxH6WUUAG9QpbbZJFCvp5kRI0XHht1XdChQr5wXPIUoGk0KcJLrHYPr9rUWjUaanvj5VtbYQgKPF+OOCVDvKfmnw3"
    "TVry4kafAehTWG34z6C0604MpWkjBBFcDWe73GxXqNd7TLcizI699p1B4pP8QeRB4EV1ds621WDV8ZmBd3WLTe8BJacVusvnvbUe"
    "Wfqnj3Zrx3a7ZWammdXUbSWE3IGrTz7OPV2Lxja/ZSalndXUbSWE3IGrTxPZx6uxVFtH2I3rTM1656cjP3SyklQS2Ct6MPqrSOKg"
    "OxQ9+KgLAxs9noVwIucfIPMfmnq7s4pI5g8x2VrJ+m9PXVChcrFbZe+oLV10ZCipQBAJOOJ4nj4mnw/b+ZkTYqyPfIt7QNjkeI0J"
    "68k+H+kCZkTYqyPfIt7QNibcxoT15Lg1AK3AhA3lHgEp4k+6rh2bbEbvqCazddVxnrdZ0kLDDg3HpQ7gOaEntUePcO2uj7dprTlo"
    "dDlqsFshOdi48VCVeeM1otcbTNMaFhr+UZYk3EjLduYUFOrPZvfUHir3A1bq9t6zEv8AlcMhIc7jqe7gO06dWqs1e3FZiX/KYXCQ"
    "53HU93Adpvbq1Stfawt2zvQC5jaGW3wj0a3REDAUsDCQB9VIwT7AO2uLX33ZMp2TIcU486suLWo5KlE5JPtJreay1pedcalXeLw6"
    "M43GI7eerYRnglI/E8yeJqO12Oyuz/4RTnpDeV+bj8B3eZXY7LbP/hFOekN5X5uPwHd5lKzmjHOkjlR11S6hKpXZSaMU4Qo6VSaV"
    "TpijFHSaVmnCZGKUOdIHOlUQTFKHOlUmjHKnQlLHKhSaVmnCZKHKjHKkjlRiiCEpYpQpFKoghShzpVJBpVOmKMUoUjtpVEEJSxSh"
    "SAaUDRJilUqk0qiCApQNKBpsUsGnCEpYpVIBpQNGEJShS6QOdKzThCUsGlU2DSgaIISnE0qmwaWDRBCUoGlg02DSgaIISE4DSqbB"
    "pYNGhKXSgaQDRg0QQlOg0oGmgaWDRBAUsGlg02DShRICE6DSgaaBpQNGEJToNKBpsGlUQQkJ1J41nQ3NyW2e5QrXpNPtLwQe6p4x"
    "fJRPClwUUrUU5C08cinUuxJMvdlNKafA4PIHzh3kcj7edMt+ureHJSP/ADrSIuD8NzcWOtbBI3VdnsNTUzbi/JVJGkkhZ9z0/dnk"
    "rXBSmXHJ3lCKcq/aSeP8Kir0RxDhbWhSVjmkjBHuqZxbkzJcaXDuIgvpG7uPp9RXHvHI1NbcDcYjTd5iwpyyd310B1PPgQrmPOrb"
    "iQLuz+KFs/RCxFlSBiL+qaShp5h9DzXBxCgtJ7iDkVc0O1bOr7KENKZdslqVuBCFnG93bqwR8ayZWxiLJTm1aljlR+aiWypBPvTk"
    "Uf7phs+7T1j6XUnrd8iR99tlTV9hpLnpLKcNPJDyAOwK449xyPdWS3J9L0rBe5uxCYLp/VGVtH7pUn9irNk7GtZixpjswoc9bK1B"
    "Biy21EoPHkog8Dns7aibezrW1slyoE7S13jsy2ilLioqyhLqPXQd4AjjhSf2qrVkUcvtxuBParWH1DmDdeNFDYsgw76tOcNyE74H"
    "6w51uzM4YzWkutulR2OtdQpt5k9YlLgKVY7Rg+FZLRU7HS4gbyVDIIrM9Xe3IhbbJmnQrOXKJPA8KbU/ntrAcLyScg1jqdUD20tw"
    "hS74K2RkFJ50EyOPE1qVSD20EyQalZdRuK37UgAjjmt5AkDeHIVC25QGM1sYs3Cgd7Hvrew91nC6yawXaVN5j6IUiBexnEV0B3Ha"
    "2r1VfA591dt7PtRp1NsYt0tSwuTbVegvnmSAMoV7x+NcFCUJVucjKOUrSQRXQXRX1YXn5WlZr+BOjmOAo/p2vmH2lOK1scpG1NEX"
    "t1Z7XcMneRv3LiauMtJfz9k9+bfBwz6ir3kTghR41gru2D86tXdJJaeWlXAg4I7jUffnqGcGsGnoQ8XXBzVbg4qYC+lB4L+NOt6m"
    "dSoFLhBHjUDRJdcVgZreW63OvNrkPuNsR2k7zr7yghttPepR4CpZaGJgu9DFUzucAw5qaI1H8px/Q7lFj3GOeBamtJeT5KBrmrpK"
    "6W0ppu9WqXZWm4D1xjrdkWtr5rCkqAC0g8UpUD83sIOOFZG0zpKWLSSXLHs9KLlc0+q5c1p/NtH/AFYP4nj4CuXrnq296iuz91vd"
    "wemSnjlTjis+4dwqxhtL6pJ0pO63P2efaOHPn2cfQ8Go8QezpJz7PC+vd925X4InOpCzujhWmdfOTRyZRUTxrXOO5NZuISNLiWru"
    "6VrgM08t7hzrFcePeaSXKYcVntrAmK0mLGkSHE53TWMu8XdLSGk3OYlpA3UtpeUEpHcBnAFZDgChWOY4cOMVh1kLX5uCvwyOb7pV"
    "qdH/AEnJ190g9KWJ1T70Z2e3Ik77qiOoa/OuZ48sIx769Zi8VrU4cDeJOO7uFcJ9AzSiflrU2spbX/u6Mm2xlqH6R87yseIQj96u"
    "3xIQO3hXhO2+INdXCBp90ffxI7l0dJG4suVnF9DaFOOKwhAK1HwAyfwrzE6Rt3TedVX3UThBXJklDZ7cZ3U49wJr0J2iX5uybLLx"
    "O6zdWtr0dvj9Jf8A5fjXmFtwuaV3KDa21ZHrSFj91P4KNBsgwz1zCPvmPIeK2WsFPh007tTZo++/yVTJefKsB5z7xrqDoU6Ne1B0"
    "joV5kZXFsMV25r3+I38dW0PbvLz+zXMMdG88kHvr0c6EOk02fY7d9Wvt7r15mpisqI4llgcceBcUr7teg7WVYo6BzuJy++665eiB"
    "e4rqwLGBkAntNau/2WLqK2Its115EPrkOvNsq3C+EnIQVDilJOM44kDHDOayg8OyqS2/bcn9msJmyafQ0q+Sm+tLzw3kRm/rY7Se"
    "yvGKZ0lRII4hdxW7S08j5B0eRGd+XX99yvRoNRYiIzLLbMdHBDTaAhCfYBwFQDbPqxGmNkNyfbJEiUBFZCeZKuZHsrzZ1X0gNY3q"
    "6uOSr/c7iveP5wyltN/spTjhWvt+1rWMxkwHW3bgw5wQxJkuupSs8EqSCSQoE8Mc+Vdb+x+IOAklItxF+Hf1KWnfQQztLpb2PBpt"
    "ftvzXV/RS1FbNTbfdWNzIUWXMj29oxJD7SXHG+qcCFlJOcE7wyRxwBXXF81jpvTzRdv+oYEIDskPgK8udcCbEejXt5h3FOqIM1jR"
    "LcxgtOSLm4pLz7SiFEdQn18EgHju1fCuijDuS0v6i2m3qQ+oZdMCG2jJ8FPFZ+FDjTIW1AYKgBgAAFybWAGnDRRR+rzl01QSHEnI"
    "DW5vr+itM9IHZIJIj/lnDznG9uL3fPFTq23m23u1s3O0TmJsN4ZbfYXvJV7xXPTfQ92YDi/qfXb6u83Jlv4Jaq29n+h7Ds00Z+TO"
    "npF0kRDJclFy4yQ+5vLABAISn1fV5Y7TWFVSUrGb0M28eRFvAoZY6cj901wPWR9FM3OrdYcYdQhxpxJQttYCkrB4EKB4EHuNedvS"
    "m2bWPQu1PrtOR/RrbOCXRET82OtQJ3U9yTg4HZgjlivQjrUk8FcTyrz06W+sFXja1MgQ1FzclNRGUpGclpPHH7SgK1tk8QqBXsbC"
    "7LO44W+7FCyjZJFK6QZAedxbxzXS3RC08LP0f1Xh1oh29T1vJJHNpoBtPxCjV/hfHgMVENDWNvR2y/TulR6irbbmGXB/rNwKWfvE"
    "1IPS2kAqWtISBlRJ5AcTXPYpioqat8hOp/W3deyibCbZBYd71DpfSnWXe+XO3WpTyQ2qRIcCFuJTyTk8SBx4DhWPpzaBo3VzjjWm"
    "tSW+5ONDK22HcrSO/dPHHjXmTt+2n3zUm165SvTS6gur9GK/W6hkKIQlAPAZAznxqy+hKzfbztzk3qXNcXBtNredeBAwpThDaE59"
    "uTj9Wujl2bmZh/rssoGV7cr8PvirUzKeNxhJcXjjla4GnPqXoX1g7zVZbfNMW7Vew66pmR21Srej0qE+R6zTg5gHuUOBHb7qn4ko"
    "4euKprpP60RpfYJLDcjdfmuhlODxwkbx/hXL4dWyOqGNgdZ5IATU9OHStDxlx7BmfK6rHoq7JbLe4cjaRqOBHmRmpBj22I+gKQpx"
    "PFbyweCgnkkHhnJ7q6/L5Wd5S84GPYP4VyR0QtrumXNmaNntymtQ7nDkrXH65QSmQlZzgE/S8O2upVSd3HDGeWatbU4rUNrnxVJI"
    "AJsOq+R8Pu90xpbWIGR0+/iq72g9IfQWznU6tOXZU+Zc20Jcdjw2grqgoZTvEkDJHHFYlh6TWzG+KShyVcLYpXAGbHIR95ORW/1l"
    "s72ea/CTrPR1ovLqU7iZD7O6+hPcHUELA99UnqfobbPpyFv6I1NqHSMviUNl8zY2ewFKsLA/aNQUVXg9RGGTTOY/mQCP9lZa2Jos"
    "+InrBz8LWUv6QW3+y6K2UlemL3ElXO5JKGHo7gX1KO1XDko5wKonoUWt7UW3O46wkrU6izwHXVLJ3vzz53U8e/G+aovbHs22hbOt"
    "TxbHrINS4zoLsKfEG9HmAcCoKwDvDOClQBGfHNdk9CvTf5P9HubqCQyGnr9cSUHGCWWRup929vH312ckFPg2DOnikD3SH3hobZge"
    "AI7Sqsr2yO6KJpDRz1JP04di6fDgAA7qprpS6yTpDox6geQrEi4N+gs8cHKxgn4irT9MR9bNcadO3VfXsaZ0cw9jO/MeT2eGfhXG"
    "bPFtfiEUGoJz7BmfIKRkJZeQj3QT38POy532A3/5E242O5AtdZFfQ42VDlhSUq/dUa9O9UbVtA6SWsXvU8ND3PqGl9a6e35qc/Gu"
    "D9ivRR2ganjw9W3S5I0da3U77EmSz1sqQ2oc22OHqkfSWQD2ZrpKD0TtkwAc1HP1RqZ4/PEu4eisqPg2wE/Emut2qqMPkrA+So3Q"
    "AAQBc8dOHFDTCIwNbI0lwJ0sL3tqc+XJZd06YGzqFIU3Gt9zlAHG8VNtA+4qzUr2cdIDSG0q+Cy22PLhT1IUttt/dUlwJGTuqScZ"
    "xxxWBE6OuwWAwEM7LLGpI+lI614n3qXUg0zs62YaLvqbxpTRFgtNwS2ptMmIxuuBKhgjO8a5WevwfcIjkfvcyApz0TmkCCx57xKs"
    "AvDHOqa6T9pt9z6ON4uktO7Js25NiPJT6yFbwSpIPcoHBHgD2VaXpzOOwVzp0ztYItPR6FmYeKXrxNbYwFYJQg7yvwqvgVY6avhj"
    "hd7RcNO0X8s1CKe3tOGQufAXWy0Jt42b7N9mVp0lNeuj0qEyPSFMRStJcIBOD291dExJypdvjylR3o/XNJd6p4ALQFAEBWORwRwr"
    "yk6PWmZOu+kPp60yFPPRRKQ6+CskbiTk58MA16lPXRpyQ4tJISVHd49nZ8MVr7VU8WEytY6Quecze3l8+1SSdHUgSRMte/G/3x8F"
    "tgveUEg8zjjVG3TpW7MrTfZtpkt3lT0N9cdxTcYKSVIUUkg54jIqf6r1XH05oW8395wJbt8J2SST9VJx8cV4/wB1myp1xfmyHVqe"
    "kOKeWSo8VKUVH8al2TwmPHekc5xDW205n6W81E90dK3elZvX0ztprp2hds9ITpE6Z2ibOYOjNKNXFL9wuTSXvSWwjeaScnHHly86"
    "6h2UWxdj2I6ciOtBp5+MZrqR3uHeH7uK8vdiWmH9V7XbZbkIK8uJGefFaggf3ifdXq69NjxX/Qo4AZjpTHbA5BKAEj8Kfa2OmwWN"
    "lGx1+JJ1ubfJtlYY41EILG7oJ01yb19ZcfBbXrQOZrhTpOyLjrrpTRdH2VJkvworUVDYPALWd5RPcAMZNdoru7LTanXSAhCStRPY"
    "AMk/CuTujs7F130m9RbQJwD3WSJM1ne44ZaO40PeQD7hWbsziIjdLXR59GLDlvOyF+6/gjjo7h2+MrZ9gzNu8Ad66C2QbHrDsj00"
    "wpTLU3U7rYMm4LQCWcj+raH0R39vfVjKlKUrJySa0zlyK1la15Uo5J8ahu1HWzujtjmpNSRj/SIUBxbB7nCN1B8yKxajG5cTqQ3e"
    "LnONhfmcs+vy4CwAABlERmQtXtL6SGhdnM9y1POOXS6N8FsR3EpQ0e5aycZ8BmoDY+mDabncUNzdLlqKpWC9Glhwp8cdteeV1lzJ"
    "9xdlzpDkiS6orcedUVKWonJJJ8ak2zGJKma8jxGUqKHULLiQOGEjOfccedeqP2HpYKMyTPLnAXJ08P1ulR11PJO2AQ3BNrkm/ll9"
    "8V612+7w7vZIt2tz6X4kpsOsuDkpJpa3g42tpxpDra0lC23BvJWkjBSodoI4EVDdAQ3tO7G9M2mUlSZAjLfUhXNAcWVJB93H31vv"
    "T014vV1Taed0bXXtxV40ou4NGVyPNceao2fQtD9K123W9BTbBHN1hIJyG23AUhGf1VFQHgBXZulYvyNs2sdvICVmN6Q4P1nDvfhX"
    "Ou0Ep1L0r7VZ4Sd9xESLAdKeOCtwrI9wOa6MulxZTc3WWsBtk9SgDuSN0fhXVY7jc1VBBPUuu7o2tz5XJB7TbPtUslGIoI4GD3iX"
    "nwA+qzS+SrgarLaXt20ZszeTAusl2bdVJ3k2+MpO8kHkVEnCQfOpj8pNJO+shLaPXWSeASOJPkDXlFtH1I7q/ajf9SPrLnp8959J"
    "VxwgqIQPYEgVLsbg7ceneHuIYwC9uJOg8j4KjUObSAOkbfqvZd96L6UNk1dq+HYpOnpFuMx0MtP+kJdAUTgBQwOZq7X1LQ6pC+Ck"
    "kpI8RXDXRg0cLptH0w/NaKw0tEpwkfNSgb+fgK7Nk3frpbr5HFxal+ZzVPainpcPqOjpzl46a/Ja7oA7cLGWuASO3T5rZNht90MP"
    "tpWy7ltxChkKQoFKgfAgmvJzVMNiLqKfEYOWmZLrTZ/VStSR8AK9NNVarZ07oO+X51W6mBAekA/rBJCfiRXl1LfcffUtw5Wo7yj3"
    "k8TXrPoQifM2rlPueyO05/D5rmtoowxrQdfv6rVqa402UEVnFFNlvNe8SULTmFx1liDKVAjmOI8KlVs2gapt8EwfTky4+MBuWgO7"
    "vsUfWHnUfLQog1x5VDA2opX78Di09Rsgkp45xuytBHWsydc5VxXl/cSnO9uNjAz3+NZumGOs1fakKHAzGR++K1aEYrPt8hcOexKa"
    "/rGXEup9qSCPwqHEhPVte+Zxc9wOZ7Fq0TWxvaQMgvQDZNCUxo7VLBThf5hzHgFYrbvJKSa1mzfUFqXcY8hLg+T73FCQvPABwbyT"
    "7ice6pJcoS47623E4WklJHjXw/iLnNq3dILE/LL5L2+IhkzhwdYg8xYD5ea0ijimiSeVOupwqmwUg8aZq1W6JpRV3Vr7hGEmIttw"
    "eqoYOavDZ7pHQGqdKInKMyXMbJTJbU91YQocwAns/mD21OIejdIWtQchabhb45OPJLxHvWTXoWFbAV9Uxk/SNa02OpJ8hbzXM1e2"
    "dNQyuiMbt9ptoB87+SrjYlqvUc6F+S92tk+XHjg9RdOrJbSn6q1nhn8effVpTmIs6GuJOix5UZZBUy+gLQog5BI8DWBftYacsEFT"
    "16vkKEw2PmrdA3R9kcqoq9dLLQ8bVsW1WiK9Phqd3ZE9SihtCf1eHE57Twr2SjjZQUzaatlDzpmNe7PJef1Uc+LVbqqhpywHPK9r"
    "875Z9Q7le95v0SyWGVd7m+GoUNouOqQ2SG0DuSkcAPIVxftW2wXfa9ck2OxNuw9MNL3t0ZCpZHJSv1e4V13Y9T2bUUNEyyXBp7eT"
    "v7g9VxI8R/EZFRu97MtDXuS7LVZ0Wya4crlWtKWSs9628bij44B8aPG6SsqqTdw4jPuv2HRTbN1dFh1Zv4jG640P9J62nPv8lzFY"
    "7W3boKGwnjjia3qXd0YqyLnsYujbh+RbtBmo7EySYrnxyk/eqr5SVRpjsZwp6xpZbWEqCgFA4PEcD7q8GxTCK6jfetiLb8Toe/Re"
    "34dilFiQ/wCUkDrcOI7Rqsr0jxokvnerXdarPOlJdOeNZXRLT6BSmxyuqkBxRxl1sce4HePwFccX+Z8qatudxByJMt54HwU4T/Gu"
    "mNS34WPQt0m9YErYirDff1rgCEj28R8a5eYa4gAZxwr699A+AupsHdVPFjK4kdg9n5X715Ttw4GpjiGtiT35D4J2OySRwoVsozHL"
    "hQr6QhovZC5SOnuFTlChQr5LXGoUKFCnCSMcqOiFHTpWUvsG07Xem2EsWrUsxEdPzWHiHmx4BK8491TpjbxtAOjZM9T9sU+1MZYS"
    "owk/NU24o8AcZygVS1byOf8A2dT/AP8AM4//AIT1YtdgtBNZ8kDSSRnui+oWHXYJQTEPkgaSSM90X1CkN42x7Rr0wpiRqV+O0oYK"
    "ISExwR7UgH41B3HFuOKccWpa1HKlKOST3k9tIoVpU1FT0rd2njDR1AD4LQpqGnpW7tPGGjqAHwQ7aVSaV2VbVkoxR0mlU6ZKHKjH"
    "OkijpwhSqUOVJHKjFOmKOhQoUSZKpQ5UgUYpwmSxRjnSaVTpkqgOdEDR0QQpYOKPNJoUSFLFKBpANKBpwhSxR0gGlA0QTFKBpeab"
    "FKpwmSgaUDSAaUDRISlg0sGmwaUDRBAUvNK7KbzSqJMlg0oGmwaUDRBCnAaUDTYNKB76JCl0oGm80oGiCApwGlg00DSgaIISnAaV"
    "TYPGjyKJCU6DSgaaBpQNGEydBpWaaBpQNEEBToNKBprNKBoghKdBpYNMhVKCqIISns0oGmgeNHmiCEp4GlA0yFUoKo0BT6Txp1B4"
    "1jpVxp5JqeJRPUwgqzCir55SBn3YrRXNvdlOp7lmtjZJQci+jHBW2d4JPaM/wpq6xnC8t1Kd5J4nHZ7as0ws8tKqyGzgVp45Ic51"
    "aGh9xyC62vJCXUkjPYR/5VWLaCl2rC0NIw7Ja70JV5HH8avSMPQuVSpIJBWVN1LKtV8dEm3wJpjvKCFvMAOJwo4wscaW7tEsM5lD"
    "Vztk9goJIXFeScEjHbg1ga0axfJagOClhwftJB/jVcS1qS4RVtsUfRtlAsbcFG2ESPLXcFedn1npZ2MiKnVs6IrdUgKlsKUriOBy"
    "OHA1t9JX7UrOooaUbR9P3OAV4cQyssyCMHG6MDJzjhXNIkLQ4HEnik5FSqIhQeblMgHgHWz8RUkNM2o3m/EA/JBNStp8xxXWl3vF"
    "/wDkJ16DbPygkJUkCDIQ2srQT6xG+k5wOztqN6dftGpJsy3at2F2+zux07wekW4NIdG9u+qpsN8eIPsNbW8utTtHXBwkpQ7GZkpI"
    "OMBSm1c/YuucNWak1bpm8JctWprtHaJKChEpe6COXAkjl+FU6ehZJA6QACx678OIPyQwVErndEHG543PwV9ao0BsOt1rcuF70/Nt"
    "LKQFKetk57CATjO4sODFRJjYVs01lbVT9Ca6ufVBW5/S4aJCUq54UUFCh92qst+3/aVb2yz8vplNEbqkTIrTwUO0HKeNSzTfSEvE"
    "V8ddp6wZUsLWYkcxStQ5EhHAn3U7KJrxZh9rtv5EfNXi+thZcuuewf7o7p0XdbJaU9YLlp6/tdgiTQy4f2HQkZ8Ao1WWpNnOr9Iu"
    "bmo9O3O2dypMdSUH2L+afcavaxXLQ026C+2qyX2xzEvelON2q5B1lZ3t5SeqcSMg8Rug9tXhdrxqOJpSRM03ItzZKG5CWrksoiON"
    "KwoheeCcpUMEjGeBp6igfA5rXDXnl5guHkkMYc1wa7Ps/X6rzycZebGd0476Sh9aFca7cXs10htAsa52qtAM6duKlLSqXp+QgJXg"
    "ZDgCMtOA8eBSDwPGqY1T0b7oLKnUOz28RtZWlxJWkQ0FuWgDnlkk72O3cJI7hTMZG0kX3SMuq/8AqGXZe11aZiDJsj+v6911T8O4"
    "FOBn41L9nWpJGn9obcmK4UK3kymyD9NB9Ye9J+FQCVEkwJK2nm1tuIUUqStJSUkcwQeR8DSWbsu3zo09AJWw4F4H0h2j3jIrbpqr"
    "oSBNpx7DkfJV6qhbUxuY38w/2816G6qW1KcYvMTHo1yYRMbxy9YesPcrNRRLbjzuAM1ANEdIjZ9I2ewtMaiuDkRyAVCPM3d/Lajn"
    "cWgkEEeFaHXPSYsFkiLgbOAudcFghV1fbCUs/wCzTx4+PE+ys9jDSgxm1gSAb5EcDcX4d/UvNX7N19TVbjYznqSLC/HzvZW7qXVG"
    "k9mtnNx1dLCZG7lm2tKHXunsyPoD28fDtrlnadt+1btEUq2Rj8kWJJPVwIp3cjvUeZPjnPjVXXS9XbUF3dud4nvzJLqipTrysnjx"
    "4d1Y3WJQOAFVzUMad4Znn9OXx67L0XB9lqfDwHPG+/yH39gFOpSAMqNEp7dGAaxlvk8KZU5xrOmrL6LqGxE6p5b2eZphSye2m1OU"
    "2V8aypZbqw1lksqPfTS1URUTSFHhxqjIVO0IEisqG3vvAY7awSrFSHRlpf1Pre06Zg8ZVzmNQmwOwuLCc+4En3VkV8jY4nPccgLl"
    "W4BdwC9DujlYBpHo1WFKkbkm8qcvL/DBws7jQP7CB51agnKzzrXuR40Lq7dATuw4TaIkdKRwDbaQhPwTn30SQpSwkBWSccq+Ksax"
    "SSrr5qi/vOK9NpKVscLQeSq3pDamcZsNosDK/WeWqU6AefYn+FeeWvrp8rbQLg+lW802v0dv7KBu/Egn311bt31SX9dXq4JUTHtb"
    "BbR3ZQn+KiK4wO8t0qWcqJyT41756N8Oc2nEzxnYeefkLLN2ol6GCKlHafvtJ8FnW2OtySndSVK7EjtPYK9atAWIaF2SaY0ckbq7"
    "ZbWm3+zLyx1jh+8o150dHTSSdYdIXS1nea6yKmYJsoYyOpYHWqz7d0D316UvOyJMhyQ42recUVkY5ZNc/wCmDFTC6GiYbH3j8B8P"
    "NZuz9OJN6QrZJnFSgnOM9vdXn/0ndXG86nvVyQ6cPPJgMeCE5zj3A+ddpauvH5PaDu94WCksRV7hIx65G6PxrzY2vXQyLxBt2+VK"
    "Q2qQ59pZwPgnPvrn/RjSSVdaZn5gZfM/Id66OtLaWhllGp9kd+v17lXLDXWvAEcM13n0L9ldkj6Tf2p3aK1KuHpa4VqQ8kKTH3AO"
    "sfAP08ndB7MHvrhWIN1xJxXdfRK2o2MbOXNnl0msQ58OU5Lhl1YSl9p3BUMn6SVDyIr1X0hGrpsIdLSgmxF7cBz8bf7XXG4SGyz9"
    "GeK62VNJUVLO8Sckk5Jrn3pA9Iq57Mbkiw2KIy1KLCX3JstsrSN7gkNp+keFXMXFkZGcHkRyNa+82Ox6kgoh6k05ar3GbO8hu5Qk"
    "SAg96d4cPdXztheNU0VW19cwvj4ga/quvbThgJaATbK+l1xXpzpE9IbaHqtjT2kJsy4zpKwlDUVhtIQD9NeEncQOZUTgAV3ZEW/b"
    "7XFgyZzk2RHYbZelrOS+4lIC1+9WT5VChqbQejbpbtHWhNntUy6yURWLVZ4zbJcUo81pbAwkcSSruqVEkHB5VobUY7BVCMUVL0LM"
    "yDaxdw8E0dPKP457rW+QWTNvabbapVyeXhuKyt9RPclJNefmiYTm1Dpq6Wt0pPWx0zvlKXnkEIJfVn3IQPfXXe2m7m07E7v1a912"
    "buQkEHj654/AVQHQ4src7aHrrX7/AFYTGYFshqUoD13lZURnubbHnW7sbJ6rhVZiUx0G6O/L5+SatjtE2Nmr3eTc/iuyH7g49Kdf"
    "UeK1lXmaim0XUa7Dsov1zS5uuJiKZaPetz1B+Jrb9a0PnPND2uJ/nVKdJvUaLXstjRm3UqDjrkpzcIVwaRlIOP1iK4fB4JK/EYoz"
    "nvOufiVfihYwgkZDPwz+S4F1LKNy1xPdSSpKXeqT7Eer/A13X0NNPKsmw276mcbCXr3chHbOOJZjpx5b6j5VwTbGlvyt7BW4TnH1"
    "ld3nXqpoexQ9F7J9L6REiM2u3W1tL6Q6ni+sb7p5895R8q9u9JdcKPCm0jTm7LtA1+S5fDGGpqHSu4m/zUp9KXn55rkrpn39yS9Z"
    "NON7yg2jfWM8N5Z3jw9iUj311QJcAuBCrhFTkgcX0fzrk5vVGhtQ9NqfdtevKVBsW+/BilPWNOSA4EILoHHcQEhWMc8Z4V5bsLCW"
    "V7q1zS4QtLrC5N9B8V0k0R6JwaMzkO0/pdQtroobZLZpO2amsb9vcucmOJD9lbfDcyMFeslKkuYS4SMEpByDwxQtm1HpA7NJYtt6"
    "s+q4/VnBYkQ3VIP7LiSMfZVXbUDUun9Qp9Kt97ts8uHeKm30lRJ7weNbpuVcGm91iXJQjsDbhx8DW1P6QROXRYpRteOFxYjxVKOi"
    "mphuxvt1HTwP0VU7ENqWt9o8Oe7qPRkq0w4rIWm5vxlxm3lkgBsBfzlHn6ucY44q1y8s8yPOsWZPSlHXXO4pSE/TlPAY+8arXWO3"
    "bZ7pCG8RcU3aW2CQxBO8kH9Zz5qRXFVUIxWq/wDllMWg/lFz56D4K9HBI4bzh4Cw+nwUV6Xj8BWwyLHkI35xuLa4IAyoL+arHgQr"
    "Bq49IWVGjdl+mtJM4HydbWkOdmXFJClnzNcNW/Xt229dK/SsS7T2GrS3cUPqZ39xhhho9YoDPMYTxUeZruqVqSxypzzyr1bAFrJT"
    "/Skcuwc+7FdRtDQVGD4TT4ZKbvN3uA4XOQ7t3zKrRNZPLvRC4blcaE5n527lsQ+4tYTniTjnXKNriWra/wD+kRl/LqEy7LpxBcEV"
    "wbyHlNDKUqHaneAJHbgV0dc9TWSBY501m7QHnY8V19DbchClKKUE8ADx7/dXnvsc2nSNKbfzqhb6VGc8srS8vdS6Fk5QVdmQogHv"
    "xU2wmGVL4a2qhHttZZt+btfIW71LUhjdyJ+W+bZ5aA/+7dXpi9cHHnlOuKBWvif5eyodtP1Dqyx7JL1ddFWqRc71HZCmI8dvrXMF"
    "QClpR9IpBzgUuy6z0xqCKhyFcWmXSMqiyiGnEeBB4H2it36Qygb4lMoxx3g6kY8c5rhWSS09U2SpYXWIJBvnncg9qndSOj9ndsRz"
    "C89je+kPrm/GMxbNX3KW4rHVqjSTg+OAlKR5Cuwthez/AFFs82cSF60kNO6puzyXJTLb/XCGyjO40VZI3iSVKCSRyGak+pdqmlNN"
    "Qlm+avQspGfRWny+4rwCAT8awNLbSdLam0dEv7lyg2wS1ulqLKkJS4ltK91KlDsKsE4HZiu8xzaOfEKAx0tF0URsL216hkL6feSi"
    "hpKu95nlw5Z/D9FNDIUOJPxrh7po6nVcdqVp0y2+VNWyF1ziQeTjpz57o+Ndio1VpRTiUHU1owSB/nSa86dt91c1Bt/1ZcFEKHyg"
    "thGDnCG8IH9340foww1zsVM8jSNxpIuOJsPgSq2L3ipyLWvYfP5K8ug7Zmm9T6g1M4AXY0JxLOe84Rn94116Xj31wZ0aNog0bqNc"
    "JSQ6HN9D0XeCVPsrwTuZ5qSoZx4121a9SabvbAdt14jqJHFp5XVuJ8CDUHpHgqTijpJGnc4HuA+StYfTXpmSsF22Ay4HO4PLMrQ7"
    "W9LXrX2xq96T09OjxbjNbQlsynOrbcAWCptS8Hd3gCATwzzrkNnob7Xn1uOThpm3NISVlyReG1ggDPANhRruta4raN9ydFQn6xeS"
    "B+NVztY2i6c07so1G5E1BAduXoDrcdlh3fUXFjdHEcBzqvsjtPiGHt9Qoow7fdqQTYmw4cMlHV4a2pO869h1eKofoZ6VQNosq+yE"
    "bybd1r5IGU5aTupwe311nyrr8yF5JKsk8cmqJ6M6bHo3Ym47ebpFiTrkloNpeXuqLXFxSvYVKA91W4NU6UXy1HAP/WU23NTJXYk8"
    "tBcAbXAPDL5K3SUT42NbuHIDgeOZ8yR3KPbaNUOaX2Bapu6HNx/0JUdgjn1jnqDHma566J2pIlj1LARKeDUedEcty3FHghZPDPtI"
    "+IqYdLS/xZGyqy2W1To0lM6eXnA24CShtPDhzxvEceWa5x2XXRVi1AqNcm3HLY+sKV1acrZXy30947x7COI49Tsvgwk2bmuLOkcT"
    "12GQ7wblRCZjawQy5NIIPUT/ALBekLq1oWUq4EcCK0uprHbdW6OuemLyHVQbjGVGdLZG+gHkpOe0EAj2VjaFur1508xl5FzjhIS3"
    "MZVlQHcvx9uDUxVY3lI30J3k+yvJf3lHP7OTmnUcx8FYn6OImOQjtC4duXQy10LqpNovumbjDKvUkOzDEXjvW2tPA+wkVdOx3o3W"
    "DZo4q9aqu0W+XdYAEOACWEAHISXFAZBIBOBxwByq8HIC2gd8pT7TitbIl26LnrpzWR9FGVnyFdnWekLFK+m9VdbrsNe77HUqNLhs"
    "TZN+Im/Vr9+ayZUx2XLXIexvrPIDAA7AB2ADhWuvN3asFgfu0hO/1aT1TQ5ur7AKiWo9q+nNPJUhGH3x9BawD93s99VbN2yNahvU"
    "eE6nrnZDyWWkIOQneIGAKxqLAaysd0z2Hd1J5rW6IRkMdl1feisHZBpiW5tIe1zffWmpbduTueOFlOEJHsBAHsqw1ySpZUo+seJq"
    "JRNomkdL2ObFvVzTDnyyhCWerUpSGhxyrHLPdWpe2w7NkfO1MjP+wX/KrFdDW15aWxOIGlmki2lhloLZK26mkdM5xabCwGXLP4kr"
    "L2vajOnNhWqbq251bogLjNKB49Y7+bTjzNebrENU68x4LYJLrqWhjxIFdW9JTatpW+bMImnNOXYS5Mich+Q0G1IUltCSUkg9m8RV"
    "AbKrO5fNpkZCWlLEdtcggJJ5DdHxUK9l9H2HSYRgs9ZUMLXEk5ixsBYa9d/Fcri0frFbHSDiQD1XP0zXa3R7tDdts19v6UhIjQhF"
    "Z4clOkJ4fsip+p899QKx7Qdn+jtniNOy7223cXZZflIZbU4EBKd1CSQMZ4k0Bta2fOHDd8dJPICK5/KvLsUw+urpukjgeR/pJ+XE"
    "ALtGUj+le4tOthlwAt8bqP8ASU1Aq19H+bBQrDl0lswxx4lIO+r4JrhtRKlk99dA9JjaHYtUuWGy6fn+lIhl56UAkp3HFYCQfHGe"
    "Fc/pGa+n/RJgsmG4GxszC173OcQRYjOwuD1AHvXme1E4krCwfly+fzsgBwpGONPYot2vWjHcWXMEJsJoY7cU5u+NEQahfEiCb5UY"
    "XunNBWeymzk9lZs8ala+yvPY5tCbREb0bdJAaIWVW55asDJOSyT2ceKfEkdorqex61h3iM1bLxIQ1cmx1aXXDuh4DkD3KHKvOElS"
    "TkZqeWPatdocZuFeg5cGWwEokb2H0Acsk/PHt4+NeEbb+jwV8zqukyJzI6+JHbxHPNehYBtRAIm0lfkG+67l1Hq++td3zIykKPDF"
    "al3IyDUE2IXzVWsVpc9JLummWFvPPyUHfbAylIQT2lfADtwe6rHkRlAnhXhlXRvw+oNNKQXDl8DyPUvQqedhNmuuLA3HI6fXsstR"
    "Dv2qNKypE7SktDDz6N1xDgJSruPAgg9me6oxetW7Zb+pSJmp3WG1cN1j1eHvJqYLjn6tNGKcfMrboto6yli6GOQ7vK5Vp9LRzSdL"
    "LE0u52F1Uz2hbnc3w9erpJmL55fcK/geFZ7Gh7dHbwWwo47RVhuxVAcUEe6sR2Nz4CndjVRL7z1pQmIZNChEBvUOkpnpGnLk602D"
    "vejLJU0T4D6PtBFWBZekVfbYUsalsgdbHAutguHz4K881qXYmeysN21tughbaTXQYTtdWUH8N+XJVcQwLD8SH/MRgnnx8Vt9ovSK"
    "fvdnFh0E1IZckgpkzFII3EnsTkDj7v5VBdNxZES3BDy1qKvWJWrJJPEmt23puOhXWNxQD3gU6tMSN6jshtKvqA5V5DjUmM7SVGNu"
    "awi/IAfIKTBcFpMKYY6Ya68SUhIUfGg++iG0FKwpZ+Y33+J8Px5UlyQsMOOsoQwy2neckSCEpQO85OAPFR91VdqraNEb6yHpqSqT"
    "KXwcuRHqo7PzWeJP65wB9Edtdhsb6LMRxqdslawxxdeTj3cB1nPkEeLY5S4bHvTuz4NGp7vmsXaTqVc2Q3puM5voYc66WsHO89xw"
    "j9kE5/WJ7qiESLnBIpuJGLq97mTxJqRRYeAMivuDAMGhw6mZDGLNaAAvH5ZJsUqnVUurj4DgO5Mx43hQreMQieQoVuunANlqx0jW"
    "tsubKFChXx8vJkKFChThJGKOkjnSqdJCti1OaRpSTbClfWuzGpAV9EJQhxJHtysfGtdRihewPFj92QPYHCxR0KFCpE6FGKKhThJK"
    "oxyoqFOhSqVSaMGnCFKFHSaMGnTJYNCk0M0SZKpVIBpQNOExSgaMUmjBp0yXRg0gGlUSEpeaGaSDR0SFLBo6QDR04TFOA0YNIBow"
    "aIISnBR5pGaUDThMlZpQNN5owaMISnAaUDTYNKBp0KcBpWaaBpQNEhS80oGm8+NHmiQp0GlA00DSgqiTFOZFKBpoKpQNEEBTgNLB"
    "pnNKCqJCngaUDTIVSgqjCFOg0rNMhVK3qIISE6FUsKpjepQVRBCQnwqjzTIVSgqiCEhPBVKCqYCqUFeNEEJCfCqUFUwFUoKo0JCf"
    "3qUFUwFUoKoggIWQhXrVkp5VhNq9as1viKniOagkyTzTzjLqXG1lKknII7KkEK4xprzJcc9HkoPfhLg7R/5Go9uZFIUkir7Wb2aq"
    "us7JTJdqjynVBTS2lgZLjScD3p//AKraabhOwbstaXWnWtxSFFCuKTkcCnmOVQu3X+fbiEZS+0P0bvHHsPMVKrXf9NSJ/pT6F2+W"
    "oEKUvKkKzzyU/wAQKmDnBpadFSlifbmtnrAhUptwkfnI6PeRlP8AAVW05lW+TirlMW8XGM05pyRbZbIB6xp3ddQvuPbg8xxxRo0d"
    "CnW9K71ZI0SUSoLTEcKMYPAjBI4jjyqzDVRiIRu4ePgomzdF7blQq2yFVO9Htpm2TcVxcjL6sj9U8U/4h7q3o0JpafcXYMafdokl"
    "sqBQ6yhxPDng+rWZZtJwdM6jDDmqLfiW3u9TJbWws8fUUPnA+sCOfaavUrxDJvfIocRqGz05bGfaGY++xWnb3lXDQkS3E+vItTsQ"
    "faSFpT8Uorm7VM4XKI5vHKyA4n28/wCddBR3F2qDACH2HVR31uEtKKk43wcZ7+B4VSF82d6uevss2i1GbE65ZYXHebVvI3iU8N4E"
    "cMcCKmjIjbIODvqf0VXC3teQXmxGfwVXk7wyKcjvKZdByamQ2TbQQ6ot6Pu7jecgtsb/ALvVJrCl7PNYwyTI0teWsfWgu/8ADWWx"
    "hBuDmF1vSMcLc1INFatVb57ZKuGRzrrixy0az2JNW1BSoy7bJthHPDiN9KP/APlXC4g3S1upMm3y2MH9KypH4iuldg+rnU6PmxN4"
    "9ZAntykgnOErRx/eZ+NadQ81NO23vtIIP312WLWU/Ru32jl8Qqeiar1DpqcmTaLxNt6shREd4oGfEcvhVr6S25ypFuXa78yFh5W+"
    "J9v3YslpzOetBSNxSsjPEce3nVQbTIAtO0W/W1ojq2ZzvVY+opW+j91QqJW64LiykkKPPsrUllp53gysBDrG/Hx1TS4eHsy1C7R1"
    "hZtC7V7P6Tdo5VITFQRqGGyEzWV/NUX2R/WtclE5JSCcKGK5J2m7Nb/s7vyYF3Q09GkI66HPjHeYltfXbV5ZSeKTz7Cbh2e6ydVD"
    "ERtTrbw9Zl1BKVNrHIg9hq0ds+k06y6NUuXboyFuwGEXuG0hPrJKOElAA7SgrOAObY4VhYlSjD91gPsHT74fDXIcRwurlEoikzXn"
    "/IYSVk9tIQ2E8zmtw5YL46vLdplhH13EdUnzXgUyqxSm/wDOp9rjd4VKDivJsKrmZCQ4kBdo1126rB6zAxSFPcK2At1rQMyby85j"
    "sjRCc+9ak/hRbthb+bCnyT3vSUtjyQnPxqJz3lOA1asu0gOhR3QrePcOJrbGfEZ/zazW1vuU42p5X76iPhSV6guAThM4R0/VjhLI"
    "/dAqBw5lSC3ALGatl1kJ3mLZLWn63VEJ8zgUPkqWCQ+7Dj+DshOfJOTWO/c23VlT8lx5XetRX+NYqrk0B6jaj8KrukhHvPUrWvOj"
    "VsvQYiU5duqVeDDClfFW6KbW1b0jgJbv2lJQPIA/jWqXcXD81CR7TmmlTJKvpkeAFVH1kA90X++tSthk4rZrdipH5uCwnxWVLPxO"
    "PhT1l1ReNMajh32xTfQLhCdD0d9lKQW1jhnGMHgSOPfWhJecPrFR9poBh1XJB8qoVD/WWmPo7tORFtR1iynY0sN97NX2npQa1kW9"
    "Ak3e8sSgMLVEkpDSvEJUklPsya1rvSQ1s4SPyi1ER3+mJH4JqnUQZahwaVin0WuUo8W1eVYEOw+H/kpAP7Vqu2hquMql2p9psvUm"
    "npFuchrD8lxKn5bj28twA7xBAAGScZPhULjtKUQcVtI9kdVjebPlW1Zs5QMdWa63CtmPVm7sTN0HNY+IY06pdvTP3iBZK0pqe+aM"
    "v7V6sM1yLKQlTaihRAcbV85Csc0nHH3d1Te5dIHU63lFhV2ZSfoi7OKA8xUNVajufNrBdsji1fNoMW2Lpa14mnhDngWv1dfPvQ4f"
    "tFPSNLIpLAqRyNt2qJSC3JdnSGzzbfnuOJPtB4GoRe7vK1JqF+6yWkNrdIw2jO6gAAADPgK2KNOqKvmHyrZRtOrCfVa+FV6DZGKk"
    "f0kcYap6vaOWpZ0cjy4aqLtx1Y7RWQzKnW6U3LhSHWH2jvIdbVhSTUrGn1gesggeyjGnGHDgrGT2bwrWmwwFhac1mR1hDg4LbWfp"
    "C68s8MRvTJQ3RjfiylsZ8SninyAorl0gtaXRhTUm5Xl5KuBS5cVgfugUzF2bzbgoeh2mfJJ/sIzjn91JqRQtgetpYCo2g9QvA9vo"
    "DiR+8BXCVOymEwyGR7GA9w+a6iLaPECAA8+F/kqqd1lf13NudDdVDebWHEuMqVvhQ7d8nNSB3a3qtzh1YSf1X3v+OrXh9G3aI4AB"
    "oSU1ntkvMtf3lit/D6LOuncF61WWNn+2ujPD7pNU6v8ABWAdLJHl/wBQ+qkhr8RuS1zs1QQ2l6sdStsoQ4HElBDq3HE8RjOCrGRz"
    "FY9gvd/0vDfFsI6p8DrWXN4pURyVwIwoZPHxIrqeD0TNQKIMm66XjDtxJccP7rdSCP0SytITL1faUDt6mG85+O7WPLtDs5TMdG6V"
    "ljqNdNFYviUj2yEuu3Q8r6rkJe0LVTvOPHz7XD/ipErVWrbzZJNlfSyIsndLgSlRV6pyMEk48cc67Tj9EbS6OMvWT6v9hbEj+85W"
    "4idFbZ2wQXL5fnj27jLDYP41iP2z2bhILXA2zyBVw/iMjS173WK8/wBmxykp+YsZ7qkrmuNaJUlLojvrSkILzrat9eBjKiFcT3nt"
    "rvaP0cdl7AAW3f3/ALUptH91ustvo9bHgcu6YuEg/wCtuLnH7oFUa70l4HLbeaXW/wClNSUdTTEmJxbfkf1XnudY6wdPFuL7OqUf"
    "8Vae4NX6731++SisTXl76nWklvBxjhjlwFelrewnY60PU2fRl+LsmQr/AB1lI2O7J2fmbN7Ef9o24v8AFdZrfSfhUJvDCQewKzLT"
    "1E4tK8njmf1Xm/B1Zre2AIEtMhI5ektBSvvDCvjW2TtS1uhO6OrSP1ZDyR5b9eiiNmezFkeps20mPtW9KvxJp9vROgo5/M6D0m3j"
    "utbH8U1Vl9I+EPzNLc9wVmIVzButmNu2/wBV5oXDW+rLkT1rsZBPaVKcP76jUfkt3q6kCZcHH054IKxuj2JHCvVluxaVYP5rTWmm"
    "sfVtsYf4ay0R7M3/AFVssjf2Yccf4aeP0pUUI/dUhHePognpKqf+LIT3leU9oi3mwXRu6Wp4MymgoJWUpWMKSUqBB4EEEjFbUag1"
    "os8Hmj9mGj+VepSXYaPmt21P2WWR+Ap9ualHzHoqfshsfhUUvpTppHbz6S55kj6JRUdRA3djeWjqJC8uGrnr15KkNLdSVoUgqbhh"
    "KgFAg4ITw4EjPjWoOhbspPq22Ry5BlR/hXrKm6v/AEZgH2VprIRdZfZLX7lilD6UY2n93Tbt+RH0QT0cktjK4utzJPyXl3ZpW1Cz"
    "Q0Q4ZukiKjghiTDU+hI7hvJyB7DWykXjalKb3fkZ5HZlFve/A8K9NvlGcr/S3vculCfPx/nD5/bNMdvKeR2+aUX7lYjmqombjZCB"
    "/qK8p5+n9ol3BbmRLyptXNpuE4hJ9oSnj762sWBtTYgR4LMe8hmO0llpPycTuoTwCclvPCvUT024Y/r5I/aVTZuFwH+kSfvKqd23"
    "7HNDTTiw7FE3pg4vDzc8d43XmZGt21RDqVBm8hQORm3cj/3dY7mzXVcp1yVIs12cddUXHHFQ3SVKJySTu8yTXp18pzx/pMj76qI3"
    "af8A9LfH7Zp4dvWxkuZCAeoBFLHJMAJCXW5uJ+S8uXdl+p99LiLLdULSchQiOgg94O7wqVW5za7bWEx0PXZ9tIwkTIJeI/aUjPxr"
    "0c+V7hjhMe/7w0XyxcjymvffNKo24jqRaaIOHWAfijpmyU53obtPU4j4BedT7+1eWncdTISD9W3Y/FNaKfoXWF4UFXQXF8ZzurSo"
    "JH7IAHwr00F4uo5THfeqlfLd2xxkqPtx/Khi2viiziiDexo+qsTTzTDdmJcOt5+i85IVj2kRYbESPdruhlhsNNN5yEIHJIyOQraM"
    "Wjaufm3i8AeBx/CvQY3u7AZDbLp7lbo/FNaudrHU0VJ6vRMiaB2xzHX8OfwoP2nhlObBf/Q3/uCljnlADWg//wBLfJcA3DZ9qq7z"
    "FT72ubLkkBHWyCVqwOQGeQ8BWANF3G2Ob4aUMeFdwXfa/eYCD6bsydQBzMuIMfBGPjUBuu3OO8VA7PNNk/rwwo1ow41USgMibccr"
    "AfBxUwpC723RW694H5Ki9Oayv+lZKXYjrzDifptqKT8KsVvpLaojRdx2T1xAxl5pK/jjNY932sQ5BUVbNdJH7UA/wUKgl02gWl5S"
    "t/Z3pcZ+pHcT+DlSHAvXzvSU1yesI5HMaLPt3i63d86TGp3G19U8wnxEZH8RVUak24a0u6Ftru8oNq+ghXVp8k4rMuWqbHIBSdDW"
    "Rv8A2fXJP/iVFpdysSicaXiI+y87/FVdbguxVNHY+qWP9v1WVU1pAsyQDsBHyUSm6ivExwqcfXg8edYLVxuMeQiUxJfafbUFtuNr"
    "KVIUDkEEcQQe2pK9KtCj6tkbR7Hlmte89bzndhBH7ZNekUmANDbdHbw+q5+aVxN9/wCK1cnVurZDi1v6iurilklSlyVkk+JzWGL3"
    "firJvE/Pf16v51s1ohrP+bgftGmyzDH6P4mr8OzDG+6wDuCrvqpz/NPiVrQXn1KcdWta1HKlKJJUe8ntpyNNudseU/bZ0mG6pJQV"
    "x3VNkpPMZB5eFZ/9HT81s0gpaWMBJ8q2fwQPZuEKvvkG4dmsNV9v6j695nn2vq/nS0Xy+YKTd55BGCOvV/OlqipPIUQh+FRxbOuY"
    "67WjwSdV1B/mE95TCAVcTWShCe0inURQBgmnkscOVdZRYc5gzCq2KYKB2GhuY4YrKS1jspfVcMmtVtETmnDFhhB7qItZrM6rNGWc"
    "DNI0JPBEGLALVJLB8K2AQRyTQ6hR5g1WfhoPBEGLVmOTU62TbJ7vtT2gx7DbmnERUkOTZePVjtdpJ5AnBA8+QNRdTISeYq1tl+3h"
    "zZfpOdZotvUp6Q8p4SWglQVvJSkpcScZA3eHHtNcDtvS11Lhsj8Mj3pjYDMC19XZ62+wRktHDIIZJw2dwaOZ077LtWDYrLpjS0XS"
    "2m2UNQIyUhS0jBfUkboP2QOAHtPM1gT0RLfHMi5zI0JoDJckupbHxNcdX/pRa5uqFNRHXoyTw/MBMcfugn41Vl21zq28ylPyJq99"
    "RzvklxX3lknyr5oo/RVi9XIZayQNJzNruPy+a747QYfRtsJS8/8AS0/E7o8F2nqPbBs7060tXyg9dHE9kRO6373F4HlmqQ1d0obj"
    "KcVF000zbGDwLrCOudx9tWAP2RXPzzdxnOdZKW8+v6ziio/Ggm0yVfozXoeEeiekp7Oka6R3Xp4aeSyKvbOoflSRbo5u9o/IDwPa"
    "rWg7a7w0rfVq66oUTk9akrH8ak0PbrNKQHdZNn/axz/w1Qos8nP9WrypYs0rsQryrfl9G1PNrCfBv0RQ7d4ozJ0bHdod/wBy6HTt"
    "uWpPHV1s97JH+GkO7amNz85rKOP9iwsn4Jrn5Nlln6CqeRYJaj8w1JT+iqC9xCT3D6K4PSFiVvZp4/B3/crhn7YrIrKnLvd7gfqt"
    "slIP3yK1D+2+S22W7LYGGlHk9NcLp+4ndHmTUBZ0zIVzSfKtpF0i4ojKTXf4J6PZqUgwQ2VOp2vx6tG41wYOTRbzNz5o7prLUmpV"
    "pF4ur8hoHKWMhDSPYhOEjypcILWoYQTW6gaNWSN1hSvdU7sOzO8TmeuagOJYTxU8obqEjxUcAederYZg0lE0OqnhoCy4cNq5n9JM"
    "Tc6k/UqK25K8ABqpbbrc9IIwg49lbpUHQum0f+ttQMyn084tsT6Qv2FfBA8zWpuG1ZqC2WdK2SNAxwEqWRJf9oBAQn3JPtrpH1rn"
    "M3YW5czkP17gVvxTQ0jN1zrlTWBplMa3C4XN1iDEHORKWGke4n5x8BmhVFXjVN1vM8y7rcJE18/TfcKiPAZ5DwFCslzmk3klN+oZ"
    "ef6Ks/Hmg+yFUFChQr5lXnKFChQpwkhSqTRinSR0KFCnCSVQohR06FChQoU4SRijpIpVOmKMGjpNGDSQkJQNHSaMGiTJQNHSaMGi"
    "TWR0YNFQpJkqjBogaFEmslg0eaRmjBokJCWDSs03mjzThCQl5pQNIzQBogmS80rNIoU6aycBpQNNZpQNEhKczR02DR5ogmITgNHm"
    "m80YNEgsnQaMGm8mgFU4TWTwVR58aaBowqiCEhOg0rNNb1HvUQTWToVSgqms0M0QQEJ8Ko96mAqlBVECmsngqlZ8aZ3qUFUQQ2To"
    "VSgqmd6j3vGiBQkJ/eo8+NMBVKCqMFCQngqlb1MBVKCqcFCQnwulBVY4VSgrxowUJCyN6jCqxwrxpW8aIFDZZAVRhdMBdHv0YKEt"
    "WU2vC62bDjZA3iR8a0qF4VWY0741NGLqvK24W9baCx6ikq8AeNLVFOOKSPaK1jT/AC41sGZjiRhLih4ZrRh3hosyRrhokqhq7BTK"
    "mHE8hW1bm7wG+htXux+FPBcZfzmyPYa04272oVY1D26haViRMhvh6K86w4OS2lFB8xUogbTtY29IQbn6W2PoTWkvDzIz8awvRYbn"
    "Jwp+0n+VNrtTSh6rrZ9+KsepCTUX7QkKxh94KaQtt8hsAXLTFvkY+lHdcYPx3hWVL2n7Ob6WzfdITw4gbqXEqbeKRnPA+oedVs7Z"
    "FlPqpJ9nGsJ20uo5pUPaKH8Ocw3aLd5RD1Z+YyPUr1/LDQDtqamRplyjRnlLXhcFSwF5wrO6s8eAqKXWNsV1BfFXK564et0paEpU"
    "poyI+/gAAkFpQBwB21A7RLcgR3rfKyYjx3wcZ6pzGN7HcRwI8AeyovqBnddU1IBSFcULSeB8Unkaer3mQZk36/qgw+iaychpI5Ec"
    "R4cF0tF1Jswb00iyxdo9sCG4noiZapSkSAN0pDm8Wx64znPeKVpGVpGwIkIj7Z42onH9zcTc7o2CzjOd3jnJyM+yuN5C3o6yC8HE"
    "9+cHypr5WWE7vpTiR3bxrm5Me3HgvGbV0DMB9ghrzY56D6XXdF/XqG9W2O1p7ada7Q8l3eK0z2X0uo3SN0pK+/BrFs1i1xHElOod"
    "TQ78hwoUyu3sJQoEb29v7p9bmMc8ce+uGV3FsnJys+IpKbqtpW8wlSFDkUqKT8KjG1MbJRJbwU34A8x9HveWfjddj6w01cpt/D7u"
    "zaBqBhTCEqkvS1wJYUkbu6SSkKAATg8eHDsppvY9o642Ru5Jtl8sMwsF52G6+maGSASU7o3VK5cMKOeFcr27aRru0LCrVqq8Q8cg"
    "1Mcx5FWKmFp6RG1qAtIevzd0bH0LhFbd/eACvjViLaeB77hrs/AfD4IZMFqmsDWOGXWc/irx01oa6ybLG1Domfa75bHs9W5Dyy/6"
    "pwoFp0BWQRggE1cuzHVrK2punLxICpEFXWuQ3gUrDS/VcQpJwR2/ernvTPSYtk1gw9Z6MebDgKVyLQ8Sg73BRLS+PaeSs1bOh7jZ"
    "bu1CXorVke9ts5acj3pe/OaZPJKFqAc9X6p3ge/IBroTiUeI05hkIPI2sR96aBc/U0klO7eLSDft8wuTtrFrZ0NtXvmlVqckCBKU"
    "hh1WVdYyrC2lZPe2pBqAOXlRzuM49prqLpT6CXPdsGuGASXUKtE7CcYcaG+yT7W1KT/1Vc4J0w7vesnzrjaimxCV5DNL8l2FNUUp"
    "ia92pF1pVXSSrluJ9gplUuUv9Ir3VLGNLoyN9CfOtpH01BGN9PlSi2dr5vefZG/FKaPQKvgmS52OK86dbt0xw+qyryq1olisbeN9"
    "LvuArfxLXphPz1uJ9refwNbNNsKX5yyrNn2mbH7sZ8FSrVgnukYbV5VsGNHznCMtK8qvSLB0sCMTEJ+22ofwrbMQLEo/mp8L3uBP"
    "41u0+wlC3OR91i1G2UrdIyO4qiY+gZSyMtmtvG2cOqAKk4FXe3Z2VI3mFsOD9R1J/jTptEhKM+jOEeCCa3KfZfCYvy3WNNtlUP0N"
    "lUDGzuOgjrE/Cti1omA0ODIJqxlxFNn12HB7UkfwpoSY0Y5NuYdI/tSojyBFa8eF0MIvHCD4fNVxjtTObF6gStLx0g4YSPdRNaV6"
    "9wIYjKcUfotpKifcKnx1VIjcIlvtTBH0kwW1nzWFUlzaNq9LJbZv0+On6sZQYH7gFUaqCf8Ak07O95HkI3fFaENUD78ju5t/i4LR"
    "wNk2sJ4Bg6RvLwPJSYawnzIAresbA9eOkGRaYcBJ7Z09hnHu3ifhWhuGrtRzc+l3i6yM/wBrKcX+JrRSbpOX84OK+0c1gVNDjDv4"
    "csUY/wD1Pf59Kz4LRinpfzNe7+5rf/a5WS3sGDBzetfaPt+OaUylPqHkkD407/ks2UW/Buu1qK4rtTEjoHkVLV+FU+7NmknDQrCd"
    "fuCzxAHvrAqcExeT368/2xMb/wCrfPmtWKrpG6U/i8n4AK8m7R0e7dgSNR3K4AfVeKc+5DP8ayk33o3QMdXZ35ZH9smW9nzcSPhX"
    "PS/TTnLlMLbknmusWbY6WX+LWTnscG/Bq0Y8XYz3IGd4J+a6T/yt7FbWtKrZoaIsp5EWVpR83Vqpz/lNabhLItmlJjA7PR2Ikf8A"
    "uozXMZYePNZpsxnf7Q1mSejukf8AxXSP/wBTyforbNoZW+6xg7Aul3elY8vITY7uR2Bd0KR5JFa9fSfmKPDS7K/9vOcXXOxir7Vm"
    "i9EVj5xqt/wyws6wk9rnfVTjaaqGjh4D6Loc9Jy7AfmNMWds96lLVRHpS6tSMNWqyNj/AGSj/GuefRlDtNGY6vrGoXeizCnf/bjx"
    "cfmpRtVVcXeTfor9c6UuvjwbNpaH6sbP4msN7pQbSFjCLrCa+xET/E1RhjK7zSfRscSTUP8Awown/wDFZ3gH4p/2pqT+dXHI6Su1"
    "BwEflMpH2GED+Fax7pD7UHcj8sZqfshI/hVXGNkU2Yx7Klb6LsMbpSx/4N+if9pqk/nPirDf27bSXDletbt7nAP4VgPba9oi/wD8"
    "aXkex/FQdUXPZTSonHlUn/DihbpTs/xb9E42kqT/ADHeJUtd2ua+cOVazvZ/7UqsJ7afrZY9bVt6P/a1/wA6jhh0gwgaf9gKZukL"
    "f8R9Ef7RVH/iHxK3D20TV7nBep7yr2zHP51hua51Ov5+obsfbLc/nWCYQ7qSYKe6n/YeJukY8An/AB+c6vPiU+vWmolHjfLofbKc"
    "/nTX5YX8E/8Arq5f7yv+dNmAnuFJNvR3Uv2MaPyDwS/HZv6z4lO/ljqAcPlq5/705/OlDWmoUjAvdz/3pf8AOsf5PR3URgJ7qY7G"
    "N/oHgjGOzf1nxWejXepUnhfbp/vTn86yEbQdUA5GorsP+1ufzrT+gpA5UfoSe6gOxUZ/IPBGMfnH5z4lSBvaRq5J9XUt3H/a1/zr"
    "NZ2o61QRuarvKf8AtSv51ExDSOynBGSKA7DQnWIeAUrdoZ//ABD4lTlna/r5sAJ1jegP/mlVnNbato7eCjW1698gmq79HodTjtoH"
    "bAUp1hb/AIj6KUbQz/8AiHxKtNnb3tOa+bre7+90H+FbKN0jdrLJ4a2uBH6wQfxFU6GP1qUGj9aoHejqjdrTt/xH0UjdoZuLz4q9"
    "WOk9tbbx/wDa1ax3Ljtq/hW4idKzaojG/eoTv+0gtmudA2v61OJCx9Kqr/RnRu/kN8ArDcecdbHuC6ii9LXaEjHXpsb/ANuCB+Br"
    "fQulzqTh6XYLA8fBpaPwVXIyVOD6dPIfdHJz41Rl9FlI7+UPNWWY406tHgF2tA6WLjpAkaPtJ+w+6j+JqVW3pM2STj0vSrTf+ymq"
    "/imuCWp0hGD1nxrYMXmS3+lV51mT+iiL8jLffWrceK07vfZ5kfAr0UhbfNDvNAvQZjOeYRJSofgKXM2pbHrmjFytJkA8y9GZcPnz"
    "rz3b1LKSP65XnT41TMx/XK86oj0VSg5HyA+ACnFZRXu1pHY4/VdvTn+jhdcl2I/CJ7WWlox7kqI+FRWfs/6P1zUowtdvwSeQkx1K"
    "A9+6K5JOppv9so++k/lRNB/rl+dX6f0Z10RvDM5vefgTZS/icWm87vIPxBXRdx2EaEmkmzbUdLuZ5JlOqYPxBqLT+jVfncm03LTl"
    "zHYYd3YUT7lEVTK9UTiOLqz7TSfykln6VdPRbJbQQe5U37WX+Baon1dO/UeQ+VlO7r0eNocBCnF6SujiB9OOz16T70E1X130FebU"
    "4UT7XNikcxIYW1/eArNY1lfIigqHdZsZQ5Fh9bf4EVtmtru0ZhO41rW+lH1HJinE+S8iusoMK2iiykEb/wDJn/eqcjaV/P771Xbt"
    "lfQThGfZxrFVAcRneSR7qsaTtI1FPSRc0Wq455mXbGFq+8Eg/GtQ9e4snPXactiSfpR+taPkFkfCuyoaOt0qIB/a6/xDVVfSwn3X"
    "eI/3UOEUg8U0tMb9Wt44qO6vKIZbHcHN78RQSy2T80j4109NhgdqLKD1QcCtMIw+rSQyM4ANSFMJtX0wPaKcbtjP9sjyNajMEvoi"
    "9RcdFHUx1K+j50pMVYHEVKE2poj54PspwWtjH/nVtmB2UjcMeVFxFPcaWIaj9E1KBbYwPEqpYt8cdqj7qsNwUcVK3CnKLCIvewEE"
    "Uv0A/SSr31KkwmB9An2mliIz/ZCpRhDOKmbhRUTEPdGA2qlCG8pJCW0+dS0Q0HkyPKnkQVn5rHkmn/C4hxU7MIJ4qDqskpw/Mznu"
    "pA0o+4sFScVYjdqmL4JYX5Vls6bujp9WKsg+FUZ9n8Ok/i596mbgTSbm6rxrSLKRla/hWa1p2MgfNB9oqx2NDXl8gJiqJNSS27Hd"
    "WTwCzZ5jgPahlR/AVW/DsFpczuhXWYTGzUAKn27M0kcG0/drITam/wCyT5V0BE2C3llIXdksW9HMqmSG2APvqFbFrZts6tSs3vaD"
    "ptkjmhuX6QrybCqH8WwlmUQ3v9Iv8LqYU0DePhmudU2lKuAjA+wVkNabkvKCW4K1Z7k10Qq6bALCnDl5n3VafowYBSD+04R+Fa6X"
    "tw2Y2lpSbBs7dlOD5rlzm7o+62n+NP8Aikkn8Cice0Bv/qsnLYB+U+Q+NlT0XZ7eJBG5bljPempXaNiGqLmcsWt9Y7VIaJA9p5Vl"
    "XLpL6sO8mx2/T9jT9EwoCFrH7bu+ar3UW1vWepN4XrVF1moV+jckq6sexAISPKn9YrtXdHGO0uPgAB/5lA6qp49Gj4/firPXsosF"
    "iBVqnV1jtZSMlp2Wlx3/ALtreV8KwX7xscsSSGFXi/vJHDqGUxGj+25vKx+yKol+9rUTg49la925uL+l8arS1sbf407ndQs0eVz/"
    "AOZVJMY3fcy7Fclw2vejpLenNO2i0JHzXVIMp4ftOeqPckVBr7rm+X1zevF5mTQOSXnSUp9ieQ9wqFrluKzxrHW6pXM1nyY3FFnC"
    "wA89T4m581mzYnLJqVt37sojAVwrXuz1qPOsQknnSKxanGZ5TmVQdK52pT5krJ50KZHOhWeap5zJUdyozQoUK8lsstChQoUrJIUB"
    "zoUKdJKoUByoUk10KUKTQokrpVCk0KSZKoxSRR0SYpVCk0YNJMlA0dJoZxRIUrOKVSaFOEkrOKVmkg0KdMUqlA03SqdMlUKTQogm"
    "KXmjBpANHToSl5o80gGjokycBo803mjzRBCnM0KTmhThMl5o803SqIJkvNKzTWaMGnQkJ0GjzTeaMGiCFOA0eabzRg0Sayco803m"
    "jpwmsnAqlb1NZowaIISE7mjBprNGDRBDZOg0rNNZo80QKYhOhVHvU1R5ogUNk7vUrepmjzRAoSE9mjBpnepQVRAoSE7vUoKpnNGD"
    "RAprJ4LpW9TINHmiBQ2T28KMKpkGjCqIFCQnwrjTyHCO2sQKpQVU0brIHNutgh8jtrIRKI7a1IX40sOY7avRzkKB0IK3aJuOZrIR"
    "cPHFR7r6MSFd9Xo62yrupAVJRc8duaP5WUPpGowZKh20hUlf1qtNxMtQfh7SpR8rkfS+NJN6cxwWfOoqZKu+kmSrvp/xhyMYazkp"
    "M7enz+kP41qp1zmvNKa30KQeaFoCgfdWt9KxzNNqlZ7agmxJ0jd0uU8VE1huGrSzoLjrhUEpT4JyBWuNveB+aTUlU8knjTZW2e6u"
    "Znw2CR28tuOqe0Wso76E6PoUpMRfag1vipvngUW8jsAqEYbE3RS+tuPBaluOlJ4tZrPZdYb/AEOKfygjHCi3UE9lW44BH7qhfLv6"
    "rIansp+gB7q2UO8JYkNvx3FNPNnKHEKKVJPgRxFaYIbp1KWu6tCGolZoQqkkMbhmFZ182u601VopjS17vAmW9p9EjK2k9ataEqSj"
    "ecxkgBSuHjUS9JHfWkDqED1eFH6Tjkqr7K3dCp+qACzdFuvSsUYmkdtaIyT30PSfGj/EjwKf1QLfCeR9KnE3Mj6VR30nhzojJPfR"
    "jFHDihNEDwUoTdyPpU6m8qx8+oj6Se+h6WodtTNxp44oThrTwUxF5I7RTreoXW/mPLTj6qiKhHpau+h6WrvqZu0Eg4oDhTDqFP06"
    "tnp+ZPkD2Oq/nRnWV0B43B8+1efxqvjMV2KNEZajzJqT9o380H4JCdWjwU+Or56s70on2hJ/hTK9UyzzdSfahP8AKoN6WrPM0PSl"
    "Y+cab9o5OaMYNCPyjwUzVqWSfpNn9gU0vUT6uYb+7UP9KVnnQ9KV31GdoJD+ZSDCoh+VSlV8WeYR5U2q8Z+r5VGDIPfRekHvqE44"
    "88VKMOYOCkpuwP0U0Xyik80io16Qe+h6Se+g/GXcUfqDeCknygj6g86SZ6PqjzqO+kq76L0lWOdL8YKcUIUh9NbPZ8aV6azjik1G"
    "/STnnQ9JV304xhP6iFJPTGO5VKEuP273lUZ9JV30PSVZ51K3GRyTGhUoEiKe1XlQ62Kfpke6oz6WodtD0xX1jVluMx8WhN6ieaku"
    "/GP6UeVFvRcf1yajfpau80PSj3mpRjMP9IS9SPNSMmL/AG6KbIjnk8jzqPGUc86IyjjnTnGYf6QiFE7mpB1bJ5Oo+9QLCD9NJ94q"
    "Pelqzzo/TFd9D+MU51Yi9UfzUg9GHeD76Ixa0Hpqu+lCYe+j/FaU/k8/0S9Vk5rdmIojgnNJ9DX9Q+Vaf01WeCj50tM5f9orzNE3"
    "EKQ6t80vV5BxW09DX9U0XoSz9E+Va8XBwfpFeZpYuTv9qv7xqdtVRHUITFKsz0JQHzTRehq7qxvlN4D+vX50PlN7+2X50XT0HWl0"
    "cqyPRVd1D0RXdWOLo9n+tVSvlV0fpDS6Wh60ujlTxirAzSDGXnkaQbs//afAUXyq9/aDyFP0lAeJ++9OGShOejK7qL0ZfcaSLs79"
    "cfdFKF2d+sn7oog6h5n770t2VDqHB2GgGnO40oXdzvR9wUDd3P8AV/cFSD1E/mUjTIEOpd7QaUGljsNF8sOdzX3BRfLDhPENfcFF"
    "u0P9SsMlcE6EuA9tOjrPGsU3hfc39wURvDn+r+6KRZQf1K5HMeKzQlzxpQS5ntrX/LL4Pqqb+6KP5blD6aPuCkPw8cVdZOOJWyCH"
    "Ce2lhlw8eNasX2X/AGiPuClDUEz+1T9xP8qmbLhwVpk8fG62gYX3UtMZfdWp/KCd/bgfsp/lShqK4DlII/ZT/Kp2VuGt5+X1VptV"
    "F1/fetyIa+6nEwFnsNaUamuY/wBMUPcP5UoapumeE90e8fyqduKYcOB8lO2rg43++9b5Ftc+qadTaXSOCD5VHhqq7j/nJ/3KoflV"
    "dxyucn3OGphjVAOCmFbTcipOiyyDyZWf2TWQmwTCOEd37hqIHVV3PO5y/wDvlfzpJ1Lc1/OuMo+15X86MY/RjQKRuIUw/KfFTlGm"
    "56uUV37hrJb0rcyeER33jFVwb/NPOY+fa4r+dIN5fVxU+s+1RNN+0dONPvzUgxSmH8s+P6K1EaUufa0hP2nEj8TWQ3pZ8cHZUJsf"
    "rymx/iqoPlVf16T8qrxzFA7aiMaHy/VGMZhGkfn+iuhGm4STh6/2Vv7U5v8AgTT4s2mWhh/VtnH2HlL/ALqTVIfKq/rUfyo59c1X"
    "dtMw6vPdb9UX460e6wK8UxtBtf12rGFf7KO6v/CKyETdmEbBXebi8e5qAf8AEsVQvyqv6xojdVnhvGoX7QxHWR3iPon/AB93BoXQ"
    "TesNl0UepAvskjvQy0D5qVTn+VLQkYj0XRUt7Ha/cEp+CW/41zubmv61J+UV/WNVX41SO965/uPyIQHH5Cui1bb7Sx/mOz+xp8ZL"
    "77x+CkimV9IO/tpxBsumIXcWralZHvcKq55+UVn6RojOUfpGq7sWoOMQPaSfiSojjUh1KvaT0g9orjZQ3qVcVJ7IcdmPj7iAajs/"
    "a1rK4gidq29SUn6Ls1wjyziqoMxZPzjRekq+tQjHaeP+FC1vY0D5KI4rJwU2f1M+6srceUtR+ks5PxrEXfnTycPnUT9JV2qovSD3"
    "0n7VSkWBQOxKV2rlInLw6r6ZrFcuTivpGtN13DnRF7xqhNj8r/zKu6qe7UrZKmLP0qaVIUe01g9b40Ot7zWbJijnalR9ISsou550"
    "krrH6zxot/xqq6tJS3lkdZwpO9TG/wCNGF1C6quldPb3GgVUyF0N+ojUJ7p5KuNCmQvjQpvWErrQ0KFCvPlloUKFCkkhQoUKSSMc"
    "qOhQpIShQoUKJJChQoU4SQHOlUKFOmKFChQpwmSqFChSCFGKOhQogkhSqFCnTFCjFChTpkdChQp0xQoxQoUSEo6MUKFOEyOjBoUK"
    "IJijpQ5UKFOmQoxzoUKJMUdChQpwhKMGjoUKJMjBo80KFOEKVRg0KFGEkdChQp0KVQoUKIIUYOaUDQoUSFHRg0KFEExSgaOhQoky"
    "FGDQoUQQo80oGhQokKMGjzQoUSYpVGDQoUSEo6PNChRhCjzRb1ChUgKVkN7xois99ChR7xSsklZ76QVnHOhQpbxRAJBUaQpfChQo"
    "C4qRoTRUaQpR76FCoy4qVoTRUc0RKqFCo7lShEVKoZVQoUO8U6G8qlBZoUKIOKYpQWR20fWGhQo94obBDrD30OsIoUKW+UrBAOHt"
    "odZQoUQeUrBF1hob5xQoUt8p7BEVHvot44oUKbeKcBDeNDeNChT7xSsgFeNFveNChS3ilZFvUW8aFCmLiishvUCqhQpbxSsiKuNF"
    "vHNChS3inAQ3jRb1ChTbxT2R71FvGhQp94pWQzRE8KFCnDikhk0M0KFPvFOiKjRZOaFClvFJDJ76G8e+hQp98p7Iio0RVQoUt8og"
    "EWTQye+hQpb5SshvGhvmhQp98pWR7xFDrDQoUhI5PYIdYe+h1h76FCjEruaawR9YaHWHvoUKLpX80t0IdZ40XWHPOhQpdM/mluhD"
    "rT2Gh1pHbQoUumfzSsEOtNH1poUKITv5pboQ61XfQ61VChRdM/mluhDrVd5odarvoUKXTv5pboRdcrvoutV30KFMaiTmiDQi61Xf"
    "Q65XfQoU3rEnNEAj6499Drj30KFL1iTmjSuuOOdDrjQoUvWJOaJAvHvodce+hQpvWH80V0fXHvodcrvoUKXrD+acFDrj30fXHvoU"
    "Kf1h/NEh1x76LrT30KFMZ380rodae+h1h76FCg6Z/NK6LrD30OsNChS6V3NOj6w0fWGhQpuldzTgodYTQ3z30KFN0ruaK6G+e+h1"
    "h76FCl0ruadH1ho+sPfQoUuldzT3RdZR9ZQoUuldzT3RdYaPf8aFCh6RycFDfOaPfoUKbfcnuhv+NHv0KFNvlEChv0N6hQpbxTgo"
    "wocqPe4UKFOHFECgFcaFChS3inX/2Q=="
)

class Btn(tk.Canvas):
    """Скруглённая кнопка с градиентом и бликом (замена ttk.Button): те же command=, text=, config(text=...), pack/grid."""
    KINDS = {                       # верх, низ, текст, контур
        "blue":   ((70, 140, 255), (10, 70, 190), "#ffffff", (8, 45, 130)),
        "green":  ((90, 215, 70), (25, 135, 25), "#ffffff", (15, 95, 15)),
        "orange": ((255, 190, 60), (230, 100, 0), "#ffffff", (160, 70, 0)),
        "purple": ((175, 110, 255), (95, 40, 190), "#ffffff", (65, 25, 130)),
        "red":    ((255, 100, 95), (190, 20, 30), "#ffffff", (125, 10, 20)),
        "navy":   ((70, 95, 200), (18, 32, 110), "#ffffff", (10, 20, 75)),
        "gold":   ((255, 238, 110), (245, 180, 0), "#4a2a00", (170, 110, 0)),
        "white":  ((255, 255, 255), (214, 230, 248), "#10244a", (140, 180, 230)),
    }
    _cache = {}
    H = 34

    def __init__(self, parent, text="", command=None, kind="white", width=None, **kw):
        try:
            bg = parent.cget("background")
        except Exception:
            try:
                bg = ttk.Style().lookup("TFrame", "background") or "#f0f0f0"
            except Exception:
                bg = "#f0f0f0"
        super().__init__(parent, height=self.H, bg=bg, highlightthickness=0, bd=0, cursor="hand2")
        self._text, self._cmd, self._kind, self._minw = text, command, (kind if kind in self.KINDS else "white"), width
        self._state, self._hover, self._press = "normal", False, False
        self._font = ("Segoe UI", 10, "bold")
        self._img = None
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<ButtonPress-1>", self._down)
        self.bind("<ButtonRelease-1>", self._up)
        self._draw()

    def _measure(self):
        try:
            import tkinter.font as tkf
            w = tkf.Font(font=self._font).measure(self._text)
        except Exception:
            w = 8 * len(self._text)
        w += 34
        if self._minw:
            w = max(w, int(self._minw) * 9)
        return max(w, 60)

    @classmethod
    def _pill(cls, kind, state, w, h, hover, press):
        key = (kind, state, w, h, hover, press)
        im = cls._cache.get(key)
        if im is not None:
            return im
        from PIL import Image, ImageDraw, ImageChops, ImageTk
        S = 3
        top, bot, _, edge = cls.KINDS[kind]
        if state == "disabled":
            top, bot, edge = (225, 225, 225), (190, 190, 190), (150, 150, 150)
        if hover and state != "disabled":
            top = tuple(min(255, c + 28) for c in top); bot = tuple(min(255, c + 22) for c in bot)
        if press:
            top, bot = bot, tuple(max(0, c - 25) for c in bot)
        W, Hh = w * S, h * S
        g = Image.new("RGB", (1, Hh))
        for y in range(Hh):
            t = y / (Hh - 1)
            g.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
        g = g.resize((W, Hh))
        mask = Image.new("L", (W, Hh), 0)
        ImageDraw.Draw(mask).rounded_rectangle([0, 0, W - 1, Hh - 1], radius=Hh // 2, fill=255)
        img = Image.new("RGBA", (W, Hh), (0, 0, 0, 0))
        img.paste(g, (0, 0), mask)
        d = ImageDraw.Draw(img)
        d.rounded_rectangle([0, 0, W - 1, Hh - 1], radius=Hh // 2, outline=edge + (255,), width=S + 1)
        gloss = Image.new("L", (W, Hh), 0)
        ImageDraw.Draw(gloss).rounded_rectangle([S * 3, S * 2, W - S * 3, int(Hh * 0.48)], radius=Hh // 3, fill=70)
        gloss = ImageChops.multiply(gloss, mask)
        white = Image.new("RGBA", (W, Hh), (255, 255, 255, 0)); white.putalpha(gloss)
        img.alpha_composite(white)
        ph = ImageTk.PhotoImage(img.resize((w, h), Image.LANCZOS))
        cls._cache[key] = ph
        return ph

    def _draw(self):
        w, h = self._measure(), self.H
        tk.Canvas.configure(self, width=w, height=h)
        self.delete("all")
        try:
            self._img = self._pill(self._kind, self._state, w, h, self._hover, self._press)
            self.create_image(0, 0, image=self._img, anchor="nw")
            col = self.KINDS[self._kind][2] if self._state != "disabled" else "#7a7a7a"
        except Exception:                                       # нет Pillow — простая плоская кнопка
            self.create_rectangle(1, 1, w - 1, h - 1, fill="#e8e8e8", outline="#999")
            col = "#000000"
        self.create_text(w // 2, h // 2 + (1 if self._press else 0), text=self._text, fill=col, font=self._font)

    def _set_hover(self, v):
        self._hover = v
        if not v:
            self._press = False
        self._draw()

    def _down(self, e):
        if self._state != "disabled":
            self._press = True
            self._draw()

    def _up(self, e):
        was = self._press
        self._press = False
        self._draw()
        if was and self._state != "disabled" and 0 <= e.x <= self.winfo_width() and 0 <= e.y <= self.winfo_height() and self._cmd:
            self._cmd()

    def configure(self, cnf=None, **kw):
        if cnf:
            kw.update(cnf)
        redraw = False
        if "text" in kw:
            self._text = kw.pop("text"); redraw = True
        if "command" in kw:
            self._cmd = kw.pop("command")
        if "state" in kw:
            self._state = "disabled" if str(kw.pop("state")) == "disabled" else "normal"; redraw = True
        if "kind" in kw:
            k = kw.pop("kind"); self._kind = k if k in self.KINDS else self._kind; redraw = True
        kw.pop("width", None)
        if kw:
            super().configure(**kw)
        if redraw:
            self._draw()
    config = configure

    def cget(self, key):
        return {"text": self._text, "state": self._state}.get(key) or super().cget(key)

    def state(self, spec=None):
        if spec:
            self.configure(state="disabled" if "disabled" in spec else "normal")
        return ()


class BannerBar(tk.Label):
    """Золотая надпись «Video Translation» на красном баннере со знаком PANACEA UNIVERSAL: подгоняется под ширину окна."""
    def __init__(self, parent):
        super().__init__(parent, bd=0, bg="#050515")
        self._src, self._bw, self._job, self._ph = None, 0, None, None
        try:
            from PIL import Image
            self._src = Image.open(io.BytesIO(base64.b64decode("".join(BANNER_PNG_B64)))).convert("RGB")
        except Exception as e:
            log("баннер: %s" % e)
        self.bind("<Configure>", self._on_size)

    def _on_size(self, e):
        if self._src is None or abs(e.width - self._bw) < 3 or e.width < 100:
            return
        if self._job:
            self.after_cancel(self._job)
        self._job = self.after(120, lambda: self._render(e.width))

    def _render(self, width):
        try:
            from PIL import Image, ImageTk
            self._bw = width
            h = max(40, int(self._src.height * width / self._src.width))
            im = self._src.resize((width, h), Image.LANCZOS)
            cap = 170                                              # баннер не выше 170 пикселей: остальное место — кнопкам и настройкам
            if h > cap:
                nw = int(self._src.width * cap / self._src.height)
                small = self._src.resize((nw, cap), Image.LANCZOS)
                im = Image.new("RGB", (width, cap))
                pl = (width - nw) // 2
                if pl > 0:                                         # по краям — продолжение крайних столбцов, плавно уходящее в тёмный фон
                    import numpy as _np
                    dark = _np.array([5, 5, 21], dtype=_np.float32)

                    def pad(col, w_, left):
                        a = _np.asarray(small.crop(col).resize((w_, cap)), dtype=_np.float32)
                        k = _np.linspace(0.0, 0.92, w_, dtype=_np.float32)         # 0 у картинки … почти фон у края окна
                        k = (k[::-1] if left else k)[None, :, None] * (-1) + 1.0
                        return Image.fromarray((a * k + dark * (1.0 - k)).clip(0, 255).astype("uint8"))
                    im.paste(pad((0, 0, 1, cap), pl, True), (0, 0))
                    im.paste(pad((nw - 1, 0, nw, cap), width - nw - pl, False), (pl + nw, 0))
                im.paste(small, (max(pl, 0), 0))
            self._ph = ImageTk.PhotoImage(im)
            self.config(image=self._ph)
        except Exception as e:
            log("баннер: %s" % e)


# ---------------------------------------------------------------- цвета и стили окна (по оттенкам баннера)
THEMES = {   # ключ: (название, тёмный: фон, панель, поле, акцент; светлый: фон, панель, поле, акцент)
    "ocean":    ("Океан (как баннер)", ("#0a1236", "#121c52", "#1c2a78", "#ffd400"), ("#e9efff", "#d6e1ff", "#ffffff", "#1f4fd8")),
    "violet":   ("Фиолетовый",         ("#180c36", "#25134f", "#34207a", "#ffd400"), ("#f1eaff", "#e0d4ff", "#ffffff", "#6a2fd0")),
    "emerald":  ("Изумрудный",         ("#07241a", "#0d3626", "#15513a", "#ffd400"), ("#e8f8ef", "#cfeedc", "#ffffff", "#117a46")),
    "crimson":  ("Красный (PANACEA)",  ("#2a0a10", "#3c1018", "#5a1822", "#ffd400"), ("#fdeceb", "#f6d3d0", "#ffffff", "#b3121f")),
    "sunset":   ("Закат",              ("#2b1707", "#3d2209", "#5a3510", "#ffd400"), ("#fff3e4", "#fbe0bb", "#ffffff", "#c25a00")),
    "graphite": ("Графит",             ("#16181d", "#21242b", "#2e323b", "#ffd400"), ("#f0f1f3", "#dfe1e5", "#ffffff", "#2b57c9")),
}
THEME_LIST = [(k, v[0]) for k, v in THEMES.items()]

def theme_palette():
    dark = bool(CFG.get("dark", True))
    t = THEMES.get(CFG.get("theme", "ocean"), THEMES["ocean"])
    bg, panel, field, accent = t[1] if dark else t[2]
    return {"dark": dark, "bg": bg, "panel": panel, "field": field, "accent": accent,
            "warn": "#ffc83d" if dark else "#9a4a00", "fg": "#f4f7ff" if dark else "#101828", "dim": "#b9c6ee" if dark else "#3a4660"}

def _theme_walk(w, pal):
    for c in w.winfo_children():
        try:
            cls = c.winfo_class()
            if cls == "Toplevel":
                continue                                            # субтитры, подсказки, плашка — свои цвета
            if isinstance(c, BannerBar):
                continue
            if isinstance(c, Btn):
                c.config(bg=pal["bg"])
            elif cls in ("Frame", "Canvas"):
                c.config(bg=pal["bg"])
            elif cls == "Label":
                c.config(bg=pal["bg"], fg=pal["warn"] if getattr(c, "_warn", False) else pal["fg"])
            elif cls == "Scale":
                c.config(bg=pal["bg"], fg=pal["fg"], troughcolor=pal["panel"], activebackground=pal["accent"], highlightthickness=0)
            elif cls in ("Checkbutton", "Radiobutton"):
                c.config(bg=pal["bg"], fg=pal["fg"], selectcolor=pal["field"], activebackground=pal["bg"], activeforeground=pal["fg"])
        except Exception:
            pass
        _theme_walk(c, pal)

def apply_theme(root):
    """Цвета всего окна: фон, текст, поля, списки, ползунки. Вызывается при запуске и при любом изменении оформления."""
    pal = theme_palette()
    bg, panel, field, accent, fg = pal["bg"], pal["panel"], pal["field"], pal["accent"], pal["fg"]

    def S(fn, *args, **kw):                                     # одна неудачная настройка не ломает остальные
        try:
            fn(*args, **kw)
        except Exception as e:
            log("оформление: %s" % e)
    st = ttk.Style(root)
    S(st.theme_use, "clam")
    S(st.configure, ".", background=bg, foreground=fg, bordercolor=panel, lightcolor=panel, darkcolor=panel, focuscolor=bg)
    S(st.configure, "TFrame", background=bg)
    S(st.configure, "TLabel", background=bg, foreground=fg)
    S(st.configure, "TCheckbutton", background=bg, foreground=fg, indicatorbackground=field, indicatorforeground=accent)
    S(st.map, "TCheckbutton", background=[("active", bg)], foreground=[("active", fg)],
      indicatorbackground=[("selected", accent), ("!selected", field)])
    S(st.configure, "TEntry", fieldbackground=field, foreground=fg, insertcolor=fg)
    S(st.configure, "TCombobox", fieldbackground=field, background=panel, foreground=fg, arrowcolor=fg,
      selectbackground=field, selectforeground=fg, insertcolor=fg)
    S(st.map, "TCombobox", fieldbackground=[("readonly", field)], foreground=[("readonly", fg)],
      selectbackground=[("readonly", field)], selectforeground=[("readonly", fg)])
    S(st.configure, "TScrollbar", background=panel, troughcolor=bg, arrowcolor=fg, bordercolor=bg)
    S(st.configure, "TScale", background=bg, troughcolor=panel)
    S(st.configure, "TProgressbar", background=accent, troughcolor=panel, bordercolor=panel)
    S(st.configure, "TButton", background=panel, foreground=fg)
    for opt, val in (("*TCombobox*Listbox.background", field), ("*TCombobox*Listbox.foreground", fg),
                     ("*TCombobox*Listbox.selectBackground", accent), ("*TCombobox*Listbox.selectForeground", "#000000"),
                     ("*Frame.background", bg), ("*Label.background", bg), ("*Label.foreground", fg)):
        S(root.option_add, opt, val)
    S(root.configure, bg=bg)
    S(_theme_walk, root, pal)


class Flow(ttk.Frame):
    """Ряд кнопок, который переносится на следующую строку, если окно стало уже: кнопки всегда видны целиком."""
    def __init__(self, parent):
        super().__init__(parent)
        self._fw = -1
        self.bind("<Configure>", self._on_cfg)

    def _on_cfg(self, e):
        if e.width != self._fw:
            self._fw = e.width
            self.after_idle(self.reflow)

    def reflow(self):
        """Расставляет кнопки по строкам через place(): у grid ширина столбца общая для всех строк, и кнопки уезжали за край."""
        try:
            width = self.winfo_width()
            if width <= 20:
                return                                              # окно ещё не показано: расставим, когда получит размер
            kids = self.winfo_children()
            for k in kids:
                k.pack_forget()
                k.grid_forget()
            x = y = row_h = 0
            for k in kids:
                rw, rh = k.winfo_reqwidth() + 4, k.winfo_reqheight() + 4
                if x > 0 and x + rw > width:
                    y += row_h
                    x = row_h = 0
                k.place(x=x + 2, y=y + 2)
                x += rw
                row_h = max(row_h, rh)
            self.configure(height=y + row_h)
        except tk.TclError:
            pass


# ---------------------------------------------------------------- программа
class App:
    def __init__(self):
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
        global APP_REF
        APP_REF = self
        self.autostart_launch = "--autostart" in sys.argv                    # запуск вместе с Windows: сразу в трей
        self.root = tk.Tk()
        for cls in ("TCombobox", "TSpinbox", "TScale", "Scale", "Spinbox"):   # колесо мыши при прокрутке меню меняло выпадающие списки
            try:
                self.root.unbind_class(cls, "<MouseWheel>")
            except Exception:
                pass
        self.root.title("Video Translation — сборка %d" % APP_BUILD)
        if self.autostart_launch:
            self.root.withdraw()
        sh = self.root.winfo_screenheight()
        if not CFG.get("geom_main_v3"):                            # размер окна по умолчанию обновлён: один раз забываем старый
            (CFG.setdefault("geom", {})).pop("main", None)
            CFG["geom_main_v3"] = True
            save_settings()
        dw, dh = 930, min(972, sh - 70)                           # размер по умолчанию: высокое окно справа, как на образце
        restore_geom("main", self.root, "%dx%d+%d+5" % (dw, dh, max(0, self.root.winfo_screenwidth() - dw - 24)))        # там же и того же размера, как было закрыто
        track_geom("main", self.root)
        self.events = queue.Queue()
        self.engine = None
        self.last_f10 = 0.0
        self.release_job = None
        self.muter = Muter()
        self.muter.recover()
        self.master = MasterMute()
        self.master.recover()
        self.media = MediaCtl()
        self.subs = Subtitles(self.root)
        self.banner = Banner(self.root)
        self.menu = Menu(self)
        self.hk_tid = None
        self.filesess = None
        self.starting = False
        self.views = []
        self.voice_thread = None
        self.voice_cancel = threading.Event()
        self._switch_seen = None
        self._auto_key = None
        self._speed_win = None
        self.pending_local = None
        self._ext_busy = False
        self._ext_wait = None
        self._force_pin = None
        self._model_win = None
        self._model_hint = 0.0
        self.browser = BuiltinBrowser(self)
        try:
            st = ttk.Style(self.root)
            st.configure("D.TLabel", background=BG, foreground="white")
            st.configure("D.TFrame", background=BG)
            st.configure("D.TCheckbutton", background=BG, foreground="white")
        except Exception:
            pass
        try:
            install_extension_files()
        except Exception as e:
            log("расширение: %s" % e)
        self.server = LocalServer()
        self.server.start()
        self.hidden_note = False
        self.log_shown = 0
        self.dl_cancel = threading.Event()
        self.dl_thread = None
        self.pending_update = None
        self.refresh_controls = lambda: None
        apply_theme(self.root)
        self._build_main()
        apply_theme(self.root)
        self.refresh_models_state()
        self.root.after(1000, self._tick)
        self.root.after(4000, lambda: self.check_updates(True))
        self.root.after(6 * 3600 * 1000, self._auto_update_tick)      # тихая проверка обновлений при запуске
        self.root.after(1500, self._bridge_watch)
        self.root.after(6000, self._local_scan)
        if os.environ.get("BABELO_OVERLAY") == "1":
            self.root.after(20000, self._overlay_ok)
        self.bar = BrowserBar(self)
        self.root.after(700, self._bar_watch)
        try:                                                                  # значок окна и автозапуск
            import io, base64
            png = io.BytesIO()
            icon_image(64).save(png, "PNG")
            self.root.iconphoto(True, tk.PhotoImage(data=base64.b64encode(png.getvalue())))
        except Exception as e:
            log("значок окна: %s" % e)
        self.tray = start_tray(self)
        try:
            set_autostart(bool(CFG.get("autostart", True)))
        except Exception as e:
            log("автозапуск: %s" % e)
        if not CFG.get("shortcuts_done") and getattr(sys, "frozen", False):
            self.root.after(5000, self.make_shortcuts)
        if self.autostart_launch:
            self.hidden_note = True
        if CFG.get("br_adblock", True):
            threading.Thread(target=ADBLOCK.load, daemon=True).start()
        self.root.protocol("WM_DELETE_WINDOW", self.hide_main)
        threading.Thread(target=self._hotkey, daemon=True).start()
        self.root.after(50, self._poll)

    # --- безопасный вызов из любых потоков
    def ui(self, fn, *args):
        self.events.put((fn,) + args)

    def _poll(self):
        try:
            while True:
                item = self.events.get_nowait()
                try:
                    item[0](*item[1:])
                except Exception:
                    log(traceback.format_exc())
        except queue.Empty:
            pass
        with _log_lock:
            new = LOG_TOTAL[0] - self.log_shown
            fresh = LOG_LINES[-new:] if new > 0 else []
            self.log_shown = LOG_TOTAL[0]
        if fresh:
            self.logbox.config(state="normal")
            for line in fresh:
                self.logbox.insert("end", line + "\n")
            self.logbox.see("end")
            self.logbox.config(state="disabled")
        self.root.after(50, self._poll)

    # --- F10
    def _hotkey(self):
        u = ctypes.windll.user32
        msg = wintypes.MSG()
        u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)          # создаёт очередь сообщений потока
        self.hk_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        if not u.RegisterHotKey(None, 1, 0x4000, 0x79):          # MOD_NOREPEAT, VK_F10
            self.ui(self.set_status, "Клавиша F10 занята другой программой. Закройте её и запустите Video Translation заново.")
            return
        while u.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
            if msg.message == 0x0312:                             # WM_HOTKEY
                self.ui(self.on_f10 if msg.wParam == 1 else self.on_esc)
            elif msg.message == 0x8001:                           # включить Esc (пока идёт перевод)
                u.RegisterHotKey(None, 2, 0x4000, 0x1B)
            elif msg.message == 0x8002:                           # вернуть Esc другим программам
                u.UnregisterHotKey(None, 2)

    def esc_hotkey(self, on):
        if self.hk_tid:
            ctypes.windll.user32.PostThreadMessageW(self.hk_tid, 0x8001 if on else 0x8002, 0, 0)

    def on_esc(self):
        if self.engine is not None or self.filesess is not None:
            self.stop()

    def banner_idle(self):
        self.banner.status(None)                                  # подсказка остаётся, строка состояния очищается

    def on_f10(self):
        now = time.time()
        quick = now - self.last_f10 < 0.45
        self.last_f10 = now
        if quick:                                                 # двойное F10: полный перезапуск программы
            self.restart_program()
        elif foreground_external_browser(self.browser.profile, self.browser.proc.pid if self.browser.proc else None):
            threading.Thread(target=self.external_flow, daemon=True).start()          # F10 в обычном браузере: перевести это видео
        elif self.engine is None and self.filesess is None and not self.starting:
            self.start()
        else:
            self.menu.toggle()

    def pause_external(self):
        """Видео в обычном браузере на паузу: через расширение (точно) и через Windows (без расширения)."""
        for tid in BRIDGE.external_tabs():
            BRIDGE.send("pause", None, {"tab": tid})
        try:
            self.media.pause_system()
        except Exception as e:
            log("пауза: %s" % e)

    def external_flow(self):
        """1) пауза, 2) ссылка на видео, 3) открыть во встроенном окне и включить перевод в выбранном режиме."""
        if self._ext_busy:
            return
        self._ext_busy = True
        try:
            self.ui(self.set_status, "Беру видео из браузера: ставлю на паузу и копирую ссылку…")
            self.pause_external()
            url = ""
            for tid in BRIDGE.external_tabs():                          # расширение знает адрес страницы точно
                url = BRIDGE.tab_state(tid).get("url") or ""
                if url:
                    break
            if not url:
                url = copy_browser_url()
            self.pause_external()                                       # пауза должна удержаться
            if url and not re.match(r"^[a-z][a-z0-9+.-]*://", url, re.I) and " " not in url and "." in url:
                url = "https://" + url
            if not re.match(r"^https?://", url or ""):
                self.ui(self.set_status, "Не удалось получить ссылку на видео. Откройте страницу с видео в браузере и нажмите F10 снова.")
                return
            self.ui(self.open_external_video, url)
        except Exception as e:
            log(traceback.format_exc())
            self.ui(self.set_status, "Перевод видео из браузера: %s" % e)
        finally:
            self._ext_busy = False

    def open_external_video(self, url):
        log("F10 в браузере: открываю во встроенном окне %s" % url)
        self.stop()                                                     # прежний перевод и прежнее видео — прекратить
        for tid in BRIDGE.builtin_tabs():
            BRIDGE.send("pause", None, {"tab": tid})
        self.set_status("Открываю видео во встроенном окне Video Translation…")
        self._ext_wait = {"until": time.time() + 90, "key": video_key(url), "t0": time.time(),
                          "old": {t: BRIDGE.tab_state(t).get("vkey") for t in BRIDGE.builtin_tabs()}}
        try:
            if self.browser.alive and self.browser._page() is not None:
                self.browser.go(url)                                    # та же вкладка: старые видео не копятся
            else:
                self.browser.open(url)
            if self.browser.proc is not None:
                self.root.after(1500, lambda: focus_window_of(self.browser.proc.pid))
        except Exception as e:
            self._ext_wait = None
            self.set_status("Встроенный браузер: %s" % e)
            log(traceback.format_exc())

    def _ext_wait_tick(self):
        """Ждём, пока видео загрузится во встроенном окне, и сразу включаем перевод (видео на паузе)."""
        w = self._ext_wait
        if not w:
            return
        if time.time() > w["until"]:
            self._ext_wait = None
            self.set_status("Видео не загрузилось во встроенном окне. Нажмите F10 в браузере ещё раз.")
            return
        for tid in BRIDGE.builtin_tabs():
            vk = BRIDGE.tab_state(tid).get("vkey")
            if vk == w["key"] or (vk and vk != w["old"].get(tid) and time.time() - w["t0"] > 4):
                BRIDGE.send("pause", None, {"tab": tid})               # видео ждёт, пока подготовится перевод
                self._ext_wait = None
                self._force_pin = tid
                self.stop()
                self.start()                                            # в режиме, выбранном в меню
                return

    def remember_all_geometry(self):
        """Перед закрытием, перезапуском и обновлением: положение всех окон программы."""
        try:
            remember_geom("main", self.root)
            if self.filesess is not None and hasattr(self.filesess, "win"):
                remember_geom("player", self.filesess.win)
            if getattr(self, "bar", None) is not None and self.bar.win is not None:
                remember_geom("bar", self.bar.win)
            self.browser.remember_window()
        except Exception as e:
            log("положение окон: %s" % e)

    def show_speed_help(self, auto=False):
        """Окно «Не успевает озвучивать»: ускорить озвучку ползунком или приостанавливать видео."""
        if self._speed_win is not None:
            try:
                self._speed_win.lift()
                self._speed_win.focus_force()
                return
            except Exception:
                self._speed_win = None
        w = tk.Toplevel(self.root)
        self._speed_win = w
        w.title("Не успевает озвучивать")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        head = "Голос не успевает договаривать фразы." if auto else "Если голос не успевает договаривать фразы:"
        ttk.Label(w, text=head + "\nФразы не обрываются: следующая ждёт, пока предыдущая договорит. Чтобы не отставать, выберите:\n"
                          "•  ускорьте озвучку ползунком ниже, или\n•  поставьте галочку «Приостанавливать видео»: видео будет ждать голос.",
                  wraplength=440, justify="left").pack(padx=14, pady=(12, 4))
        add_slider(w, False, "Скорость озвучки, %", 60, 220, "speed")
        v1 = tk.BooleanVar(value=bool(CFG.get("pause_speech")))
        v2 = tk.BooleanVar(value=bool(CFG.get("speed_hint", True)))

        def apply():
            CFG["pause_speech"] = bool(v1.get())
            CFG["speed_hint"] = bool(v2.get())
            save_settings()
            self.sync_ui()

        def close():
            self._speed_win = None
            try:
                w.destroy()
            except Exception:
                pass
        ttk.Checkbutton(w, text="Приостанавливать видео, пока фраза не договорит", variable=v1, command=apply).pack(anchor="w", padx=14, pady=(8, 0))
        ttk.Checkbutton(w, text="Показывать это окно, когда голос не успевает", variable=v2, command=apply).pack(anchor="w", padx=14)
        Btn(w, kind="green", text="Готово", command=close).pack(pady=10)
        w.protocol("WM_DELETE_WINDOW", close)
        try:
            w.update_idletasks()
            w.geometry("+%d+%d" % (w.winfo_screenwidth() - w.winfo_width() - 40, w.winfo_screenheight() - w.winfo_height() - 100))
        except Exception:
            pass

    def show_model_help(self, auto=False):
        """Окно «Не успевает распознавать»: выбрать другую модель распознавания (само ничего не меняется)."""
        now = time.time()
        if auto and now - self._model_hint < 300:
            return
        self._model_hint = now
        if self._model_win is not None:
            try:
                self._model_win.lift()
                return
            except Exception:
                self._model_win = None
        w = tk.Toplevel(self.root)
        self._model_win = w
        w.title("Не успевает распознавать")
        w.attributes("-topmost", True)
        w.resizable(False, False)
        ttk.Label(w, text=("Выбранная модель распознавания не успевает за речью.\n" if auto else "Если распознавание не успевает за речью:\n") +
                          "Перевод ничего не пропускает: видео ждёт, пока отрезок будет готов. Чтобы шло быстрее, выберите модель полегче\n"
                          "(tiny — самая быстрая, small — хороший баланс, medium, large-v3-turbo и large-v3 точнее, но медленнее). Настройки сами не меняются.",
                  wraplength=460, justify="left").pack(padx=14, pady=(12, 6))
        hints = {"tiny": "tiny — самая быстрая, неточная", "base": "base — быстрая", "small": "small — хороший баланс",
                 "medium": "medium — точнее, медленнее", "large-v3-turbo": "large-v3-turbo — почти как large-v3, но заметно быстрее", "large-v3": "large-v3 — самая точная, очень медленная на процессоре"}
        cb = ttk.Combobox(w, state="readonly", values=[hints[x] for x in WHISPER_SIZES], width=52)
        cb.set(hints.get(CFG["whisper"], CFG["whisper"]))
        cb.pack(padx=14, pady=4)

        def apply():
            size = WHISPER_SIZES[[hints[x] for x in WHISPER_SIZES].index(cb.get())]
            if size != CFG["whisper"]:
                CFG["whisper"] = size
                save_settings()
                for v in list(self.views):
                    try:
                        v.v_whisper.set(size)
                    except Exception:
                        pass
                self.refresh_models_state()
                if not HUB.whisper_ready(size):
                    self.download(whisper=True)
                self.set_status("Модель распознавания: %s. Перезапустите перевод (двойное F10 или Esc и F10)." % size)
            close()

        def close():
            self._model_win = None
            try:
                w.destroy()
            except Exception:
                pass
        row = ttk.Frame(w)
        row.pack(pady=10)
        Btn(row, kind="green", text="Выбрать эту модель", command=apply).pack(side="left", padx=4)
        Btn(row, text="Оставить как есть", command=close).pack(side="left", padx=4)
        w.protocol("WM_DELETE_WINDOW", close)
        try:
            w.update_idletasks()
            w.geometry("+%d+%d" % (w.winfo_screenwidth() - w.winfo_width() - 40, w.winfo_screenheight() - w.winfo_height() - 100))
        except Exception:
            pass

    def toggle_translation(self):
        if self.engine is not None or self.filesess is not None or self.starting:
            self.stop()
        else:
            self.start()

    def toggle_autostart(self):
        CFG["autostart"] = not CFG.get("autostart", True)
        save_settings()
        try:
            set_autostart(bool(CFG["autostart"]))
            self.set_status("Автозапуск с Windows %s." % ("включён" if CFG["autostart"] else "выключен"))
        except Exception as e:
            self.set_status("Автозапуск: %s" % e)
        self.sync_ui()

    def make_shortcuts(self):
        def run():
            try:
                ok = create_shortcuts()
                CFG["shortcuts_done"] = True
                save_settings()
                self.ui(self.set_status, "Ярлыки Video Translation созданы: рабочий стол и меню «Пуск». Чтобы закрепить на панели задач: "
                                         "правая кнопка на значке Video Translation внизу экрана → «Закрепить на панели задач»." if ok else
                                         "Ярлыки создаются только в собранной программе (Babelo.exe).")
            except Exception as e:
                self.ui(self.set_status, "Ярлыки не созданы: %s" % e)
                log(traceback.format_exc())
        threading.Thread(target=run, daemon=True).start()

    def _bar_watch(self):
        try:
            want = bool(CFG.get("br_bar2", False)) and self.browser.alive
            if want and not self.bar.dismissed:
                self.bar.show()
            elif not want:
                self.bar.hide()
                if not self.browser.alive:
                    self.bar.dismissed = False
        except Exception as e:
            log("панель браузера: %s" % e)
        self.root.after(700, self._bar_watch)

    def restart_program(self):
        """Принудительно закрывает программу целиком (перевод, голос, звук, фоновые процессы) и запускает её заново."""
        log("двойное F10: полный перезапуск программы")
        self.remember_all_geometry()
        save_settings()
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            self.stop()
            self.muter.restore()
            self.master.set(False)
            self.subs.hide()
            self.browser.close()
            NEURAL.close()
        except Exception as e:
            log("перезапуск: %s" % e)
        try:
            q = lambda x: x.replace("'", "''")
            if getattr(sys, "frozen", False):
                cmd = "Start-Process -FilePath '%s' -WorkingDirectory '%s'" % (q(sys.executable), q(os.path.dirname(sys.executable)))
            else:
                cmd = "Start-Process -FilePath '%s' -ArgumentList '\"%s\"'" % (q(sys.executable), q(os.path.abspath(__file__)))
            subprocess.Popen(["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command",
                              "Start-Sleep -Milliseconds 2500; " + cmd], creationflags=0x08000000, close_fds=True)
        except Exception as e:
            log("не удалось запустить заново: %s" % e)
        self.root.after(300, lambda: os._exit(0))

    def restart_session(self, why):
        """Открыто другое видео или другая вкладка: перевод полностью перезапускается для нового видео."""
        log("перезапуск перевода: %s" % why)
        self.stop()
        self.set_status("%s — перевод запускается заново…" % why)
        self.root.after(900, self.start)

    def _bridge_watch(self):
        try:
            self._ext_wait_tick()
            active = (self.engine is not None or isinstance(self.filesess, CaptionSession)) and not self.starting
            if (CFG.get("br_auto") and self.browser.alive and self.engine is None and self.filesess is None
                    and not self.starting):
                key = BRIDGE.playing_tab("bi-")                       # во встроенном браузере заиграло видео
                if key and key != self._auto_key:
                    self._auto_key = key
                    log("встроенный браузер: видео заиграло — включаю перевод")
                    self.start()
            cand = BRIDGE.switch_candidate() if active else None
            now = time.time()
            if cand is None:
                self._switch_seen = None
            elif self._switch_seen is None or self._switch_seen[0] != cand:
                self._switch_seen = (cand, now)
            elif now - self._switch_seen[1] >= 1.2:               # устойчиво, не мигание
                self._switch_seen = None
                self.restart_session("Открыто другое видео" if cand[0] == "tab" else "Переключено видео в этой вкладке")
        except Exception as e:
            log("наблюдение за вкладками: %s" % e)
        self.root.after(500, self._bridge_watch)

    def on_mode_changed(self):
        if CFG["mode"] != "live" and not self.media.available():
            self.subs.flash("Для этого режима нужен плеер Windows с управлением (YouTube в Chrome или Edge). "
                            "Сейчас такой плеер не найден — включите видео.", 6000)

    def sync_ui(self):
        for v in list(self.views):
            try:
                v.refresh_controls()
            except Exception:
                pass

    def start(self):
        if self.engine is not None or self.filesess is not None:
            return
        if CFG.get("mode_fallback_from"):                         # прошлый раз режим временно откатился — пробуем выбранный снова
            CFG["mode"] = CFG.pop("mode_fallback_from")
            self.sync_ui()
        self.ensure_voice_async()
        BRIDGE.pin_best(self._force_pin)                          # переводим то видео, которое играет сейчас
        self._force_pin = None
        if not self.models_ok(CFG.get("text_src", "auto") != "sound" and BRIDGE.fresh()):
            return
        self.hide_main_quiet()                                    # F10 №1: идёт перевод, окно убрано; F10 №2 — покажет, №3 — уберёт
        if self.release_job:
            self.root.after_cancel(self.release_job)
            self.release_job = None
        if self.starting:
            return
        want = CFG.get("text_src", "auto")
        if want != "sound" and BRIDGE.fresh():                    # браузер подключён: сначала ищем субтитры видео
            self.starting = True
            self.banner.on(HINT)
            self.banner.status("Ищу субтитры видео…")
            if CFG.get("esc_stops"):
                self.esc_hotkey(True)
            self.set_status("Ищу субтитры видео в браузере…")
            threading.Thread(target=self._find_captions, args=(want,), daemon=True).start()
            return
        if want == "captions":
            self.set_status("Для перевода по субтитрам работает во встроенном окне Video Translation: откройте видео в нём (F10 на странице видео в обычном браузере откроет его там).")
            return
        self.start_engine()

    def _find_captions(self, want):
        lang = None if CFG["source"] == "auto" else CFG["source"]
        vkey = BRIDGE.pinned_vkey
        got = self.browser.captured(vkey, lang) if self.browser.alive else None
        res = None
        if got is None:
            res = BRIDGE.request("captions", {"lang": lang}, 15.0)
            if not (isinstance(res, dict) and res.get("cues")) and self.browser.alive:
                for _ in range(20):                                # плеер сам загрузил субтитры — берём их из сети
                    got = self.browser.captured(vkey, lang)
                    if got:
                        break
                    time.sleep(0.25)
        if got is not None and not (isinstance(res, dict) and res.get("cues")):
            res = {"ok": True, "lang": got["lang"], "cues": got["cues"], "kind": got["kind"]}
        self.ui(self._captions_ready, want, res)

    def _captions_ready(self, want, res):
        self.starting = False
        if self.engine is not None or self.filesess is not None:
            return
        cues = res.get("cues") if isinstance(res, dict) else None
        why = (res.get("error") if isinstance(res, dict) else None) or "расширение не ответило"
        if cues:
            try:
                self.filesess = CaptionSession(self, cues, res.get("lang") or "en")
                eta = self.filesess.eta_text(None)
                self.set_status("Идёт перевод — это займёт %s. Готовность в процентах — вверху экрана." % eta)
                self.subs.flash("Идёт перевод. Это займёт %s. Видео начнётся, когда будет готов первый отрезок." % eta, 9000)
                return
            except Exception as e:
                why = str(e)
                log(traceback.format_exc())
        if want == "captions":
            self.banner.hide()
            self.esc_hotkey(False)
            self.set_status("Субтитры не найдены: %s" % why)
            return
        self.set_status("Субтитров нет (%s) — перевожу по звуку." % why)
        if not self.models_ok(False):                                # для звука нужна модель распознавания
            return
        self.start_engine()

    def models_ok(self, captions_only):
        """Нужные модели на месте? Если нет — скачиваем ВЫБРАННЫЕ (настройки не меняем) и включаем перевод после загрузки.
        Для перевода по субтитрам модель распознавания не нужна."""
        need_w = not captions_only and not HUB.whisper_ready(CFG["whisper"])
        need_t = not HUB.translator_ready()
        if not (need_w or need_t):
            return True
        if self.dl_thread is not None and self.dl_thread.is_alive():
            self.set_status("Модели ещё загружаются — перевод включится сам.")
            return False
        what = " и ".join(x for x in (("модель распознавания «%s»" % CFG["whisper"]) if need_w else "",
                                      "модель перевода" if need_t else "") if x)
        self.set_status("Нужно скачать: %s. Скачиваю сама, потом перевод включится." % what)
        self.subs.flash("Скачиваю: %s. Прогресс — в окне Video Translation (F10)" % what, 8000)
        self.download(whisper=need_w, then_start=True)
        return False

    def start_engine(self):
        self.engine = Engine(self)
        self.engine.start()
        self.set_status("Перевод включён. F10 — показать/убрать окно, Esc — выключить, F10 два раза подряд — перезапуск программы.")
        self.banner.on(HINT)                                      # видна всё время, пока идёт перевод
        if CFG.get("esc_stops"):
            self.esc_hotkey(True)
        self.on_mode_changed()

    def install_extension(self):
        """Расширение нельзя поставить в Chrome/Edge без участия пользователя: готовим папку и ведём по шагам."""
        install_extension_files()
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(EXT_DIR)
            self.root.update()
        except Exception:
            pass
        chrome = messagebox.askyesno("Расширение для браузера",
                                     "Папка расширения скопирована в буфер обмена:\n%s\n\nОткрыть страницу расширений в Google Chrome?\n"
                                     "(Нет — открыть в Microsoft Edge)" % EXT_DIR)
        url, exe = ("chrome://extensions", "chrome") if chrome else ("edge://extensions", "msedge")
        try:
            subprocess.Popen(["cmd", "/c", "start", "", exe, url], creationflags=0x08000000)
        except Exception as e:
            self.set_status("Не удалось открыть браузер: %s. Откройте %s вручную." % (e, url))
        messagebox.showinfo("Установка расширения (один раз)",
                            "1. Включите «Режим разработчика» (Chrome: справа вверху, Edge: слева внизу).\n"
                            "2. Нажмите «Загрузить распакованное расширение».\n"
                            "3. В окне выбора папки нажмите Ctrl+V (путь уже в буфере обмена), потом Enter и «Выбор папки».\n"
                            "4. Обновите вкладку с видео (F5).\n\n"
                            "Дальше расширение обновляется само вместе с программой.")

    def _maybe_prompt_ext(self):
        if self.autostart_launch or BRIDGE.fresh() or CFG.get("ext_prompted") or self.root.state() == "withdrawn":
            return
        CFG["ext_prompted"] = True
        save_settings()
        if messagebox.askyesno("Video Translation", "Установить расширение для браузера?\nОно нужно, чтобы переводить видео онлайн по субтитрам "
                                         "(без повторов) и перематывать его. Сделать это сейчас?"):
            self.install_extension()

    def stop(self):
        self.starting = False
        self._auto_key = BRIDGE.playing_tab("bi-") or self._auto_key      # видео играет дальше — само не включать
        BRIDGE.unpin()
        had_engine = self.engine is not None
        if self.engine is not None:
            self.engine.stop()
            self.engine = None
        fs, self.filesess = self.filesess, None
        if fs is not None:
            fs.close()
        self.muter.restore()
        self.master.set(False)
        self.esc_hotkey(False)
        self.menu.hide()
        self.subs.hide()
        self.banner.hide()
        try:
            if had_engine:
                self.media.play()                                 # не оставляем видео на паузе
        except Exception:
            pass
        self.set_status("Перевод выключен. F10 — включить.")
        self.release_job = self.root.after(180000, HUB.release)    # освободить память через 3 минуты

    def fail(self, where, exc):
        log("ОШИБКА (%s): %s" % (where, exc))
        log(traceback.format_exc())
        self.ui(self._fail_ui, where, exc)

    def _fail_ui(self, where, exc):
        self.stop()
        self.set_status("Остановлено: %s — %s" % (where, exc))
        self.subs.flash("Video Translation остановлен: %s" % str(exc)[:90], 6000)

    def full_close(self):
        try:
            self.stop()
            self.muter.restore()
            self.master.set(False)
            self.subs.hide()
            self.remember_all_geometry()
            self.browser.close()
            NEURAL.close()
            save_settings()
            try:
                self.tray.stop()
            except Exception:
                pass
            self.root.destroy()
        finally:
            os._exit(0)

    # --- главное окно
    def hide_main(self):
        remember_geom("main", self.root)
        self.root.withdraw()
        if not self.hidden_note:
            self.hidden_note = True
            messagebox.showinfo("Video Translation", "Video Translation продолжает работать в фоне: значок возле часов (если не виден — стрелка ^ рядом с часами).\n"
                                          "Левая кнопка по значку — открыть окно, правая — меню. F10 — включить перевод.\n"
                                          "Полностью закрыть: кнопка «Полное закрытие программы» (в окне или в меню).")

    def hide_main_quiet(self):
        """Убрать главное окно без вопросов (запомнив место и размер); перевод продолжается."""
        try:
            remember_geom("main", self.root)
            self.root.withdraw()
        except Exception:
            pass

    def main_visible(self):
        try:
            return self.root.state() == "normal" and bool(self.root.winfo_viewable())
        except Exception:
            return False

    def toggle_main(self):
        """F10 при идущем переводе: окно настроек показать (там, где и каким было закрыто) или убрать."""
        if self.main_visible():
            self.hide_main_quiet()
        else:
            self.show_main_front()

    def show_main(self):
        self.sync_ui()
        self.root.deiconify()
        self.root.lift()

    def show_main_front(self):
        """F10 (второе нажатие): главное окно со всеми настройками — поверх браузера и видео."""
        try:
            if not self.main_visible():
                restore_geom("main", self.root)                    # то же место, размер и параметры, что были при закрытии
        except Exception:
            pass
        self.show_main()
        try:
            if self.root.state() == "iconic":
                self.root.state("normal")
            self.root.attributes("-topmost", True)
            self.root.after(400, lambda: self.root.attributes("-topmost", False))
            self.root.focus_force()
        except Exception:
            pass

    def set_status(self, text):
        self.status.config(text=text)
        log(text)

    def _build_main(self):
        r = self.root
        r.minsize(600, 500)                                        # ниже этого размера кнопки не уместились бы — окно дальше не сужается
        self.banner_bar = BannerBar(r)                             # золотая надпись + знак PANACEA UNIVERSAL
        self.banner_bar.pack(side="top", fill="x")
        top = tk.Frame(r)
        top.pack(side="top", fill="x", padx=10, pady=6)
        self.status = tk.Label(top, text="Нажмите F10, когда модели скачаны.", anchor="w", justify="left",
                               wraplength=520, font=("Segoe UI", 10, "bold"))
        Btn(top, kind="navy", text="Полное закрытие программы", command=self.full_close).pack(side="right", padx=4)
        self.status.pack(side="left", fill="x", expand=True)
        top.bind("<Configure>", lambda e: self.status.config(wraplength=max(120, e.width - 260)))
        self.head_btns = tk.Frame(r)                               # главные кнопки — всегда на виду, не уходят в прокрутку
        self.head_btns.pack(side="top", fill="x")
        ttk.Label(r, text="F10: включить · ещё раз: показать/убрать окно · Esc: выключить · два раза подряд: перезапуск программы").pack(side="bottom", pady=3)
        self.logbox = tk.Text(r, height=4, state="disabled", bg="#111", fg="#ddd", font=("Consolas", 9))
        self.logbox.pack(side="bottom", fill="x", padx=10, pady=4)
        outer, inner, canvas = make_scroll(r)
        outer.pack(side="top", fill="both", expand=True)
        self.main_view = self.build_settings(inner, False, header=self.head_btns)

    def build_settings(self, parent, dark=False, header=None):
        """ВСЕ настройки программы. Одно и то же строится в главном окне и в меню по F10 — меню единое."""
        V = SettingsView()
        fb = Flow(header or parent)
        fb.pack(fill="x", padx=10, pady=(4, 2))
        Btn(fb, kind="green", text="Открыть видео/аудио файл (проигрыватель с непрерывным переводом)", command=self.pick_file).pack(side="left", padx=2)
        Btn(fb, kind="blue", text="Открыть ссылку…", command=self.pick_url).pack(side="left", padx=2)
        Btn(fb, kind="navy", text="⚙ Настройки", command=lambda: self.open_gear(parent.master.master)).pack(side="left", padx=2)
        fb2 = Flow(header or parent)
        fb2.pack(fill="x", padx=10, pady=(2, 2))
        Btn(fb2, kind="red", text="Выключить перевод (Esc)", command=self.stop).pack(side="left", padx=2)
        Btn(fb2, kind="orange", text="Перезапустить программу (двойное F10)", command=self.restart_program).pack(side="left", padx=2)

        # --- запуск и ярлыки
        ttk.Label(parent, text="Запуск и значок", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        V.v_autostart = tk.BooleanVar(value=bool(CFG.get("autostart", True)))

        def os_opts():
            if bool(V.v_autostart.get()) != bool(CFG.get("autostart", True)):
                self.toggle_autostart()
            save_settings()
        ttk.Checkbutton(parent, text="Запускать вместе с Windows (сразу в значок возле часов)", variable=V.v_autostart,
                        command=os_opts).pack(anchor="w", padx=12)
        Btn(parent, text="Создать ярлыки (рабочий стол, меню «Пуск»)", command=self.make_shortcuts).pack(anchor="w", padx=12, pady=2)

        # --- встроенный браузер: окно Chrome/Edge со своим профилем Video Translation, под управлением программы
        ttk.Label(parent, text="Встроенный браузер Video Translation", font=("Segoe UI", 10, "bold")).pack(anchor="w", padx=12, pady=(10, 0))
        ttk.Label(parent, text="Адрес сайта, ссылка на видео или слова для поиска в Google:",
                  wraplength=480, justify="left").pack(anchor="w", padx=12)
        rowe = ttk.Frame(parent)
        rowe.pack(fill="x", padx=12, pady=2)
        V.br_entry = ttk.Entry(rowe)
        V.br_entry.pack(side="left", fill="x", expand=True)
        V.br_entry.bind("<Return>", lambda e: self.browser_open(V.br_entry.get()))
        Btn(rowe, kind="green", text="Enter ↵", width=8, command=lambda: self.browser_open(V.br_entry.get())).pack(side="left", padx=(4, 0))
        fb3 = Flow(parent)
        fb3.pack(fill="x", padx=10, pady=2)
        def br_paste():
            try:
                text = " ".join(self.root.clipboard_get().split())
            except Exception:
                text = ""
            V.br_entry.delete(0, "end")
            V.br_entry.insert(0, text)
        Btn(fb3, text="Вставить", command=br_paste).pack(side="left", padx=2)
        Btn(fb3, kind="blue", text="Открыть / Найти в Google", command=lambda: self.browser_open(V.br_entry.get())).pack(side="left", padx=2)
        Btn(fb3, kind="red", text="Найти на YouTube", command=lambda: self.browser_open(V.br_entry.get(), "youtube")).pack(side="left", padx=2)
        Btn(fb3, text="Закрыть браузер", command=self.browser.close).pack(side="left", padx=2)

        def br_combo(title, pairs, key):
            ttk.Label(parent, text=title).pack(anchor="w", padx=12)
            cb = ttk.Combobox(parent, state="readonly", values=[t for _, t in pairs])
            cb.set(label_of(pairs, CFG.get(key)))
            cb.pack(fill="x", padx=12, pady=(0, 3))

            def pick(_=None):
                CFG[key] = key_of(pairs, cb.get())
                save_settings()
            cb.bind("<<ComboboxSelected>>", pick)
        br_combo("Окно браузера (применяется при следующем открытии):", BR_MODES, "br_mode")
        br_combo("Какой браузер использовать:", BR_WHICH, "br_which")
        ttk.Label(parent, text="Папка для скачанных файлов по умолчанию (пусто — «Загрузки»):").pack(anchor="w", padx=12)
        rowd = ttk.Frame(parent)
        rowd.pack(fill="x", padx=12, pady=(0, 3))
        V.br_dir = ttk.Entry(rowd)
        V.br_dir.insert(0, CFG.get("br_dl_dir", ""))
        V.br_dir.pack(side="left", fill="x", expand=True)

        def br_dir_save(_e=None):
            CFG["br_dl_dir"] = V.br_dir.get().strip()
            save_settings()

        def br_dir_pick():
            d = filedialog.askdirectory(parent=self.root, title="Папка для скачанных файлов")
            if d:
                V.br_dir.delete(0, "end")
                V.br_dir.insert(0, d)
                br_dir_save()
        V.br_dir.bind("<FocusOut>", br_dir_save)
        V.br_dir.bind("<Return>", br_dir_save)
        Btn(rowd, text="Выбрать…", command=br_dir_pick).pack(side="left", padx=(4, 0))
        ttk.Label(parent, text="Стартовая страница браузера:").pack(anchor="w", padx=12)
        V.br_home = ttk.Entry(parent)
        V.br_home.insert(0, CFG.get("br_home", "https://www.google.com"))
        V.br_home.pack(fill="x", padx=12, pady=(0, 4))

        def br_home_save(_e=None):
            CFG["br_home"] = V.br_home.get().strip() or "https://www.google.com"
            save_settings()
        V.br_home.bind("<FocusOut>", br_home_save)
        V.br_home.bind("<Return>", br_home_save)
        f = ttk.Frame(parent)
        f.pack(fill="x", padx=10, pady=4)
        names = [LANGS[c][0] for c in LANGS]
        codes = list(LANGS)
        V.v_src = tk.StringVar(value="Авто" if CFG["source"] == "auto" else LANGS.get(CFG["source"], ("Авто",))[0])
        V.v_dst = tk.StringVar(value=LANGS[CFG["target"]][0])
        V.v_whisper = tk.StringVar(value=CFG["whisper"])
        V.v_engine = tk.StringVar(value=label_of(ENGINES, CFG["engine"]))
        V.v_voice = tk.StringVar(value=CFG.get("voice", ""))

        def row(i, text, widget):
            ttk.Label(f, text=text).grid(row=i, column=0, sticky="w", pady=3)
            widget.grid(row=i, column=1, sticky="ew", padx=8, pady=3)
        f.columnconfigure(1, weight=1)
        cs = ttk.Combobox(f, textvariable=V.v_src, values=["Авто"] + names, state="readonly")
        cd = ttk.Combobox(f, textvariable=V.v_dst, values=names, state="readonly")
        cw = ttk.Combobox(f, textvariable=V.v_whisper, values=WHISPER_SIZES, state="readonly")
        ce = ttk.Combobox(f, textvariable=V.v_engine, state="readonly", values=[t for _, t in ENGINES])
        V.cv = ttk.Combobox(f, textvariable=V.v_voice, state="readonly")
        row(0, "Язык оригинала", cs)
        row(1, "Перевод на", cd)
        row(2, "Распознавание (tiny быстро … large-v3-turbo / large-v3 точно)", cw)
        row(3, "Озвучка", ce)
        row(4, "Голос", V.cv)

        def pick_src(_=None):
            n = V.v_src.get()
            CFG["source"] = "auto" if n == "Авто" else codes[names.index(n)]
            save_settings()

        def fill_voices(_=None, reset=False):
            lang = CFG["target"]
            if CFG["engine"] == "edge":
                vals = LANGS[lang][3]
            elif CFG["engine"] == "neural":
                vals = [lab for lab, _ in neural_list(lang)]
                if not vals:
                    self.set_status("Для этого языка нет нейросетевого голоса — будет говорить голос Windows.")
            else:
                vals = list_sapi_voices(lang)
            V.cv.config(values=vals)
            key = "%s:%s" % (CFG["engine"], lang)
            if reset and vals and CFG.get("voice") not in vals:         # язык или тип озвучки сменил пользователь
                remembered = (CFG.get("voice_by") or {}).get(key)
                CFG["voice"] = remembered if remembered in vals else vals[0]
