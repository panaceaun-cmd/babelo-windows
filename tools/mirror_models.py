#!/usr/bin/env python3
"""Copies free models from their original sources into the release 'models-v1' of this repository, so the offline part of
Super Translation Panacea keeps working even if the original sources disappear.
Usage (in CI): mirror_models.py <slug>   — slug from ITEMS below. Needs `gh` (GH_TOKEN) and network access."""
import fnmatch
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request

REPO = os.environ.get("GITHUB_REPOSITORY", "panaceaun-cmd/babelo-windows")
TAG = "models-v1"
WH = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]
ITEMS = {
    "whisper-tiny": ("hf", "Systran/faster-whisper-tiny", WH, "main"),
    "whisper-base": ("hf", "Systran/faster-whisper-base", WH, "main"),
    "whisper-small": ("hf", "Systran/faster-whisper-small", WH, "main"),
    "whisper-medium": ("hf", "Systran/faster-whisper-medium", WH, "main"),
    "whisper-turbo": ("hf", "mobiuslabsgmbh/faster-whisper-large-v3-turbo", WH, "main"),
    "nllb": ("hf", "skywood/nllb-200-distilled-600M-ct2-int8", ["config.json", "model.bin", "sentencepiece.bpe.model", "shared_vocabulary.json"], "main"),
    "m2m100": ("hf", "jncraton/m2m100_418M-ct2-int8", ["*"], "7c1b2620a4e58dacecbd8bf89cfd6da7eb9eb7b0"),
    "htdemucs": ("hf", "StemSplitio/htdemucs-onnx", ["htdemucs_fp16weights.onnx"], "main"),
    "tessdata": ("git", "tesseract-ocr/tessdata_fast", ["*.traineddata"], "main"),
}


def run(*cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def download(url, path):
    req = urllib.request.Request(url, headers={"User-Agent": "babelo-mirror/1"})
    with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def main(slug):
    kind, repo, patterns, rev = ITEMS[slug]
    work = tempfile.mkdtemp()
    prefix = repo.replace("/", "__") + "__"
    entries = []
    if kind == "hf":
        api = "https://huggingface.co/api/models/%s/revision/%s" % (repo, rev)
        with urllib.request.urlopen(urllib.request.Request(api + "?blobs=true", headers={"User-Agent": "babelo-mirror/1"}), timeout=60) as r:
            info = json.load(r)
        names = [s["rfilename"] for s in info["siblings"] if any(fnmatch.fnmatch(s["rfilename"], p) for p in patterns)]
        lic = [t for t in info.get("tags", []) if t.startswith("license:")]
        print("license tags:", lic)
        for n in names:
            dst = os.path.join(work, prefix + n.replace("/", "__"))
            download("https://huggingface.co/%s/resolve/%s/%s" % (repo, rev, urllib.parse.quote(n)), dst)
            entries.append((n, dst))
    else:
        src = os.path.join(work, "src")
        run("git", "clone", "--depth", "1", "https://github.com/%s.git" % repo, src)
        for n in sorted(os.listdir(src)):
            if any(fnmatch.fnmatch(n, p) for p in patterns):
                entries.append((n, os.path.join(src, n)))
        if os.path.exists(os.path.join(src, "LICENSE")):
            entries.append(("LICENSE", os.path.join(src, "LICENSE")))
    out = []
    for name, path in entries:
        asset = prefix + name.replace("/", "__")
        final = os.path.join(work, asset)
        if path != final:
            os.replace(path, final) if os.path.dirname(path) == work else __import__("shutil").copy(path, final)
        if os.path.getsize(final) > 2 * 1024 ** 3 - 1:
            raise SystemExit("file %s is over 2 GB (GitHub limit)" % asset)
        run("gh", "release", "upload", TAG, final, "--clobber", "-R", REPO)
        out.append({"name": name, "size": os.path.getsize(final), "asset": asset, "sha256": sha256(final)})
        print("uploaded", asset, out[-1]["size"], flush=True)
        os.remove(final)
    manifest = os.path.join(work, "manifest__%s.json" % repo.replace("/", "__"))
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump({"repo": repo, "revision": rev, "files": out}, f, indent=1)
    run("gh", "release", "upload", TAG, manifest, "--clobber", "-R", REPO)
    print("manifest uploaded:", len(out), "files")


if __name__ == "__main__":
    main(sys.argv[1])
