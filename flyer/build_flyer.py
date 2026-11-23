"""Print flyer (no QR code), all five languages -> flyer/flyer.html + PDF.

Size: US Letter with 1/8 in bleed on every side (8.75 x 11.25 in), ready for a print shop.
Numbers come from the pipeline (src/audience.py), never typed by hand.

    make flyer        # or: .venv/bin/python flyer/build_flyer.py
"""
from __future__ import annotations

import html
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import audience  # noqa: E402
import build_map as bm  # noqa: E402

OUT_HTML = ROOT / "flyer" / "flyer.html"
OUT_PDF = ROOT / "flyer" / "Safer-Temple-City-Flyer-All-Languages-PrintShop-Bleed.pdf"
URL = "safer-temple-city.com"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

# {n} = weekday 3-6 PM injury crashes.
T = {
    "en": dict(
        place="Temple City, California",
        h1="Want a safer<br>route home?",
        sub="In Temple City, crashes peak right after school.",
        stat="<b>{n} injury crashes</b> on weekdays from <em>3–6 PM</em>, the most of any 3 hours in the week.",
        axis=["12 AM", "6 AM", "Noon", "3 PM", "6 PM", "9 PM"],
        chart="Weekday injury crashes by hour, 2015–2026",
        steps=["Visit the site", "Tap <b>After school</b><br>(or <b>Age 65+</b>)", "Find your way home"],
        see="See the crash map",
        type="Type it into your phone’s browser. Free, no app needed.",
        note="Used the map? Leave a short note on the site.",
        foot="Made by Dante Fernandez, Temple City resident. Not a city project. Data: UC Berkeley TIMS, 2015–2026.",
    ),
    "zh-hant": dict(
        place="加州天普市（Temple City）",
        h1="想要一條更安全的<br>回家路線嗎？",
        sub="天普市的車禍，在放學後最多。",
        stat="平日<em>下午3點至6點</em>共發生 <b>{n} 宗有人受傷的車禍</b>，是一週中最多的三個小時。",
        axis=["午夜", "上午6點", "中午", "下午3點", "下午6點", "晚上9點"],
        chart="平日各時段受傷車禍數，2015–2026",
        steps=["前往網站", "選擇<b>「放學後」</b><br>（或<b>「65歲以上」</b>）", "找到您回家的路"],
        see="查看車禍地圖",
        type="在手機瀏覽器輸入網址即可。免費，不用下載程式。",
        note="用過地圖嗎？歡迎在網站上留下簡短留言。",
        foot="天普市居民 Dante Fernandez 製作。非市政府項目。資料：加州大學柏克萊分校 TIMS，2015–2026。",
    ),
    "zh-hans": dict(
        place="加州天普市（Temple City）",
        h1="想要一条更安全的<br>回家路线吗？",
        sub="天普市的车祸，在放学后最多。",
        stat="工作日<em>下午3点至6点</em>共发生 <b>{n} 起有人受伤的车祸</b>，是一周中最多的三个小时。",
        axis=["午夜", "上午6点", "中午", "下午3点", "下午6点", "晚上9点"],
        chart="工作日各时段受伤车祸数，2015–2026",
        steps=["打开网站", "选择<b>“放学后”</b><br>（或<b>“65岁以上”</b>）", "找到您回家的路"],
        see="查看车祸地图",
        type="在手机浏览器输入网址即可。免费，无需下载应用。",
        note="用过地图吗？欢迎在网站上留下简短留言。",
        foot="天普市居民 Dante Fernandez 制作。非市政府项目。数据：加州大学伯克利分校 TIMS，2015–2026。",
    ),
    "vi": dict(
        place="Temple City, California",
        h1="Bạn muốn đường<br>về nhà an toàn hơn?",
        sub="Ở Temple City, tai nạn nhiều nhất ngay sau giờ tan học.",
        stat="<b>{n} vụ tai nạn có người bị thương</b> vào ngày thường từ <em>3–6 giờ chiều</em>, nhiều nhất trong tuần.",
        axis=["0 giờ", "6 giờ", "12 giờ", "15 giờ", "18 giờ", "21 giờ"],
        chart="Tai nạn có người bị thương theo giờ, ngày thường, 2015–2026",
        steps=["Vào trang web", "Chọn <b>Sau giờ học</b><br>(hoặc <b>Từ 65 tuổi</b>)", "Tìm đường về nhà"],
        see="Xem bản đồ tai nạn",
        type="Gõ địa chỉ vào trình duyệt điện thoại. Miễn phí, không cần cài ứng dụng.",
        note="Đã dùng bản đồ? Hãy để lại vài dòng trên trang web.",
        foot="Do Dante Fernandez, cư dân Temple City, thực hiện. Không phải dự án của thành phố. Dữ liệu: UC Berkeley TIMS, 2015–2026.",
    ),
    "es": dict(
        place="Temple City, California",
        h1="¿Quiere una ruta<br>más segura a casa?",
        sub="En Temple City, los choques aumentan a la salida de la escuela.",
        stat="<b>{n} choques con heridos</b> entre semana de <em>3 a 6 p.&nbsp;m.</em>, más que en cualquier otro bloque de 3 horas.",
        axis=["12 a.&nbsp;m.", "6 a.&nbsp;m.", "Mediodía", "3 p.&nbsp;m.", "6 p.&nbsp;m.", "9 p.&nbsp;m."],
        chart="Choques con heridos entre semana, por hora, 2015–2026",
        steps=["Visite el sitio", "Toque <b>Salida escolar</b><br>(o <b>65 o más</b>)", "Busque su camino a casa"],
        see="Vea el mapa de choques",
        type="Escríbalo en el navegador de su teléfono. Gratis, sin descargar nada.",
        note="¿Usó el mapa? Deje una nota breve en el sitio.",
        foot="Hecho por Dante Fernandez, residente de Temple City. No es un proyecto de la ciudad. Datos: UC Berkeley TIMS, 2015–2026.",
    ),
}
LANG_NAMES = ["English", "繁體中文", "简体中文", "Tiếng Việt", "Español"]
AXIS_HOURS = [0, 6, 12, 15, 18, 21]

CSS = """
@font-face{font-family:Overpass;font-weight:100 900;src:url(../cache/fonts/overpass-c7b3c1f5.woff2) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:Overpass;font-weight:100 900;src:url(../cache/fonts/overpass-9feae428.woff2) format('woff2');unicode-range:U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB}
@font-face{font-family:Literata;font-weight:200 900;src:url(../cache/fonts/literata-87bf0650.woff2) format('woff2');unicode-range:U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+0304,U+0308,U+0329,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD}
@font-face{font-family:Literata;font-weight:200 900;src:url(../cache/fonts/literata-2679bfd9.woff2) format('woff2');unicode-range:U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB}
@page{size:8.75in 11.25in;margin:0}
:root{--asphalt:#2b2e33;--asphalt-2:#3a3e44;--concrete:#e7e8e3;--ink:#1c1f23;--muted:#565c63;
      --sign:#0f6b47;--zone:#c9dc00;--paint:#fff;--bar:#8f949a}
*{box-sizing:border-box;margin:0;padding:0}
html,body{background:#888}
body{font-family:Overpass,"PingFang TC","PingFang SC",sans-serif;color:var(--ink);
     -webkit-print-color-adjust:exact;print-color-adjust:exact}
.serif{font-family:Literata,"PingFang TC","PingFang SC",serif}
:lang(zh-Hans) body,.page:lang(zh-Hans){font-family:Overpass,"PingFang SC",sans-serif}
.page:lang(zh-Hans) .serif{font-family:Literata,"PingFang SC",serif}
/* 8.75 x 11.25 in; the trim is 0.125 in in from each edge, keep text 0.5 in in from the edge */
.page{width:8.75in;height:11.25in;position:relative;overflow:hidden;background:var(--concrete);
      display:flex;flex-direction:column;break-after:page;margin:0 auto}
.page:last-child{break-after:auto}
.pad{padding-left:.6in;padding-right:.6in}
.top{background:var(--asphalt);color:var(--paint);display:flex;justify-content:space-between;align-items:center;
     padding-top:.42in;padding-bottom:.16in}
.badge{background:var(--sign);color:var(--paint);border:2px solid var(--paint);border-radius:4px;
       box-shadow:0 0 0 2px var(--sign);font-weight:800;font-size:13pt;padding:.04in .13in .02in;letter-spacing:.01em}
.place{font-size:9.5pt;letter-spacing:.06em;font-weight:600;opacity:.92}
.hero{padding-top:.32in;padding-bottom:.24in}
h1{font-weight:800;font-size:44pt;line-height:1.02;letter-spacing:-.015em}
:lang(zh) h1{font-size:40pt;line-height:1.18;letter-spacing:0;font-weight:700}
.sub{font-size:15pt;margin-top:.16in;line-height:1.3}
.lane{height:.07in;background:repeating-linear-gradient(90deg,var(--zone) 0 .42in,transparent .42in .7in);
      background-color:var(--asphalt)}
.chart{background:var(--asphalt);color:var(--paint);padding-top:.22in;padding-bottom:.18in}
.chart .cap{font-size:8.5pt;letter-spacing:.05em;opacity:.75;font-weight:600;text-transform:uppercase}
:lang(zh) .chart .cap{text-transform:none;letter-spacing:.02em}
.stat{font-size:14pt;line-height:1.32;margin-top:.06in;font-weight:400}
.stat b{font-weight:800}.stat em{font-style:normal;color:var(--zone);font-weight:800}
.bars{display:flex;align-items:flex-end;gap:.055in;height:1.3in;margin-top:.24in;position:relative}
.bar{flex:1;background:var(--bar);position:relative;border-radius:1px 1px 0 0}
.bar.hot{background:var(--zone)}
.bar span{position:absolute;bottom:100%;left:50%;transform:translateX(-50%);margin-bottom:.03in;
          font-weight:800;font-size:10pt;color:var(--zone)}
.zone{position:absolute;bottom:0;border:1.5px dashed var(--zone);border-bottom:0;pointer-events:none}
.axis{position:relative;height:.24in;border-top:1px solid #6b7077;margin-top:0}
.axis i{position:absolute;top:.06in;font-style:normal;font-size:8.5pt;opacity:.8;transform:translateX(-50%);white-space:nowrap}
.axis i.hot{color:var(--zone);opacity:1;font-weight:800}
.axis i:first-child{transform:none}
.steps{display:grid;grid-template-columns:repeat(3,1fr);gap:.16in;padding-top:.3in}
.step{background:var(--paint);border-radius:6px;padding:.16in .16in .18in;border-top:5px solid var(--sign);
      box-shadow:0 1px 0 rgba(0,0,0,.08)}
.num{width:.34in;height:.34in;border-radius:50%;background:var(--sign);color:var(--paint);display:flex;
     align-items:center;justify-content:center;font-weight:800;font-size:12pt;margin-bottom:.1in}
.step p{font-size:12pt;line-height:1.3;font-weight:600}
.step b{font-weight:800}
.go{margin-top:.26in;background:var(--paint);border-radius:8px;padding:.24in .3in .26in;text-align:center;
    border:2px solid var(--ink)}
.go h2{font-size:19pt;font-weight:800}
.url{display:inline-block;margin-top:.12in;background:var(--sign);color:var(--paint);border-radius:6px;
     border:3px solid var(--paint);box-shadow:0 0 0 3px var(--sign);font-weight:800;font-size:34pt;
     letter-spacing:-.005em;padding:.06in .24in .02in;white-space:nowrap}
.type{font-size:11pt;margin-top:.16in;color:var(--muted)}
.langs{font-size:10pt;margin-top:.08in;font-weight:600}
.langs span+span::before{content:"·";color:var(--muted);font-weight:400;margin:0 .45em}
.note{margin-top:.22in;margin-bottom:.3in;font-size:12.5pt;text-align:center}
.note::before{content:"✎  ";color:var(--sign);font-weight:800}
.foot{margin-top:auto;padding-bottom:.42in}
.foot p{border-top:1px solid #b9bbb4;padding-top:.09in;font-size:8pt;color:var(--muted);line-height:1.4}
@media screen{body{padding:24px 0}.page{margin-bottom:24px;box-shadow:0 4px 24px rgba(0,0,0,.3)}}
"""


def page(lang: str, t: dict, by_hour: list[int], n: int) -> str:
    top = max(by_hour)
    bars = []
    for h, c in enumerate(by_hour):
        hot = 15 <= h <= 17
        label = f"<span>{c}</span>" if hot else ""
        bars.append(f'<div class="bar{" hot" if hot else ""}" style="height:{100 * c / top:.1f}%">{label}</div>')
    # dashed box around 3-6 PM: 24 columns, gap .055in
    col = "((100% - 23 * .055in) / 24)"
    zone = (f'<div class="zone" style="left:calc(15 * ({col} + .055in) - .03in);'
            f'width:calc(3 * {col} + 2 * .055in + .06in);height:calc(100% + .26in)"></div>')
    axis = "".join(
        f'<i class="{"hot" if h == 15 else ""}" style="left:calc({h} * ({col} + .055in){" + " + col + " / 2" if h else ""})">{a}</i>'
        for h, a in zip(AXIS_HOURS, t["axis"]))
    steps = "".join(f'<div class="step"><div class="num">{i}</div><p>{s}</p></div>'
                    for i, s in enumerate(t["steps"], 1))
    langs = "".join(f"<span>{html.escape(x)}</span>" for x in LANG_NAMES)
    return f"""
<section class="page" lang="{lang}">
  <header class="top pad"><span class="badge">Safer Temple City</span><span class="place">{t['place']}</span></header>
  <div class="hero pad">
    <h1>{t['h1']}</h1>
    <p class="sub serif">{t['sub']}</p>
  </div>
  <div class="lane"></div>
  <div class="chart pad">
    <p class="cap">{t['chart']}</p>
    <p class="stat">{t['stat'].format(n=n)}</p>
    <div class="bars">{''.join(bars)}{zone}</div>
    <div class="axis">{axis}</div>
  </div>
  <div class="pad">
    <div class="steps">{steps}</div>
    <div class="go">
      <h2>{t['see']}</h2>
      <div class="url">{URL}</div>
      <p class="type serif">{t['type']}</p>
      <p class="langs">{langs}</p>
    </div>
    <p class="note serif">{t['note']}</p>
  </div>
  <footer class="foot pad"><p>{t['foot']}</p></footer>
</section>"""


def main() -> None:
    c, counts, v, *_ = bm.load()
    a = audience.audience_stats(c, v, counts)
    by_hour, n = a["weekday_by_hour"], a["after_school"]
    assert n == sum(by_hour[15:18]), "3-6 PM total doesn't match the hourly bars"
    pages = "".join(page(lang, t, by_hour, n) for lang, t in T.items())
    OUT_HTML.write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Safer Temple City flyer</title>
<style>{CSS}</style></head><body>{pages}
</body></html>""", encoding="utf-8")
    print(f"wrote {OUT_HTML.relative_to(ROOT)}  (3–6 PM weekday crashes: {n}; peak hours {by_hour[15:18]})")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--virtual-time-budget=5000", f"--print-to-pdf={OUT_PDF}", OUT_HTML.as_uri()],
                   check=True, capture_output=True)
    print(f"wrote {OUT_PDF.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
