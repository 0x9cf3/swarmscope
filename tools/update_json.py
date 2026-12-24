"""Writes dist/update.json, which every release needs next to SeedTheWorld.exe: the app's updater reads the newest version,
its size and its checksum from it. Stops the release if the version numbers don't match, because the app would then offer
the same update forever."""
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def text(*p):
    with open(os.path.join(ROOT, *p), encoding="utf-8") as fh:
        return fh.read()


v = re.search(r'^VERSION = "(\d+\.\d+\.\d+)"', text("seedtheworld.py"), re.M).group(1)
info = text("tools", "version_info.txt")
bad = []
if "filevers=(%s, 0)" % v.replace(".", ", ") not in info or info.count("'%s'" % v) != 2:
    bad.append("tools/version_info.txt doesn't say %s everywhere" % v)
if os.environ.get("GITHUB_REF_TYPE") == "tag" and os.environ.get("GITHUB_REF_NAME") != "v" + v:
    bad.append("the tag is %s, but seedtheworld.py says %s" % (os.environ.get("GITHUB_REF_NAME"), v))
if bad:
    sys.exit("Version numbers don't match: " + "; ".join(bad))
with open(os.path.join(ROOT, "dist", "SeedTheWorld.exe"), "rb") as fh:
    exe = fh.read()
out = {"version": v, "size": len(exe), "sha256": hashlib.sha256(exe).hexdigest()}
with open(os.path.join(ROOT, "dist", "update.json"), "w", encoding="utf-8") as fh:
    json.dump(out, fh)
print("dist/update.json:", out)
