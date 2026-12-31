"""After a deploy: can the live Safer SGV site count visitors? Plain GETs only, exit 1 if not.

    python scripts/check_visits_live.py [https://safer-sgv.vercel.app]

The build checks that every page has the script tag. It can't see the other half: the script's address is a 404
until Web Analytics is enabled in the Vercel project AND the site is deployed again.
"""
import sys
import urllib.error
import urllib.request

from build_sgv_site import counts_visits

PAGES = ["/", "/pasadena/", "/temple-city/", "/schools/", "/schools/ynez-elementary/", "/commute/", "/commute/valley-blvd/",
         "/compare/", "/pasadena/corners/", "/temple-city/las-tunas-dr-and-rosemead-blvd/"]     # one of each kind


def get(url: str) -> tuple[int, str, str]:
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
    except urllib.error.HTTPError as e:
        r = e
    with r:
        return r.status, r.headers.get("Content-Type", ""), r.read().decode("utf-8", "replace")


def main(base: str) -> int:
    code, kind, _ = get(base + "/_vercel/insights/script.js")
    ok = code == 200 and "javascript" in kind
    print("ok  " if ok else "FAIL", "counting script:", code, kind, "" if ok else "(enable Web Analytics in Vercel, then deploy)")
    for p in PAGES:
        code, _, body = get(base + p)
        good = code == 200 and counts_visits(body)
        ok &= good
        print("ok  " if good else "FAIL", p, code, "" if good else "(no counting script on the page)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main((sys.argv[1] if len(sys.argv) > 1 else "https://safer-sgv.vercel.app").rstrip("/")))
