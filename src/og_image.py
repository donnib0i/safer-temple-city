"""Link-preview cards (1200 x 630 PNG, one per language) for iMessage, Facebook, Nextdoor, WeChat, etc.

Same look and wording as the print flyer (flyer/build_flyer.py), drawn by headless Chrome.
Called from build_site.py after the fonts are in site/fonts.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "flyer"))
from build_flyer import CHROME, T, URL  # noqa: E402

W, H = 1200, 630

CSS = """
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1200px;height:630px;overflow:hidden}
body{background:#2b2e33;color:#fff;font-family:Overpass,"PingFang TC","PingFang SC",sans-serif;
     display:grid;grid-template-columns:600px 1fr;padding:56px 64px 0;position:relative}
:lang(zh-Hans) body,body:lang(zh-Hans){font-family:Overpass,"PingFang SC",sans-serif}
.badge{display:inline-block;background:#0f6b47;border:3px solid #fff;box-shadow:0 0 0 3px #0f6b47;border-radius:6px;
       font-weight:800;font-size:24px;padding:6px 16px 3px}
h1{font-weight:800;font-size:60px;line-height:1.04;letter-spacing:-.01em;margin-top:34px}
:lang(zh) h1{font-size:54px;line-height:1.2;letter-spacing:0;font-weight:700}
.stat{font-size:25px;line-height:1.35;margin-top:24px;color:#e7e8e3;max-width:540px}
.stat b{font-weight:800;color:#fff}.stat em{font-style:normal;color:#c9dc00;font-weight:800}
.chart{display:flex;align-items:flex-end;gap:5px;height:300px;margin-top:70px;margin-left:24px;position:relative}
.bar{flex:1;background:#8f949a;border-radius:2px 2px 0 0;position:relative}
.bar.hot{background:#c9dc00}
.bar span{position:absolute;bottom:100%;left:50%;transform:translateX(-50%);margin-bottom:6px;font-weight:800;
          font-size:20px;color:#c9dc00}
.road{position:absolute;left:0;right:0;bottom:0;height:96px;background:#e7e8e3;display:flex;align-items:center;
      justify-content:center;border-top:8px solid;border-image:repeating-linear-gradient(90deg,#c9dc00 0 56px,#2b2e33 56px 92px) 8}
.url{background:#0f6b47;border:4px solid #fff;box-shadow:0 0 0 4px #0f6b47;border-radius:8px;font-weight:800;
     font-size:44px;padding:4px 28px 0;letter-spacing:-.005em}
"""


def card(lang: str, by_hour: list[int], n: int, font_css: str) -> str:
    t, top = T[lang], max(by_hour)
    bars = "".join(
        f'<div class="bar{" hot" if 15 <= h <= 17 else ""}" style="height:{100 * c / top:.1f}%">'
        f'{f"<span>{c}</span>" if 15 <= h <= 17 else ""}</div>' for h, c in enumerate(by_hour))
    code = {"zh-hant": "zh-Hant", "zh-hans": "zh-Hans"}.get(lang, lang)
    return f"""<!doctype html><html lang="{code}"><head><meta charset="utf-8"><style>{font_css}{CSS}</style></head>
<body><div><span class="badge">Safer Temple City</span><h1>{t['h1']}</h1>
<p class="stat">{t['stat'].format(n=n)}</p></div>
<div class="chart">{bars}</div>
<div class="road"><span class="url">{URL}</span></div></body></html>"""


def build(out_dir: Path, by_hour: list[int], n: int, page_html: str, fonts_dir: Path) -> list[Path]:
    """Write og-<lang>.png into out_dir. page_html: any built landing page (for its @font-face rules)."""
    faces = "\n".join(re.findall(r"@font-face\s*{[^}]*}", page_html))
    faces = faces.replace("url(/fonts/", f"url({fonts_dir.resolve().as_uri()}/")
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for lang in T:
            src = Path(tmp) / f"{lang}.html"
            src.write_text(card(lang, by_hour, n, faces), encoding="utf-8")
            png = out_dir / f"og-{lang}.png"
            subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                            "--force-device-scale-factor=1", "--virtual-time-budget=3000",
                            f"--screenshot={png}", src.as_uri()], check=True, capture_output=True)
            assert png.exists() and png.stat().st_size > 10_000, f"{png} wasn't drawn"
            out.append(png)
    return out
