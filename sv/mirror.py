"""Own copy of the free models (release 'models-v1' of this repository). Downloads try the copy first, then the original
source, so the offline part keeps working even if the original sources disappear (see NOTICES.md for licenses)."""
import json
import urllib.request

BASE = "https://github.com/panaceaun-cmd/babelo-windows/releases/download/models-v1/"
_cache = {}


def asset_url(repo, name):
    return BASE + repo.replace("/", "__") + "__" + name.replace("/", "__")


def reachable(url, timeout=12):
    try:
        req = urllib.request.Request(url, headers={"Range": "bytes=0-0", "User-Agent": "Babelo/2"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status in (200, 206)
    except Exception:
        return False


def pick(urls):
    """First reachable URL of the list (copy first, original second); the last one if none answers."""
    for u in urls[:-1]:
        if reachable(u):
            return u
    return urls[-1]


def manifest(repo):
    """{"files": [{name, size, asset, sha256}]} of a mirrored repository, or None if the copy does not exist."""
    if repo in _cache:
        return _cache[repo]
    data = None
    try:
        req = urllib.request.Request(BASE + "manifest__" + repo.replace("/", "__") + ".json", headers={"User-Agent": "Babelo/2"})
        with urllib.request.urlopen(req, timeout=15) as r:
            data = json.load(r)
    except Exception:
        data = None
    _cache[repo] = data
    return data
