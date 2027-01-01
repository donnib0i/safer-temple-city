"""Translations of Safer SGV: every rule of the checker is broken on purpose once, and a city page is built in a made-up language."""
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tests")]
import sgv_i18n as I                       # noqa: E402
import sgv_i18n_check as K                 # noqa: E402
import sgv_city_pages as P                 # noqa: E402
import test_sgv_city_pages as T            # noqa: E402

EN = {"a.n": {"one": "{n} crash", "other": "{n} crashes"}, "a.hour": "From 3 to 6 PM", "a.link": "See <a>the map</a>.", "a.plain": "Not a prediction"}
ES = {"a.n": {"one": "{n} choque", "other": "{n} choques"}, "a.hour": "De 3 a 6 p. m.", "a.link": "Vea <a>el mapa</a>.", "a.plain": "No es una predicción"}
FAKE_BAR = [("en", "en", "English"), ("xx", "en-XA", "Fake")]


def problems(lang="es", **over):
    return K.check_text(lang, {k: v for k, v in {**ES, **{k.replace("__", "."): v for k, v in over.items()}}.items() if v is not None}, EN)


def test_a_good_file_passes():
    r = problems()
    assert (r.missing, r.errors, r.total) == (0, [], 4)


@pytest.mark.parametrize("over, says", [
    (dict(a__extra="hola"), "not a key"),
    (dict(a__n={"other": "{n} choques"}), "exactly these forms"),
    (dict(a__n="{n} choques"), "exactly these forms"),
    (dict(a__hour={"other": "De 3 a 6 p. m."}), "not plural forms"),
    (dict(a__n={"one": "{n} choque", "other": "{num} choques"}), "placeholders differ"),
    (dict(a__n={"one": "{n} choque", "other": "{n choques"}), "placeholders differ"),
    (dict(a__hour="De 3 a 7 p. m."), "numbers differ"),
    (dict(a__hour="Por la tarde"), "numbers differ"),
    (dict(a__link="Vea <a>el mapa."), "tags differ"),
    (dict(a__link="Vea </a>el mapa<a>."), "tags differ"),
    (dict(a__link="Vea el mapa."), "tags differ"),
    (dict(a__link='Vea <a href="https://x.example">el mapa</a>.'), "tags differ"),
    (dict(a__plain="Not a prediction"), "still the English text"),
    (dict(a__plain="No es una prediction for the city"), "English words left"),
    (dict(a__plain="Una calle segura"), 'says "safe"'),
    (dict(a__plain="No es una  predicción"), "extra spaces"),
    (dict(a__plain="Choques &amp; heridos"), "has an &"),
])
def test_each_mistake_is_caught(over, says):
    assert any(says in e for e in problems(**over).errors), problems(**over).errors


@pytest.mark.parametrize("over", [dict(a__plain=None), dict(a__plain=""), dict(a__n={"one": "", "other": "{n} choques"})])
def test_missing_or_empty_means_not_complete(over):
    assert problems(**over).missing == 1


def test_chinese_and_vietnamese_rules():
    zh = {"a.n": {"other": "{n} 宗車禍"}, "a.hour": "下午3點至6點", "a.link": "請看<a>地圖</a>。", "a.plain": "不是預測"}
    assert not K.check_text("zh-hant", zh, EN).errors and not K.check_text("zh-hant", zh, EN).missing
    assert "English words" in K.check_text("zh-hant", {**zh, "a.plain": "不是 prediction"}, EN).errors[0]
    assert '"safe"' in K.check_text("zh-hant", {**zh, "a.plain": "安全的街道"}, EN).errors[0]
    assert "exactly these forms" in K.check_text("vi", {"a.n": {"one": "{n} vụ", "other": "{n} vụ"}}, EN).errors[0]
    assert not K.check_string("vi", "0.1 miles", "0,1 dặm") and K.check_string("es", "0.1 miles", "0,1 millas")


def test_an_exception_needs_a_reason_and_never_covers_numbers():
    assert not problems(a__plain="Not a prediction", _exceptions={"a.plain": "a name"}).errors
    assert problems(a__plain="Not a prediction", _exceptions={"a.plain": " "}).errors
    assert problems(a__hour="De 3 a 7 p. m.", _exceptions={"a.hour": "because"}).errors


def test_english_catalogue_is_clean():
    assert K.check_english() == []


@pytest.mark.parametrize("lang", list(I.LANGS)[1:])
def test_language_files_have_no_broken_rules(lang):
    """Unfinished is fine here (the build skips that language). Mistakes aren't."""
    assert K.check(lang).errors == []


def test_unfinished_language_is_not_built(monkeypatch, capsys):
    monkeypatch.setattr(K, "check", lambda lang: K.Result(lang, total=9, missing=1 if lang == "vi" else 9))
    assert [L.slug for L in I.site_languages()] == ["en"]
    assert "(vi): not built, 1 of 9" in capsys.readouterr().out


def test_complete_file_with_a_mistake_stops_the_build(monkeypatch):
    monkeypatch.setattr(K, "check", lambda lang: K.Result(lang, total=9, errors=["a.hour: numbers differ"]))
    with pytest.raises(AssertionError, match="has mistakes"):
        I.site_languages()


def test_numbers_and_dates_in_each_language():
    show = {s: I.Lang(s, I.load("en").text).show for s in I.LANGS}
    assert [show[s](1057) for s in I.LANGS] == ["1,057", "1,057", "1,057", "1.057", "1,057"]
    assert show["vi"](12.3) == "12,3" and show["en"]("Jan 2016") == "Jan 2016"
    assert show["zh-hant"]("Jan 2016") == "2016年1月" and show["es"]("Jan 2016") == "ene 2016"


def test_city_page_in_the_fake_language(tmp_path, monkeypatch):
    fake = I.load(I.PSEUDO)
    fake.built = FAKE_BAR
    real = P.city_page
    monkeypatch.setattr(P, "city_page", lambda out, C, libs: real(out, C, libs, fake))
    monkeypatch.setattr(T, "words", lambda page: page)
    try:
        T.render(tmp_path, T.city())
    except FileNotFoundError:           # render() reads the English copy back, and this run only writes the translated one
        pass
    page = next(tmp_path.glob("xx/*/index.html")).read_text(encoding="utf-8")
    assert I.not_in_catalogue(page) == []
    assert '<html lang="en-XA">' in page and page.count('class="langs"') == 1
    assert not re.search("[\ue000-\ue009]", page), "stand-in digits left on the page"
    assert "<style>" not in page and "data-n=" not in page


def test_words_outside_the_catalogue_are_found():
    assert I.not_in_catalogue('<body><p>⟦Hëllö⟧ <span lang="en">Main St</span></p></body>') == []
    assert I.not_in_catalogue("<body><p>⟦Hëllö⟧ there</p></body>")
    assert I.not_in_catalogue('<body><p aria-label="Close">⟦Hëllö⟧</p></body>')


def site(tmp_path, langs, **broken):
    for L in langs:
        f = tmp_path / L.prefix.strip("/") / "pasadena" / "index.html"
        f.parent.mkdir(parents=True)
        links = I.alternates("https://x.example", "pasadena", langs)
        f.write_text(f'<html lang="{L.code}"><link rel="canonical" href="https://x.example{L.prefix}/pasadena/">{links}'
                     '<nav class="langs"><a aria-current="page"></a></nav>'.replace(*broken.get(L.slug, ("", ""))), encoding="utf-8")


def test_language_links_are_checked_in_the_built_pages(tmp_path):
    langs = [I.load("en"), I.load(I.PSEUDO)]
    site(tmp_path / "ok", langs)
    assert I.check_alternates(tmp_path / "ok", "https://x.example", langs) == 2
    for i, bad in enumerate([dict(xx=('hreflang="x-default"', 'hreflang="x"')), dict(en=("/xx/pasadena/", "/xx/")), dict(xx=('lang="en-XA"', 'lang="en"'))]):
        site(tmp_path / str(i), langs, **bad)
        with pytest.raises(AssertionError):
            I.check_alternates(tmp_path / str(i), "https://x.example", langs)
    (tmp_path / "ok/xx/pasadena/index.html").unlink()
    with pytest.raises(AssertionError, match="no translations"):
        I.check_alternates(tmp_path / "ok", "https://x.example", langs)


def test_no_spaces_around_the_chinese_city_name():
    zh = I.load("zh-hans")
    assert zh.finish_page("在 <b>天普市</b> 的车祸，天普市 地图") == "在<b>天普市</b>的车祸，天普市地图"
    assert zh.finish_page("在 <b>Alhambra</b> 的车祸") == "在 <b>Alhambra</b> 的车祸"      # Latin names keep theirs
    assert zh.finish_page("天普市 | Safer SGV") == "天普市 | Safer SGV"


def test_chinese_cleanup_is_fast_on_long_runs_of_tags():
    import time
    zh = I.load("zh-hans")
    page = "天普市。" + '<td class="n">' * 60 + "x"       # "\w+[^>]*" tried every split of every tag: the Dec 31 build never finished
    t = time.perf_counter()
    assert zh.finish_page(page) == page and time.perf_counter() - t < 1
    assert zh.finish_page("好。</b> <i>好") == "好。</b><i>好"
