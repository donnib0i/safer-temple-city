"""Social carousels: 5 slides each, for 小红书 (简体, 3:4) and Instagram (English, 4:5).

Numbers come from the pipeline (src/audience.py, build_map.top intersections), never typed by hand.

    .venv/bin/python flyer/build_social.py   ->  flyer/social/<set>/slide-N.png + caption.txt
"""
from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "flyer"))
import audience  # noqa: E402
import build_map as bm  # noqa: E402
from build_flyer import CHROME, URL  # noqa: E402

OUT = ROOT / "flyer" / "social"
LA = "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD"
FONTS = (ROOT / "site" / "fonts").as_uri()

SETS = {
    "xiaohongshu-zh-hans": dict(
        lang="zh-Hans", size=(1080, 1440), path="zh-hans/",
        s1_kicker="天普市 Temple City · 2015–2026",
        s1_h="天普市的车祸，<br>在放学后最多",
        s1_stat="工作日<em>下午3–6点</em>，有人受伤的车祸共 <b>{n}</b> 起，是一周中最多的三个小时。",
        axis=["午夜", "上午6点", "中午", "下午3点", "下午6点", "晚上9点"],
        s2_h="看看你家附近<br>哪里最常出事",
        steps=["打开 <b>{url}</b>", "点<b>“放学后”</b><br>（长辈请点<b>“65岁以上”</b>）", "找一条更安全的回家路线"],
        s3_h="长辈走路要更小心",
        s3_big="{sr_pct}",
        s3_text="65岁以上的长辈走路或骑车被撞，<b>{sr_pct}</b> 受重伤或死亡。<br>所有年龄：{all_pct}。",
        s4_h="车祸最多的三个路口<br>都在 Las Tunas Dr",
        s4_unit="起车祸",
        s5_h="免费地图，<br>支持中文",
        s5_text="免费 · 不用下载 · 不用注册",
        foot="天普市居民 Dante Fernandez 制作。个人项目，非市政府项目。数据：加州大学伯克利分校 TIMS。",
        caption=("天普市的车祸，在放学后最多 🚸\n\n"
                 "我是天普市居民，整理了2015到2026年天普市所有有人受伤的车祸。"
                 "工作日下午3点到6点，也就是孩子放学走路回家的时间，共发生{n}起，是一周中最多的三个小时。\n\n"
                 "我做了一个免费地图（有中文）：打开 {url}/zh-hans/ ，点“放学后”，就能看到学校附近哪里最常出事。"
                 "家里有长辈的，点“65岁以上”。\n\n"
                 "个人项目，非市政府项目。用过的话，欢迎在网站上留言。\n\n"
                 "#天普市 #TempleCity #圣盖博谷 #洛杉矶生活 #洛杉矶华人 #上学安全 #交通安全 #带娃日常"),
    ),
    "instagram-en": dict(
        lang="en", size=(1080, 1350), path="",
        s1_kicker="Temple City, CA · 2015–2026",
        s1_h="Crashes peak<br>right after school",
        s1_stat="<b>{n} injury crashes</b> on weekdays from <em>3–6 PM</em>, the most of any 3 hours in the week.",
        axis=["12 AM", "6 AM", "Noon", "3 PM", "6 PM", "9 PM"],
        s2_h="See where crashes<br>happen near you",
        steps=["Go to <b>{url}</b>", "Tap <b>After school</b><br>(or <b>Age 65+</b>)", "Find a safer way home"],
        s3_h="Older neighbors<br>get hurt worse",
        s3_big="{sr_pct}",
        s3_text="of people 65+ hit while walking or biking were killed or seriously hurt.<br>All ages: {all_pct}.",
        s4_h="The 3 worst intersections<br>are all on Las Tunas",
        s4_unit="crashes",
        s5_h="Free map,<br>5 languages",
        s5_text="Free · No app · No sign-up",
        foot="Made by Dante Fernandez, Temple City resident. Personal project, not a city project. Data: UC Berkeley TIMS.",
        caption=("Temple City's injury crashes peak right after school. 🚸\n\n"
                 "I mapped every injury crash in Temple City from 2015 to 2026. Weekdays 3–6 PM had {n}, "
                 "more than any other 3 hours of the week, right when kids walk home.\n\n"
                 "Free map in English, 繁體中文, 简体中文, Tiếng Việt and Español: {url} (link in bio). "
                 "Tap \"After school\" or \"Age 65+\" to see where those crashes happened.\n\n"
                 "Personal project, not a city one.\n\n"
                 "#TempleCity #SGV #SanGabrielValley #626 #SafeRoutesToSchool #VisionZero #TrafficSafety"),
    ),
}

CSS = """
@font-face{{font-family:Overpass;font-weight:100 900;src:url({F}/overpass-c7b3c1f5.woff2) format('woff2');unicode-range:{LA}}}
@font-face{{font-family:Literata;font-weight:200 900;src:url({F}/literata-87bf0650.woff2) format('woff2');unicode-range:{LA}}}
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{width:{W}px;height:{H}px;overflow:hidden}}
body{{font-family:Overpass,"PingFang SC","PingFang TC",sans-serif;background:#2b2e33;color:#fff;
     padding:84px 80px;display:flex;flex-direction:column;position:relative}}
.badge{{align-self:flex-start;background:#0f6b47;border:4px solid #fff;box-shadow:0 0 0 4px #0f6b47;border-radius:8px;
        font-weight:800;font-size:30px;padding:6px 20px 2px}}
.kicker{{margin-top:44px;font-size:28px;font-weight:700;letter-spacing:.06em;color:#c9dc00}}
h1{{font-weight:800;font-size:86px;line-height:1.08;letter-spacing:-.01em;margin-top:18px}}
:lang(zh-Hans) h1{{font-size:84px;line-height:1.22;letter-spacing:.01em;font-weight:700}}
.stat{{font-size:38px;line-height:1.4;margin-top:34px;color:#e7e8e3}}
.stat b{{color:#fff;font-weight:800}} .stat em,.hl{{font-style:normal;color:#c9dc00;font-weight:800}}
.bars{{display:flex;align-items:flex-end;gap:7px;height:330px;margin-top:auto;position:relative}}
.bar{{flex:1;background:#8f949a;border-radius:3px 3px 0 0;position:relative}}
.bar.hot{{background:#c9dc00}}
.bar span{{position:absolute;bottom:100%;left:50%;transform:translateX(-50%);margin-bottom:8px;font-weight:800;font-size:28px;color:#c9dc00}}
.axis{{position:relative;height:44px;border-top:2px solid #6b7077}}
.axis i{{position:absolute;top:10px;font-style:normal;font-size:24px;opacity:.8;transform:translateX(-50%);white-space:nowrap}}
.axis i:first-child{{transform:none}} .axis i.hot{{color:#c9dc00;opacity:1;font-weight:800}}
.light{{background:#e7e8e3;color:#1c1f23}}
.steps{{margin-top:60px;display:flex;flex-direction:column;gap:28px}}
.step{{display:flex;gap:30px;align-items:center;background:#fff;border-radius:14px;padding:32px 36px;border-left:12px solid #0f6b47}}
.num{{flex:none;width:76px;height:76px;border-radius:50%;background:#0f6b47;color:#fff;display:flex;align-items:center;
      justify-content:center;font-weight:800;font-size:40px}}
.step p{{font-size:40px;line-height:1.3;font-weight:600}} .step b{{font-weight:800}}
.big{{font-weight:800;font-size:300px;line-height:1;color:#c9dc00;margin-top:auto;letter-spacing:-.03em}}
.text{{font-size:42px;line-height:1.4;margin-top:20px;color:#e7e8e3}} .text b{{color:#c9dc00}}
.rows{{margin-top:70px;display:flex;flex-direction:column;gap:22px}}
.row{{display:flex;align-items:center;gap:28px;background:#3a3e44;border-radius:14px;padding:30px 36px}}
.rank{{font-weight:800;font-size:44px;color:#c9dc00;width:50px}}
.name{{font-size:40px;font-weight:700;flex:1;line-height:1.15}}
.cnt{{font-weight:800;font-size:64px}} .cnt small{{font-size:26px;font-weight:600;opacity:.8;margin-left:8px}}
.url{{align-self:center;margin-top:auto;background:#0f6b47;border:6px solid #fff;box-shadow:0 0 0 6px #0f6b47;border-radius:12px;
      font-weight:800;font-size:66px;padding:10px 36px 2px;white-space:nowrap}}
.langs{{text-align:center;font-size:32px;margin-top:40px;font-weight:600}}
.sub{{text-align:center;font-size:34px;margin-top:18px;opacity:.85}}
.foot{{position:absolute;left:80px;right:80px;bottom:44px;font-size:22px;opacity:.7;line-height:1.4;font-family:Literata,"PingFang SC",serif}}
.light .foot{{opacity:.6}}
.page{{position:absolute;top:96px;right:80px;font-size:26px;font-weight:700;opacity:.6}}
"""


def chart(by_hour: list[int], axis: list[str]) -> str:
    top = max(by_hour)
    bars = "".join(f'<div class="bar{" hot" if 15 <= h <= 17 else ""}" style="height:{100 * c / top:.1f}%">'
                   f'{f"<span>{c}</span>" if 15 <= h <= 17 else ""}</div>' for h, c in enumerate(by_hour))
    col = "((100% - 23 * 7px) / 24)"
    ticks = "".join(f'<i class="{"hot" if h == 15 else ""}" style="left:calc({h} * ({col} + 7px){" + " + col + " / 2" if h else ""})">{a}</i>'
                    for h, a in zip([0, 6, 12, 15, 18, 21], axis))
    return f'<div class="bars">{bars}</div><div class="axis">{ticks}</div>'


def slides(cfg: dict, d: dict) -> list[tuple[str, str]]:
    url = URL
    f = lambda s: s.format(url=url, **d)
    foot = f'<p class="foot">{cfg["foot"]}</p>'
    badge = '<span class="badge">Safer Temple City</span>'
    pg = lambda i: f'<span class="page">{i}/5</span>'
    rows = "".join(f'<div class="row"><span class="rank">{i}</span><span class="name">{n}</span>'
                   f'<span class="cnt">{c}<small>{cfg["s4_unit"]}</small></span></div>'
                   for i, (n, c) in enumerate(d["top3"], 1))
    steps = "".join(f'<div class="step"><span class="num">{i}</span><p>{f(s)}</p></div>'
                    for i, s in enumerate(cfg["steps"], 1))
    return [
        ("", f'{badge}{pg(1)}<p class="kicker">{cfg["s1_kicker"]}</p><h1>{cfg["s1_h"]}</h1>'
             f'<p class="stat">{f(cfg["s1_stat"])}</p>{chart(d["by_hour"], cfg["axis"])}<div style="height:70px"></div>{foot}'),
        ("light", f'{badge}{pg(2)}<h1 style="margin-top:60px">{cfg["s2_h"]}</h1><div class="steps">{steps}</div>{foot}'),
        ("", f'{badge}{pg(3)}<h1 style="margin-top:60px">{cfg["s3_h"]}</h1><div class="big">{f(cfg["s3_big"])}</div>'
             f'<p class="text">{f(cfg["s3_text"])}</p><div style="height:120px"></div>{foot}'),
        ("", f'{badge}{pg(4)}<h1 style="margin-top:60px">{cfg["s4_h"]}</h1><div class="rows">{rows}</div>{foot}'),
        ("light", f'{badge}{pg(5)}<h1 style="margin-top:60px">{cfg["s5_h"]}</h1><div class="url">{url}</div>'
                  f'<p class="langs">English · 繁體中文 · 简体中文 · Tiếng Việt · Español</p>'
                  f'<p class="sub">{cfg["s5_text"]}</p><div style="height:160px"></div>{foot}'),
    ]


def main() -> None:
    c, counts, v, *_ = bm.load()
    a = audience.audience_stats(c, v, counts)
    sr = a["seniors"]
    top = counts.sort_values("crashes_total", ascending=False).head(3)
    d = dict(
        n=a["after_school"], by_hour=a["weekday_by_hour"],
        sr_pct=audience.pct(sr["walk_bike_ksi"], sr["walk_bike"]),
        all_pct=f"{100 * a['all_walk_bike_ksi_pct']:.0f}%",
        top3=[(bm.title_name(r["name"]).replace(" & ", " &amp; "), int(r["crashes_total"])) for _, r in top.iterrows()],
    )
    assert d["n"] == sum(d["by_hour"][15:18])
    assert all("Las Tunas" in n for n, _ in d["top3"]), f"top 3 aren't all on Las Tunas any more: {d['top3']}"
    for name, cfg in SETS.items():
        W, H = cfg["size"]
        out = OUT / name
        out.mkdir(parents=True, exist_ok=True)
        css = CSS.format(F=FONTS, LA=LA, W=W, H=H)
        with tempfile.TemporaryDirectory() as tmp:
            for i, (cls, body) in enumerate(slides(cfg, d), 1):
                src = Path(tmp) / f"{i}.html"
                src.write_text(f'<!doctype html><html lang="{cfg["lang"]}"><head><meta charset="utf-8"><style>{css}</style></head>'
                               f'<body class="{cls}">{body}</body></html>', encoding="utf-8")
                png = out / f"slide-{i}.png"
                subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                                "--force-device-scale-factor=1", "--virtual-time-budget=3000", f"--screenshot={png}",
                                src.as_uri()], check=True, capture_output=True)
        (out / "caption.txt").write_text(cfg["caption"].format(n=d["n"], url=URL) + "\n", encoding="utf-8")
        print(f"wrote {out.relative_to(ROOT)}/ (5 slides + caption)")
    print(d["top3"], d["sr_pct"], d["all_pct"])


if __name__ == "__main__":
    main()
