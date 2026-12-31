"""Safer SGV in more than one language: the text catalogue, and how numbers, dates and links are written in each language.

    site_src/sgv_i18n/en.json          every sentence on the new pages: {"key": {"text": "...", "note": "for the translator"}}
                                       or with plural forms {"zero": "...", "one": "...", "other": "...", "note": "..."}
    site_src/sgv_i18n/<lang>.json      {"key": "..."} or {"key": {"one": "...", "other": "..."}}. A translator edits this one file.
    site_src/sgv_i18n/GLOSSARY.md      the words to use, and the promises we never make
    scripts/sgv_i18n_check.py          the checker (same rules the build applies)

A language is built only when its file is complete. A complete file with a mistake in it stops the build.
Templates call t('key', name=value) for page text and a('key', ...) for attributes and titles; JavaScript gets the js.* keys.

A digit typed in a catalogue sentence ("3 to 6 PM") is swapped for a stand-in character while a translated page is being
put together. So check_page() can still tell a number from the data and a number from the catalogue apart from a stray one;
finish_page() puts the real digits back.
"""
from __future__ import annotations

import html
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from markupsafe import Markup

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "site_src" / "sgv_i18n"
# url prefix, html lang, name in its own language, og:locale. Same codes and order as safer-temple-city.com (src/i18n.py).
LANGS = {"en": ("en", "English", "en_US"), "zh-hant": ("zh-Hant", "繁體中文", "zh_TW"), "zh-hans": ("zh-Hans", "简体中文", "zh_CN"),
         "vi": ("vi", "Tiếng Việt", "vi_VN"), "es": ("es", "Español", "es_US")}
PSEUDO = "xx"                       # the fake language for testing the plumbing. build_sgv_site.py never writes it to site-sgv/
ONE_FORM = {"zh-hant", "zh-hans", "vi"}      # languages with no singular/plural difference
FORMS = ("zero", "one", "other")
# names with an established translation on the sister site. Every other city, street and school keeps its English name.
CITY_NAMES = {"zh-hant": {"Temple City": "天普市"}, "zh-hans": {"Temple City": "天普市"}}
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
STANDIN = 0xE000                    # private-use characters: stand-ins for the digits 0 to 9
TO_STANDIN = {ord("0") + i: STANDIN + i for i in range(10)}
FROM_STANDIN = {v: k for k, v in TO_STANDIN.items()}
# what crash records call the people and vehicles, and the kinds of collision, as they appear in the data files
PARTIES = {"driver": "driver", "drivers": "driver", "parked vehicle": "parked", "parked vehicles": "parked", "other party": "other",
           "other parties": "other", "motorcycle rider": "motorcycle", "motorcycle riders": "motorcycle", "person biking": "biking",
           "people biking": "biking", "person walking": "walking", "people walking": "walking"}
COLLISIONS = {"Broadside": "broadside", "Head-on": "head_on", "Hit object": "hit_object", "Not stated": "not_stated", "Other": "other",
              "Overturned": "overturned", "Rear end": "rear_end", "Sideswipe": "sideswipe", "Vehicle/pedestrian": "pedestrian"}
SCHOOL_KINDS = {"Elementary": "elementary", "Private": "private", "High": "high", "Middle": "middle", "Continuation": "continuation",
                "Alternative Schools of Choice": "alternative", "K-12": "k12", "Community Day": "community_day", "Special Education": "special"}
GAPS = {"Temple City: not included yet": "temple", "No data here": "outside", "No street by this name": "break"}   # labels on the road maps


def plural_key(n: int, forms: dict) -> str:
    return "zero" if n == 0 and "zero" in forms else "one" if n == 1 and "one" in forms else "other"


def catalogue() -> dict:
    return json.loads((SRC / "en.json").read_text(encoding="utf-8"))


def text_of(entry: dict | str):
    """An en.json entry without its note: a sentence, or {form: sentence}."""
    if isinstance(entry, str):
        return entry
    return entry["text"] if "text" in entry else {k: entry[k] for k in FORMS if k in entry}


def fake(s: str) -> str:
    """The pseudo-language: ⟦Ëvëry lïght⟧. Placeholders, tags and digits stay. Text without brackets = text not in the catalogue."""
    swap = str.maketrans("aeiouAEIOU", "äëïöüÄËÏÖÜ")
    return "⟦" + "".join(p if p[:1] in "{<" else p.translate(swap) for p in re.split(r"(\{\w+\}|<[^>]+>)", s)) + "⟧"


class Localized(str):
    """An English piece of page data that knows how to say itself in another language."""
    def say(self, L: "Lang") -> str:
        raise NotImplementedError


@dataclass
class Lang:
    slug: str
    text: dict
    built: list[tuple] = field(default_factory=list)       # (slug, html lang, name) of every language on this site, for the language bar

    def __post_init__(self):
        self.code, self.name, self.locale = LANGS.get(self.slug, ("en-XA", "⟦Fäkë⟧", "en_US"))
        self.en = self.slug == "en"
        self.prefix = "" if self.en else f"/{self.slug}"

    # ---- sentences
    def raw(self, key: str, count: int | None = None) -> str:
        v = self.text[key]
        if isinstance(v, dict):
            assert count is not None, f"{key}: needs count="
            v = v[plural_key(count, v)]
        return v if self.en else v.translate(TO_STANDIN)

    def a(self, key: str, count: int | None = None, **kw) -> str:
        """Plain text: titles, descriptions, attributes. Jinja escapes it."""
        return re.sub(r"\{(\w+)\}", lambda m: self._arg(key, m[1], kw), self.raw(key, count))

    def t(self, key: str, count: int | None = None, a: str | None = None, mark: bool = True, **kw) -> Markup:
        """Page text. The sentence's own tags are kept; values are escaped unless they're already HTML. a = where its <a> goes
        (mark=False: don't add '(in English)')."""
        s = re.sub(r"\{(\w+)\}", lambda m: str(Markup.escape(self._arg(key, m[1], kw))), self.raw(key, count))
        if a is not None:
            assert s.count("<a>") == 1, key
            s = s.replace("<a>", f'<a href="{a}">').replace("</a>", f"{self.in_english(a) if mark else ''}</a>")
        assert "<a>" not in s, f"{key}: needs a="
        return Markup(s)

    @staticmethod
    def _arg(key: str, name: str, kw: dict):
        assert name in kw, f"{key}: no value for {{{name}}}"
        assert isinstance(kw[name], str), f"{key}: {{{name}}} must be text already written for this language, not {type(kw[name]).__name__}"
        return kw[name]

    # ---- links
    def u(self, path: str) -> str:
        """A page that exists in every language."""
        return self.prefix + path

    def in_english(self, href: str) -> Markup:
        """' (in English)' after a link that leaves this language."""
        if self.en or href.startswith((f"{self.prefix}/", "#")) or href == "/":
            return Markup("")
        return Markup(f' <span class="eng">{self.t("link.in_english")}</span>')

    # ---- numbers, dates, names
    def show(self, v) -> str:
        if isinstance(v, Localized) and not self.en:
            return v.say(self)
        if isinstance(v, int):
            s = f"{v:,}"
        elif isinstance(v, float):
            s = str(v)
        else:
            m = re.fullmatch(r"([A-Z][a-z]{2}) (\d{4})", v)
            return self.month_year(MONTHS.index(m[1]) + 1, int(m[2])) if m and not self.en else str(v)
        return s.translate({44: ".", 46: ","}) if self.slug == "vi" else s         # 1.057 and 12,3

    def month_year(self, month: int, year: int | str) -> str:
        if self.en or self.slug == PSEUDO:
            return f"{MONTHS[month - 1]} {year}"
        return sister().month_year(Date(month, year), self.slug)

    def hour(self, h: int) -> str:
        """3 PM. In a translated page its digits are stand-ins, like the ones in a sentence."""
        s = f"{h % 12 or 12} {'AM' if h % 24 < 12 else 'PM'}"
        if self.en:
            return s
        return (f"⟦{s}⟧" if self.slug == PSEUDO else sister().hour_label(h, self.slug)).translate(TO_STANDIN)

    def hour_range(self, h: int) -> str:
        if self.en or self.slug == PSEUDO:
            return "–".join(f"{x % 12 or 12} {'AM' if x % 24 < 12 else 'PM'}" for x in (h, h + 1))
        return sister().hour_range(h, self.slug)

    def tick(self, h: int) -> str:
        """Short hour under a chart, in the sister site's style."""
        if self.en:
            return "Noon" if h == 12 else self.hour(h)
        if self.slug == PSEUDO:
            return self.hour(h)
        return {"zh-hant": f"{h}時", "zh-hans": f"{h}时", "vi": f"{h}h", "es": f"{h}\u00a0h"}[self.slug].translate(TO_STANDIN)

    def city(self, name: str) -> str:
        return f"⟦{name}⟧" if self.slug == PSEUDO else CITY_NAMES.get(self.slug, {}).get(name, name)

    def place(self, name: str) -> str:
        """A street or corner. Only '(west end)' is translated."""
        m = None if self.en else re.fullmatch(r"(.+) \((west|east|north|south) end\)", name)
        return self.a(f"js.place.end_{m[2]}", corner=m[1]) if m else name

    def kind(self, s: str) -> str:
        """'Middle · 6–8 · 764 students'"""
        m = re.fullmatch(r"(.+) · (.+) · ([\d,]+) students?", s)
        if not m:
            assert self.en, f"a kind of school this can't translate: {s}"
            return s
        types, grades, n = m.groups()
        return " · ".join((" / ".join(self.a(f"school.kind.{SCHOOL_KINDS[t]}") for t in types.split(" / ")),
                           self.a("school.grades", grades=grades), self.a("school.students", int(n.replace(",", "")), n=self.show(int(n.replace(",", ""))))))

    def many(self, items: list[str], last: bool = True) -> str:
        """A, B and C (last=False: A, B, C)."""
        out = items[0] if items else ""
        for i, x in enumerate(items[1:], 2):
            out = self.a("list.last" if last and i == len(items) else "list.more", items=out, next=x)
        return out

    # ---- a whole page
    def globals(self) -> dict:
        return dict(L=self, t=self.t, a=self.a, u=self.u, city=self.city, place=self.place, hour=self.hour, tick=self.tick,
                    many=self.many, cities_of=lambda names: self.many([self.city(x) for x in names]), typed=lambda v: self.show(v) if self.en else self.show(v).translate(TO_STANDIN))

    def finish_page(self, page: str) -> str:
        if self.en:
            return page
        page = page.translate(FROM_STANDIN)
        page = re.sub(r' data-n="[^"]*"|(?<=<span) data-name(?=[ >])', "", page)     # the build has read these marks already; they'd be 10% of the page
        if self.slug.startswith("zh"):      # Chinese puts no space after its own punctuation; the templates put one between sentences
            page = re.sub(r"([。！？，、：；）])((?:</?\w+[^>]*>)*) +(?=\S)", r"\1\2", page)
            # translators leave spaces around {city} for English names; the one city name in Chinese shouldn't have them
            page = re.sub(r"(?<=[\u4e00-\u9fff]) +((?:<\w+[^>]*>)*天普市)", r"\1", page)
            page = re.sub(r"(天普市(?:</\w+>)*) +(?=(?:<\w+[^>]*>)*[\u4e00-\u9fff])", r"\1", page)
        return page

    def js(self) -> str:
        """The strings file every page loads before its script: window.SGV. English keeps what the data files say, word for word."""
        d = dict(lang=self.slug, locale="vi-VN" if self.slug == "vi" else "en-US", prefix=self.prefix,
                 gaps=GAPS, t={k[3:]: v for k, v in self.text.items() if k.startswith("js.")})
        if not self.en:
            d |= dict(in_english=self.text["link.in_english"], cities=CITY_NAMES.get(self.slug, {}), months=dict(zip(MONTHS, (self.month_year(i, "{year}") for i in range(1, 13)))),
                      hours=[self.hour_range(h) for h in range(24)], parties=PARTIES, collisions=COLLISIONS)
        return "window.SGV=" + json.dumps(d, ensure_ascii=False, separators=(",", ":")) + ";\n"


@dataclass
class Date:
    """Just enough of a date for src/i18n.month_year()."""
    month: int
    year: int | str


@lru_cache
def sister():
    """safer-temple-city.com's own date and hour wording, so the two sites agree. Loaded only when a translation is built (slow import)."""
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    import i18n
    return i18n


def load(slug: str) -> Lang:
    if slug == "en":
        return Lang("en", {k: text_of(v) for k, v in catalogue().items() if k != "_about"})
    if slug == PSEUDO:
        return Lang(PSEUDO, {k: {f: fake(s) for f, s in v.items()} if isinstance(v, dict) else fake(v) for k, v in load("en").text.items()})
    return Lang(slug, {k: v for k, v in json.loads((SRC / f"{slug}.json").read_text(encoding="utf-8")).items() if not k.startswith("_")})


def site_languages(pseudo: bool = False) -> list[Lang]:
    """English, then every language whose file is complete. A complete file that breaks a rule stops the build."""
    import sgv_i18n_check as K
    out = [load("en")]
    for slug in list(LANGS)[1:]:
        r = K.check(slug)
        if r.missing:
            print(f"  {LANGS[slug][1]} ({slug}): not built, {r.missing} of {r.total} strings still to translate")
        else:
            assert not r.errors, f"{slug}.json is complete but has mistakes: {r.errors[:3]} (run scripts/sgv_i18n_check.py {slug})"
            out.append(load(slug))
    if pseudo:
        out.append(load(PSEUDO))
    bar = [(x.slug, x.code, x.name) for x in out]
    for x in out:
        x.built = bar
    return out


def english() -> Lang:
    """English on its own, for tests and for the pages that exist in English only."""
    L = load("en")
    L.built = [("en", "en", "English")]
    return L


# ---------------------------------------------------------------- which pages belong together
def split(path: str) -> tuple[str, str]:
    """'es/schools/x' -> ('es', 'schools/x'); 'schools/x' -> ('en', 'schools/x')"""
    head, _, rest = path.partition("/")
    return (head, rest) if head in LANGS and head != "en" or head == PSEUDO else ("en", path)


def alternates(base_url: str, page: str, langs: list[Lang]) -> str:
    """hreflang links for one page: every language it's in, and English for everybody else."""
    if len(langs) < 2:
        return ""
    link = lambda code, L: f'<link rel="alternate" hreflang="{code}" href="{base_url}{L.prefix}/{page + "/" if page else ""}">'
    return "".join(link(L.code, L) for L in langs) + link("x-default", langs[0])


def check_alternates(out: Path, base_url: str, langs: list[Lang]) -> int:
    """Read the finished pages back: each translated page has its English twin, they name each other, and html lang is right."""
    n = 0
    want_codes = [L.code for L in langs] + ["x-default"]
    pages = {}
    for p in out.rglob("index.html"):
        slug, page = split(p.parent.relative_to(out).as_posix().strip("."))
        pages.setdefault(page, {})[slug] = p
    for page, by in pages.items():
        if set(by) == {"en"}:
            assert 'hreflang="x-default"' not in by["en"].read_text(encoding="utf-8"), f"/{page}: has language links but no translations"
            continue
        assert set(by) == {L.slug for L in langs}, f"/{page}: only in {sorted(by)}"
        heads = set()
        for L in langs:
            s = by[L.slug].read_text(encoding="utf-8")
            assert f'<html lang="{L.code}">' in s, f"{by[L.slug]}: wrong html lang"
            links = re.findall(r'<link rel="alternate" hreflang="([^"]+)" href="([^"]+)">', s)
            assert [c for c, _ in links] == want_codes, f"{by[L.slug]}: language links are {[c for c, _ in links]}"
            for (_, href), K in zip(links, [*langs, langs[0]]):
                assert href == f"{base_url}{K.prefix}/{page + '/' if page else ''}", f"{by[L.slug]}: {href}"
            assert f'<link rel="canonical" href="{base_url}{L.prefix}/{page + "/" if page else ""}">' in s, f"{by[L.slug]}: canonical"
            assert s.count('class="langs"') == 1 and s.count('aria-current="page"') == 1, f"{by[L.slug]}: language bar"
            heads.add(tuple(links))
            n += 1
        assert len(heads) == 1
    return n


def not_in_catalogue(page: str) -> list[str]:
    """For a page in the pseudo-language: every word a visitor sees or hears that did NOT come from the catalogue. Street and school
    names (marked lang="en"), the language bar and our own name may stand outside the brackets; nothing else may."""
    said = re.findall(r'(?:aria-label|title|placeholder|alt)="([^"]*)"', re.sub(r'<nav class="langs".*?</nav>', "", page, flags=re.S))
    said += re.findall(r'<meta (?:name="description"|property="og:(?:title|description)") content="([^"]*)"', page) + re.findall(r"<title>(.*?)</title>", page)
    body = page[page.index("<body>"):]
    said.append(re.sub(r"<[^>]+>", "|", re.sub(r'<nav class="langs".*?</nav>|<span lang="en">.*?</span>|<(script|style|path)\b.*?</\1>', "", body, flags=re.S)))
    out = []
    for s in said:
        while (t := re.sub(r"⟦[^⟦⟧]*⟧", "", s)) != s:
            s = t
        s = re.sub(r"Safer SGV|El Monte|Payne Elementary", "", html.unescape(s))
        out += re.findall(r".{0,20}[^\W\d_].{0,30}|[⟦⟧].{0,20}", s)
    return out


def esc(s: str) -> str:
    return html.escape(s, quote=False)


class Years(Localized):
    """[2016, 2017, 2018, 2023] -> '2016 to 2018 and 2023'"""
    def __new__(cls, ys: list[int], L: Lang | None = None):
        runs: list[list[int]] = []
        for y in ys:
            if runs and y == runs[-1][-1] + 1:
                runs[-1].append(y)
            else:
                runs.append([y])
        me = super().__new__(cls, cls.words(runs, L or _en()))
        me.runs = runs
        return me

    @staticmethod
    def words(runs: list[list[int]], L: Lang) -> str:
        return L.many([x for r in runs for x in ([L.a("list.years", first=str(r[0]), last=str(r[-1]))] if len(r) > 2 else map(str, r))])

    def say(self, L: Lang) -> str:
        return self.words(self.runs, L)


class Miles(Localized):
    """1780 feet -> '0.3 miles'"""
    def __new__(cls, feet: float):
        me = super().__new__(cls, cls.words(feet, _en()))
        me.feet = feet
        return me

    @staticmethod
    def words(feet: float, L: Lang) -> str:
        m = round(feet / 5280, 1)
        return L.a("distance.miles", n=L.show(float(m)).removesuffix(".0").removesuffix(",0")) if m > .15 else L.a("distance.tenth") if m >= .1 else L.a("distance.under_tenth")

    def say(self, L: Lang) -> str:
        return self.words(self.feet, L)


@lru_cache
def _en() -> Lang:
    return load("en")
