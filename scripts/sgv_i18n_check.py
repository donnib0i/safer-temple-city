"""Check a Safer SGV translation file against the English catalogue. Takes a second; nothing is built.

    python scripts/sgv_i18n_check.py es            check one language (es, vi, zh-hant, zh-hans)
    python scripts/sgv_i18n_check.py               check them all
    python scripts/sgv_i18n_check.py --init es     write an empty es.json with every key (refuses if the file exists)

Exit code: 0 = complete and clean, 1 = a rule is broken, 2 = no broken rules, but strings are still empty.
A string that should stay as it is in spite of a rule goes in the file's "_exceptions": {"the.key": "why"}. That turns off the
two wording rules (English left over, "safe") for that one string, never the rules about keys, numbers, placeholders and tags.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sgv_i18n as I

# names that stay in Latin letters in every language
NAMES = ["Safer SGV", "Dante Fernandez", "San Gabriel Valley", "San Gabriel", "Temple City", "UC Berkeley", "Berkeley", "OpenStreetMap", "JavaScript",
         "California Highway Patrol", "California Department of Education", "Transportation Injury Mapping System", "Active Transportation Program",
         "Safe Routes to School", "Vehicle Code", "City Council", "California", "CCRS", "TIMS", "SWITRS", "CHP", "PTA", "data.ca.gov", "mph", "ft", "QR", "K-12", "K–12", "Enter", "El Monte", "Payne Elementary", "AI"]
# everyday English words that aren't also Spanish or Vietnamese words
ENGLISH = set("the and of for with from this these that those they their are is was were it its you your our not no-one someone people crash crashes street streets "
              "school schools corner corners hurt killed injured city cities map road roads mile miles past every which when where how pick find see print walking biking "
              "after dark more most data police report reports records".split())
SAFE = {"es": r"\bsegur[oa]s?\b|\bsegur[íi]sim[oa]s?\b", "vi": r"an toàn", "zh-hant": r"安全", "zh-hans": r"安全"}
TAG = re.compile(r"<[^>]*>")
OPEN_CLOSE = re.compile(r"<(/?)(\w+)[^>]*>")
ALLOWED_TAGS = {"<b>", "</b>", "<a>", "</a>", "<small>", "</small>", '<span class="sr">', "</span>"}


@dataclass
class Result:
    lang: str
    total: int = 0
    missing: int = 0
    errors: list[str] = field(default_factory=list)


def digits(s: str) -> Counter:
    """Every number in a sentence, not counting placeholders. 1/2 signs count too."""
    s = re.sub(r"\{\w+\}", " ", TAG.sub(" ", s))
    return Counter(re.findall(r"\d+(?:[.,]\d+)*|[¼½¾]", s))


def same_number(a: Counter, b: Counter, lang: str) -> bool:
    """Vietnamese writes 0.1 as 0,1."""
    fix = (lambda c: Counter({k.replace(",", "."): n for k, n in c.items()})) if lang == "vi" else (lambda c: c)
    return fix(a) == fix(b)


def balanced(s: str) -> bool:
    stack = []
    for close, name in OPEN_CLOSE.findall(s):
        if not close:
            stack.append(name)
        elif not stack or stack.pop() != name:
            return False
    return not stack and "<" not in TAG.sub("", s) and ">" not in TAG.sub("", s)


def left_over(s: str) -> str:
    """The sentence minus placeholders, tags and names that stay in English."""
    s = re.sub(r"\{\w+\}", " ", TAG.sub(" ", s))
    for n in sorted(NAMES, key=len, reverse=True):
        s = re.sub(rf"(?<![A-Za-z]){re.escape(n)}(?![A-Za-z])", " ", s)
    return s


def check_string(lang: str, en: str, s: str, excused: bool = False) -> list[str]:
    """What's wrong with one translated sentence."""
    out = []
    a, b = Counter(re.findall(r"\{\w+\}", en)), Counter(re.findall(r"\{\w+\}", s))
    if a != b or re.search(r"[{}]", re.sub(r"\{\w+\}", "", s)):
        out.append(f"placeholders differ: English has {sorted(a.elements())}, this has {sorted(b.elements())}")
    if not same_number(digits(en), digits(s), lang):
        out.append(f"numbers differ: English has {sorted(digits(en).elements())}, this has {sorted(digits(s).elements())}")
    ta, tb = Counter(TAG.findall(en)), Counter(TAG.findall(s))
    if ta != tb or not balanced(s) or set(tb) - ALLOWED_TAGS:
        out.append(f"tags differ or don't close: English has {sorted(ta.elements())}, this has {sorted(tb.elements())}")
    if "&" in s and "&" not in en:
        out.append('has an & (write the word, or the sign itself, never an &code;)')
    if s != s.strip() or "  " in s or "\n" in s:
        out.append("has extra spaces or a line break")
    if re.search(r"[\u0000-\u001f\ue000-\uf8ff\u200b]", s):
        out.append("has an invisible or control character")
    if excused:
        return out
    rest = left_over(s)
    words = re.findall(r"[A-Za-z]{2,}", rest)
    if s == en and re.search(r"[A-Za-z]{2,}", left_over(en)):
        out.append("is still the English text")
    elif lang.startswith("zh") and words:
        out.append(f"has English words left: {words[:4]}")
    elif found := sorted(ENGLISH & set(re.findall(r"[^\W\d_]+", rest.lower()))):
        out.append(f"has English words left: {found[:4]}")
    if lang in SAFE and re.search(SAFE[lang], s, re.I) and not re.search(r"\bsafe", en, re.I):
        out.append('says "safe" where the English doesn\'t (GLOSSARY.md: never promise that)')
    return out


def forms_for(lang: str, en) -> list[str]:
    """Plural forms a language must give: the English ones, minus "one" where the language has no singular."""
    return [f for f in I.FORMS if f in en and not (f == "one" and lang in I.ONE_FORM)]


def check_text(lang: str, theirs: dict, english: dict | None = None) -> Result:
    english = english or I.load("en").text
    excused = theirs.get("_exceptions", {})
    r = Result(lang, total=len(english))
    mine = {k: v for k, v in theirs.items() if not k.startswith("_")}
    r.errors += [f"{k}: not a key in en.json" for k in mine if k not in english]
    r.errors += [f"_exceptions: {k} is not a key in en.json, or has no reason" for k, why in excused.items() if k not in english or not str(why).strip()]
    for k, en in english.items():
        v = mine.get(k)
        if isinstance(en, str):
            pairs = [("", en, v)]
            if v is not None and not isinstance(v, str):
                r.errors.append(f"{k}: must be one sentence, not plural forms")
                continue
        else:
            need = forms_for(lang, en)
            if v is not None and (not isinstance(v, dict) or set(v) != set(need)):
                r.errors.append(f"{k}: needs exactly these forms: {', '.join(need)}")
                continue
            pairs = [(f"[{f}]", en[f], (v or {}).get(f)) for f in need]
        if any(not s for _, _, s in pairs):
            r.missing += 1
        for name, e, s in pairs:
            if s:
                r.errors += [f"{k}{name}: {what}" for what in check_string(lang, e, s, k in excused)]
    return r


def no_twice(pairs):
    seen = dict(pairs)
    assert len(seen) == len(pairs), f"the same key twice: {[k for k, n in Counter(k for k, _ in pairs).items() if n > 1][:3]}"
    return seen


def check(lang: str) -> Result:
    f = I.SRC / f"{lang}.json"
    if not f.exists():
        n = len(I.load("en").text)
        return Result(lang, total=n, missing=n)
    try:
        theirs = json.loads(f.read_text(encoding="utf-8"), object_pairs_hook=no_twice)
    except (json.JSONDecodeError, AssertionError) as e:
        return Result(lang, errors=[f"{f.name} can't be read: {e}"])
    return check_text(lang, theirs)


def check_english() -> list[str]:
    """The catalogue itself: closed tags, forms agree with each other, every key is used and every key used exists."""
    out, raw = [], {k: I.text_of(v) for k, v in I.catalogue().items() if k != "_about"}
    code = "\n".join(p.read_text(encoding="utf-8") for d in ("site_src/sgv_city", "site_src/local", "scripts") for p in sorted((I.ROOT / d).iterdir())
                     if p.suffix in (".j2", ".js", ".py") and p.name != Path(__file__).name)
    for k, v in raw.items():
        for s in [v] if isinstance(v, str) else v.values():
            if not balanced(s) or set(TAG.findall(s)) - ALLOWED_TAGS:
                out.append(f"{k}: tags")
        if isinstance(v, dict) and "other" not in v:
            out.append(f"{k}: no 'other' form")
        short = k.removeprefix("js.")
        stems = [k[:m.end()] for m in re.finditer(r"[._]", k)]         # t('sev.' + d.s) and t('school.watch_h_%d') are put together in code
        whole = lambda x: any(q + x + q in code for q in "'\"")
        part = lambda x: re.search(rf"""['"]{re.escape(x)}(?:['"%{{])""", code)
        if not whole(k) and not whole(short) and not any(part(x) or part(x.removeprefix("js.")) for x in stems if x != "js."):
            out.append(f"{k}: nothing uses it")
    for k in set(re.findall(r"\b[ta]\('([a-z_]+(?:\.[a-z0-9_]+)+)'", code)) | set(re.findall(r"\bL\.a\(\"([a-z_.0-9]+)\"", code)):
        if k[-1] not in "._" and k not in raw and "js." + k not in raw:
            out.append(f"{k}: used in a page, not in en.json")
    return out


def init(lang: str) -> None:
    f = I.SRC / f"{lang}.json"
    assert lang in I.LANGS and lang != "en" and not f.exists(), f"{f.name}: not a language here, or the file exists already"
    rows = [f'  "_exceptions": {{}}'] + [f"  {json.dumps(k)}: " + ('""' if isinstance(v, str) else json.dumps({x: "" for x in forms_for(lang, v)}))
                                         for k, v in I.load("en").text.items()]
    f.write_text("{\n" + ",\n".join(rows) + "\n}\n", encoding="utf-8", newline="\n")
    print(f"{f}: {len(rows) - 1} strings to translate")


def main() -> int:
    args = sys.argv[1:]
    if args[:1] == ["--init"]:
        for lang in args[1:]:
            init(lang)
        return 0
    worst = 0
    for e in check_english():
        print("en:", e)
        worst = 1
    for lang in args or list(I.LANGS)[1:]:
        assert lang in I.LANGS and lang != "en", f"no such language: {lang}"
        r = check(lang)
        for e in r.errors:
            print(f"{lang}: {e}")
        state = "complete" if not r.missing else f"{r.missing} of {r.total} strings still empty"
        print(f"{lang}: {state}, {len(r.errors)} problem(s)")
        worst = 1 if r.errors or worst == 1 else 2 if r.missing or worst == 2 else 0
    return worst


if __name__ == "__main__":
    sys.exit(main())
