"""Safer SGV: the wording fix, the walk/bike count, the count check and the old-link redirects. Synthetic data only."""
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_sgv_site as B
import risk_model as RM
import risk_report as RR
import sgv_city_check as K


def _history():
    """4 crashes, one of which hit a person walking AND a person biking."""
    cr = pd.DataFrame({
        "year": 2020, "hour": [8, 16, 21, 12], "is_weekday": True, "is_ksi": [True, False, False, False],
        "number_killed": 0, "is_pedestrian": [True, True, False, False], "is_bicycle": [True, False, True, False],
        "is_motorcycle": False, "LIGHTING": "A", "pcf_viol_category_desc": "Speed", "type_of_collision_desc": "Rear end"})
    hv = pd.DataFrame({"victim_role_desc": ["Pedestrian", "Bicyclist"], "victim_age": [30, 40],
                       "is_ksi": [True, True], "is_killed": False})
    return RR.history(cr, hv, [2020])


def _index_html():
    e = Environment(loader=FileSystemLoader(ROOT / "site_src" / "risk"), autoescape=True)
    e.filters.update(n=lambda x: f"{int(round(x)):,}", r1=lambda x: f"{x:.1f}", r2=lambda x: f"{x:.2f}")
    h = _history()
    top = [dict(score=98, slug="a-and-b", title="A & B", has_page=True, eb_per_yr=0.3, obs=4, obs_ksi=1, h=h)]
    cor = dict(name="A St", slug="a-st", n_inters=5, h=h)
    return e.get_template("index.html.j2").render(
        city=SimpleNamespace(name="X", source="CCRS", exposure=False), base="/sgv/x", period="p", N=1, top=top, rest=[],
        corridors=[cor], validation=None, zero=0, paged=1)


def test_crash_with_a_walker_and_a_biker_counts_once():
    h = _history()
    assert (h["n"], h["ped"], h["bike"]) == (4, 2, 2)
    assert h["walk_bike"] == 3                    # ped + bike would say 4 (Sierra Madre Blvd & Auburn Ave said "5 of 4")
    cells = re.findall(r'<td class="n hide-s">(\d+)</td>', _index_html())
    assert cells == ["4", "1", "3"]               # crashes, severe crashes, walk/bike crashes


def test_ksi_labels_say_crashes_not_people():
    # rendered from the real template, so a wording change there that the fix no longer matches fails here
    card = B.rewrite(_index_html(), temple_city=False)
    assert "4 crashes · 1 that killed or seriously hurt someone</span>" in card
    tile = B.ksi_labels('<b>23</b><span>killed or seriously injured</span>')
    assert tile == '<b>23</b><span>crashes that killed or seriously injured someone</span>'
    desc = "19 intersections on Arrow Hwy, Irwindale: 215 injury crashes, 23 killed or seriously injured (Jan 2016 – Jun 2026)."
    assert "215 injury crashes, 23 that killed or seriously injured someone (Jan" in B.ksi_labels(desc)
    assert B.ksi_labels(card) == card             # running it twice changes nothing


@pytest.mark.parametrize("people", [
    '<b>2,396</b><span>people killed or seriously injured on city streets, 2017-2025</span>',
    '<span class="r">3.58 killed or seriously hurt per 10k / yr</span></a>',
    '<td>Walking/biking and killed or seriously hurt</td><td class="n">4</td>',
])
def test_labels_that_do_count_people_are_left_alone(people):
    assert B.ksi_labels(people) == people


def test_report_template_wording_is_covered_by_the_fix():
    src = (ROOT / "site_src/risk/report.html.j2").read_text(encoding="utf-8")
    assert src.count("{{ h.ksi }}") == 3          # 2 descriptions + 1 tile
    assert B.ksi_labels(re.sub(r"\{\{ h\.(n \| n|ksi) \}\}", "7", src)).count("7 that killed or seriously injured someone (") == 2
    assert "<b>7</b><span>crashes that killed" in B.ksi_labels(src.replace("{{ h.ksi }}", "7"))


def test_every_new_page_counts_visits():
    # Dec 30: the redesign's shared template had no script, so the home, city, school and commute pages counted nobody
    e = Environment(loader=FileSystemLoader(ROOT / "site_src" / "sgv_city"), autoescape=True)
    page = e.get_template("_base.html.j2").render(title="t", description="d", css="", scripts=["/assets/a.js"])
    assert B.counts_visits(page)
    tag = '<script defer src="/_vercel/insights/script.js"></script>'
    assert not B.counts_visits(page.replace(tag, "")) and not B.counts_visits(page + tag)


def test_old_links_redirect_with_a_trailing_slash():
    # trailingSlash rewrites /sgv/x to /sgv/x/ first; a source without the slash then 404s (first deploy, Dec 28)
    r = {x["source"]: x["destination"] for x in B.vercel_json(["el-monte", "temple-city"])["redirects"]}
    assert r["/sgv/:path*/"] == "/:path*/" and r["/risk/:path*/"] == "/temple-city/:path*/"
    assert r["/elmonte/"] == "/el-monte/"


def test_nine_year_total_and_low_years():
    assert K.nine_year_total("155.6") == 1400
    assert K.nine_year_total("361.3") == 3252
    by = {y: 100 for y in range(2016, 2027)} | {2016: 74, 2017: 75, 2020: 10, 2026: 5}
    assert K.low_years(by) == [2016]              # under 75% of the median; 2020-21 and the partial year don't count


def _nodes():
    return pd.DataFrame([   # Irwindale's real shape: two junctions 1.7 mi apart, plus the far end of the east one's merge
        ("WEST", ["ARROW HWY", "LIVE OAK AVE"], 3, 0, 0), ("EAST", ["ARROW HWY", "LIVE OAK AVE"], 3, 8536, -2242),
        ("LEFTOVER", ["LIVE OAK AVE", "ARROW HWY"], 2, 9035, -2219),
        ("T1", ["ELM ST", "OAK ST"], 3, 0, 5000), ("T2", ["ELM ST", "OAK ST"], 3, 100, 5000),   # offset side streets
        ("BEND", ["ELM ST", "FIR ST"], 2, 50, 5000),                                             # 2 legs, no twin
    ], columns=["intersection_id", "street_names", "legs", "x_ft", "y_ft"])


def test_only_the_leftover_node_of_a_merge_is_joined():
    assert RM.split_junctions(_nodes()) == {"LEFTOVER": "EAST"}


def test_merge_moves_crashes_and_is_off_for_temple_city(tmp_path):
    _nodes().assign(geometry=None, highest_class="primary").to_parquet(tmp_path / "intersections.parquet")
    _nodes()[["intersection_id"]].assign(match_eligible=True).to_parquet(tmp_path / "intersection_crash_counts.parquet")
    ids = ["WEST", "EAST", "LEFTOVER", "LEFTOVER", None]
    cr = pd.DataFrame({"CASE_ID": range(5)})
    cr.to_parquet(tmp_path / "crashes.parquet")
    cr.to_parquet(tmp_path / "victims.parquet")
    cr.assign(intersection_id=ids).to_parquet(tmp_path / "crashes_matched.parquet")
    city = lambda on: SimpleNamespace(processed=tmp_path, exposure=False, merge_split=on)
    on, off = RM.load_frames(city(True)), RM.load_frames(city(False))
    assert on["crashes"]["intersection_id"].value_counts().to_dict() == {"EAST": 3, "WEST": 1}   # none lost
    assert len(on["crashes"]) == 5 and "LEFTOVER" not in set(on["inters"]["intersection_id"])
    assert off["crashes"]["intersection_id"].value_counts()["LEFTOVER"] == 2 and len(off["inters"]) == 6
    assert not RM.load_city("temple-city").merge_split and RM.load_city("irwindale").merge_split


def test_far_apart_corners_with_one_name_say_which_end():
    sc = _nodes().query("intersection_id != 'LEFTOVER'").assign(title=lambda d: d["street_names"].map(" & ".join))
    t = dict(zip(sc["intersection_id"], RR.end_labels(sc)))
    assert t["WEST"] == "ARROW HWY & LIVE OAK AVE (west end)" and t["EAST"].endswith("(east end)")
    assert t["T1"] == t["T2"] == "ELM ST & OAK ST"
