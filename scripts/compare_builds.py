"""Prove a rebuild left the English pages alone:  python scripts/compare_builds.py <old build folder> <new build folder>

Allowed to differ: the strings file, the language bar and its styles, the page's own styles moving to a shared file word for word, hreflang links, the hashes of the three page scripts, and
in vercel.json the style-src rule and the caching of shared .css/.svg files. Anything else is listed and fails."""
import json
import re
import sys
from pathlib import Path

import sgv_i18n as I
import sgv_city_pages as P

old, new = Path(sys.argv[1]), Path(sys.argv[2])
BAR_CSS = "\n" + P.small_css("langs.css")


def plain(s: str) -> str:
    s = re.sub(r'<script defer src="/assets/strings-en\.\w+\.js"></script>\n', "", s)
    s = re.sub(r'(/assets/(?:crashmap|home|local))\.\w+\.js', r"\1.js", s)
    s = re.sub(r'<link rel="alternate" hreflang="[^>]+>', "", re.sub(r'<nav class="langs".*?</nav>', "", s, flags=re.S))
    s = re.sub(r'<link rel="stylesheet" href="([^"]+)">', lambda m: f"<style>{(new / m[1][1:]).read_text(encoding='utf-8')}</style>", s)
    return s.replace(BAR_CSS, "")


files = lambda d: {p.relative_to(d).as_posix() for p in d.rglob("*") if p.is_file()}
a, b = files(old), files(new)
changed, same = [], 0
for f in sorted(a & b):
    x, y = (old / f).read_bytes(), (new / f).read_bytes()
    if x == y:
        same += 1
    elif f.endswith(".html") and plain(x.decode()) == plain(y.decode()):
        same += 1
    else:
        changed.append(f)
extra = [f for f in sorted(b - a) if I.split(f)[0] == "en" and not re.match(r"assets/(strings-|style\.|maps/|crashmap\.|home\.|local\.)", f)]
gone = [f for f in sorted(a - b) if not re.match(r"assets/(crashmap|home|local)\.", f)]
if "vercel.json" in changed:
    x, y = json.loads((old / "vercel.json").read_text()), json.loads((new / "vercel.json").read_text())
    y["headers"] = [h for h in y["headers"] if not re.search(r"assets.*(css|svg)$", h["source"])]
    if json.dumps(y).replace("style-src 'self' 'unsafe-inline'", "style-src 'unsafe-inline'") == json.dumps(x):
        changed.remove("vercel.json")
if "sitemap.xml" in changed:
    urls = lambda d: [u for u in re.findall(r"<loc>https?://[^/]+/([^<]*)</loc>", (d / "sitemap.xml").read_text()) if I.split(u)[0] == "en"]
    if urls(old) == urls(new):
        changed.remove("sitemap.xml")
print(f"{same} files the same (or differ only in the allowed wiring); changed: {len(changed)} {changed[:8]}; new English files: {extra[:8]}; gone: {gone[:8]}")
sys.exit(bool(changed or extra or gone))
