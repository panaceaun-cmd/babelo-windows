#!/usr/bin/env python3
"""Collects the license texts of every installed Python package (the ones the program is built from) into one file.
Run in CI after `pip install`; the result is bundled with the program. Nothing is invented: texts come from the packages themselves."""
import importlib.metadata as md
import os
import re
import sys

OUT = sys.argv[1] if len(sys.argv) > 1 else "sv/assets/THIRD_PARTY_LICENSES.txt"
PAT = re.compile(r"(^|/)(licen[sc]e|copying|notice|copyright|authors)[^/]*$", re.I)
SKIP = {"pip", "setuptools", "wheel"}


def license_line(d):
    m = d.metadata
    lic = (m.get("License-Expression") or m.get("License") or "").strip().splitlines()
    lic = lic[0][:120] if lic else ""
    cl = [c.split("::")[-1].strip() for c in (m.get_all("Classifier") or []) if c.startswith("License ::")]
    return lic or ", ".join(cl) or "see package"


def main():
    dists = sorted({d.metadata["Name"]: d for d in md.distributions() if d.metadata["Name"]}.values(), key=lambda d: d.metadata["Name"].lower())
    parts = ["THIRD-PARTY SOFTWARE LICENSES — Super Translation Panacea",
             "Texts below are taken from the installed packages the program is built from.", "=" * 78, ""]
    index, body = [], []
    for d in dists:
        name = d.metadata["Name"]
        if name.lower() in SKIP:
            continue
        files = [f for f in (d.files or []) if PAT.search(str(f).replace("\\", "/"))]
        index.append("%s %s — %s" % (name, d.version, license_line(d)))
        body.append("-" * 78 + "\n%s %s\nLicense: %s\nHome: %s\n" % (name, d.version, license_line(d), d.metadata.get("Home-page") or d.metadata.get("Project-URL") or ""))
        seen = set()
        for f in files:
            try:
                text = f.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            key = hash(text)
            if key in seen or not text.strip():
                continue
            seen.add(key)
            body.append("[%s]\n%s\n" % (str(f).replace("\\", "/"), text.strip()))
        if not seen:
            body.append("(the package ships no separate license file; license named above)\n")
    parts += ["PACKAGES", "-" * 78] + index + ["", ""] + body
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        f.write("\n".join(parts))
    print("wrote", OUT, len(index), "packages")


main()
