"""Languages for the public site: English (the original) plus Traditional Chinese, Simplified Chinese,
Vietnamese and Spanish.

Each language is a static copy of the site under its own path (/zh-hant/, /zh-hans/, /vi/, /es/), so the
landing page stays script-free. Long text lives in templates you can edit directly:

    site_src/landing/<lang>.html.j2      landing page
    site_src/map_panel/<lang>.html.j2    map side panel

This module holds the short strings the map builds in code (legend, popups, buttons), the translated
TIMS category names, and date/hour formatting. The translations were written with AI help and should be
read by a native speaker before they are promoted; translated pages say so in their footer.
"""
from __future__ import annotations

import json

import audience

LANGS = {
    "en": dict(code="en", name="English", prefix=""),
    "zh-hant": dict(code="zh-Hant", name="繁體中文", prefix="zh-hant/"),
    "zh-hans": dict(code="zh-Hans", name="简体中文", prefix="zh-hans/"),
    "vi": dict(code="vi", name="Tiếng Việt", prefix="vi/"),
    "es": dict(code="es", name="Español", prefix="es/"),
}

ES_MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
             "octubre", "noviembre", "diciembre"]
NBSP = " "


# ----------------------------------------------------------------------------------------------
# dates and hours
# ----------------------------------------------------------------------------------------------
def hour_label(h: int, lang: str) -> str:
    """3 PM / 下午3點 / 3 giờ chiều / 3 p. m."""
    h %= 24
    twelve = (h % 12) or 12
    if lang == "en":
        return audience.hour_label(h)
    if lang.startswith("zh"):
        part = "凌晨" if h < 6 else "上午" if h < 12 else "中午" if h == 12 else "下午" if h < 18 else "晚上"
        return f"{part}{twelve}{'點' if lang == 'zh-hant' else '点'}"
    if lang == "vi":
        part = "đêm" if h == 0 else "sáng" if h < 11 else "trưa" if h < 13 else "chiều" if h < 18 else "tối"
        return f"{twelve} giờ {part}"
    if lang == "es":
        return f"{twelve}{NBSP}{'a.' if h < 12 else 'p.'}{NBSP}m."
    raise KeyError(lang)


def hour_range(h: int, lang: str) -> str:
    """One-hour window for a crash popup."""
    if lang == "vi":
        return f"{h}h–{(h + 1) % 24}h"
    return f"{hour_label(h, lang)}–{hour_label(h + 1, lang)}"


def window_label(start: int, lang: str) -> str:
    """A 3-hour window: 'noon to 3 PM'."""
    a, b = hour_label(start, lang), hour_label(start + 3, lang)
    if lang == "en":
        return f"{a} to {b}".replace("12 PM", "noon")
    if lang.startswith("zh"):
        return f"{a}至{b}"
    if lang == "vi":
        return f"{a} đến {b}"
    s = f"de las {a} a las {b}".replace(f"de las 12{NBSP}p.{NBSP}m.", "del mediodía")
    return s.replace("las 1" + NBSP, "la 1" + NBSP)


def month_year(dt, lang: str, long: bool = False) -> str:
    if lang == "en":
        return f"{dt:%B %Y}" if long else f"{dt:%b %Y}"
    if lang.startswith("zh"):
        return f"{dt.year}年{dt.month}月"
    if lang == "vi":
        return f"tháng {dt.month}/{dt.year}"
    m = ES_MONTHS[dt.month - 1]
    return f"{m} de {dt.year}" if long else f"{m[:3]} {dt.year}"


def month_name(dt, lang: str) -> str:
    if lang == "en":
        return f"{dt:%B}"
    if lang.startswith("zh"):
        return f"{dt.month}月"
    if lang == "vi":
        return f"tháng {dt.month}"
    return ES_MONTHS[dt.month - 1]


def period_short(a, b, lang: str, spaced: bool = False) -> str:
    dash = " – " if spaced else "–"
    return f"{month_year(a, lang)}{dash}{month_year(b, lang)}"


def period_long(a, b, lang: str) -> str:
    joiner = {"en": " to ", "zh-hant": "至", "zh-hans": "至", "vi": " đến ", "es": " a "}[lang]
    return f"{month_year(a, lang, True)}{joiner}{month_year(b, lang, True)}"


def partial_year_label(dt, lang: str) -> str:
    """'Jan–Jun' for a partial last year."""
    if lang == "en":
        return f"Jan–{dt:%b}"
    if lang.startswith("zh"):
        return f"1–{dt.month}月"
    if lang == "vi":
        return f"tháng 1–{dt.month}"
    return f"ene–{ES_MONTHS[dt.month - 1][:3]}"


# ----------------------------------------------------------------------------------------------
# TIMS categories (keys are the English values in the data)
# ----------------------------------------------------------------------------------------------
_T = lambda *xs: dict(zip(["zh-hant", "zh-hans", "vi", "es"], xs))  # noqa: E731

CAUSES = {
    "Automobile right of way": _T("未讓其他車輛先行", "未让其他车辆先行", "Không nhường đường cho xe khác", "No ceder el paso a otro vehículo"),
    "Driving or bicycling under the influence": _T("酒後或藥後駕車／騎車", "酒后或药后驾车／骑车", "Lái xe hoặc đạp xe khi say rượu, dùng chất kích thích",
                                                   "Conducir o andar en bicicleta bajo los efectos del alcohol o drogas"),
    "Following too closely": _T("跟車太近", "跟车太近", "Chạy quá sát xe phía trước", "Seguir demasiado cerca"),
    "Hazardous parking": _T("危險停車", "危险停车", "Đỗ xe nguy hiểm", "Estacionamiento peligroso"),
    "Improper passing": _T("不當超車", "不当超车", "Vượt xe sai quy định", "Rebase indebido"),
    "Improper turning": _T("不當轉彎", "不当转弯", "Rẽ sai quy định", "Vuelta indebida"),
    "Not stated": _T("未註明", "未注明", "Không ghi rõ", "No indicado"),
    "Other hazardous violation": _T("其他危險違規", "其他危险违规", "Vi phạm nguy hiểm khác", "Otra infracción peligrosa"),
    "Other improper driving": _T("其他不當駕駛", "其他不当驾驶", "Lái xe sai cách khác", "Otra forma de conducir indebida"),
    "Other than driver (or pedestrian)": _T("非駕駛者（或行人）因素", "非驾驶者（或行人）因素", "Không do người lái xe (hoặc người đi bộ)",
                                            "Causa ajena al conductor (o peatón)"),
    "Pedestrian right of way": _T("未讓行人先行", "未让行人先行", "Không nhường đường cho người đi bộ", "No ceder el paso al peatón"),
    "Pedestrian violation": _T("行人違規", "行人违规", "Người đi bộ vi phạm", "Infracción del peatón"),
    "Traffic signals and signs": _T("違反交通燈號或標誌", "违反交通信号或标志", "Vi phạm đèn hoặc biển báo giao thông", "No respetar semáforos o señales"),
    "Unknown": _T("不明", "不明", "Không rõ", "Desconocida"),
    "Unsafe lane change": _T("不安全變換車道", "不安全变道", "Chuyển làn không an toàn", "Cambio de carril peligroso"),
    "Unsafe speed": _T("車速不安全", "车速不安全", "Tốc độ không an toàn", "Velocidad peligrosa"),
    "Unsafe starting or backing": _T("不安全起步或倒車", "不安全起步或倒车", "Khởi hành hoặc lùi xe không an toàn", "Arrancar o dar reversa sin precaución"),
    "Wrong side of road": _T("逆向行駛", "逆向行驶", "Đi sai phần đường", "Circular en sentido contrario"),
}

COLLISION_TYPES = {
    "Broadside": _T("側面撞擊", "侧面撞击", "Đâm ngang hông", "Impacto lateral"),
    "Head-on": _T("正面相撞", "正面相撞", "Đâm trực diện", "Choque de frente"),
    "Hit object": _T("撞擊物體", "撞击物体", "Đâm vào vật cản", "Choque contra un objeto"),
    "Not stated": _T("未註明", "未注明", "Không ghi rõ", "No indicado"),
    "Other": _T("其他", "其他", "Khác", "Otro"),
    "Overturned": _T("翻車", "翻车", "Lật xe", "Volcadura"),
    "Rear end": _T("追撞", "追尾", "Đâm từ phía sau", "Choque por alcance"),
    "Sideswipe": _T("側面擦撞", "侧面刮擦", "Quẹt ngang", "Roce lateral"),
    "Vehicle/pedestrian": _T("車輛撞行人", "车辆撞行人", "Xe tông người đi bộ", "Vehículo contra peatón"),
}

SEVERITY = {
    "Fatal": _T("致命", "致命", "Tử vong", "Mortal"),
    "Severe injury": _T("重傷", "重伤", "Bị thương nặng", "Lesión grave"),
    "Visible injury": _T("明顯受傷", "明显受伤", "Bị thương thấy rõ", "Lesión visible"),
    "Complaint of pain": _T("自述疼痛", "自述疼痛", "Than đau", "Dolor reportado"),
}

SCHOOL_TYPES = {
    "Community Day": _T("社區日間學校", "社区日间学校", "Trường cộng đồng ban ngày", "Escuela comunitaria diurna"),
    "Elementary": _T("小學", "小学", "Tiểu học", "Primaria"),
    "Alternative Schools of Choice": _T("另類選擇學校", "另类选择学校", "Trường thay thế", "Escuela alternativa"),
    "Middle": _T("初中", "初中", "Trung học cơ sở", "Secundaria"),
    "High": _T("高中", "高中", "Trung học phổ thông", "Preparatoria"),
    "Continuation": _T("延續高中", "延续高中", "Trường trung học tiếp nối", "Escuela de continuación"),
    "Coeducational": _T("男女同校", "男女同校", "Trường nam nữ", "Escuela mixta"),
}

DIRECTIONS = {
    "N": _T("北", "北", "bắc", "norte"), "S": _T("南", "南", "nam", "sur"),
    "E": _T("東", "东", "đông", "este"), "W": _T("西", "西", "tây", "oeste"),
}


def num(n, lang: str) -> str:
    """1,057 (Vietnamese: 1.057, since a comma is its decimal mark)."""
    s = f"{int(n):,}"
    return s.replace(",", ".") if lang == "vi" else s


def pct(a, b, lang: str, d: int = 1) -> str:
    s = f"{100 * a / b:.{d}f}%" if b else "–"
    return s.replace(".", ",") if lang == "vi" else s


def tr(table: dict, key: str, lang: str) -> str:
    return key if lang == "en" else table[key][lang]


def grade(g) -> str:
    """'KG', '06', 'Kindergarten', 'Ninth Grade ' -> 'K', '6', 'K', '9'."""
    words = {"kindergarten": "K", "kg": "K", "pk": "PK", "fourth grade": "4", "fifth grade": "5", "sixth grade": "6",
             "seventh grade": "7", "eighth grade": "8", "ninth grade": "9", "tenth grade": "10",
             "eleventh grade": "11", "twelfth grade": "12"}
    s = str(g).strip()
    return words.get(s.lower(), s.lstrip("0") or "0")


def grades(lo, hi, lang: str) -> str:
    rng = grade(lo) if grade(lo) == grade(hi) else f"{grade(lo)}–{grade(hi)}"
    return {"en": f"Grades {rng}", "zh-hant": f"{rng} 年級", "zh-hans": f"{rng} 年级", "vi": f"Lớp {rng}",
            "es": f"Grados {rng}"}[lang]


def offset_location(road: str, dist: int, direction: str, cross: str, lang: str) -> str:
    """'Las Tunas Dr, 200 ft E of Oak Ave'."""
    d = direction if lang == "en" or not direction else DIRECTIONS[direction][lang]
    if lang == "en":
        return f"{road}, {dist:,} ft{' ' + d if d else ''} of {cross}"
    if lang.startswith("zh"):
        return f"{road}，{cross} 以{d} {dist:,} 英尺" if d else f"{road}，距 {cross} {dist:,} 英尺"
    if lang == "vi":
        return f"{road}, cách {cross} {dist:,} ft về phía {d}" if d else f"{road}, cách {cross} {dist:,} ft"
    return f"{road}, a {dist:,} ft al {d} de {cross}" if d else f"{road}, a {dist:,} ft de {cross}"


# ----------------------------------------------------------------------------------------------
# map strings built in code (Python side)
# ----------------------------------------------------------------------------------------------
MAP = {
    "en": dict(
        title="Safer Temple City · Crash Map",
        desc="{n} injury crashes in Temple City, CA ({period}): {killed} people killed, {serious} seriously injured. {lt_pct} were on Las Tunas Dr. Map by Dante Fernandez.",
        attribution="Data: UC Berkeley SafeTREC (TIMS) · Map by Dante Fernandez",
        basemap="Basemap &copy; Esri, HERE, Garmin, &copy; {osm} contributors",
        lg_severity="Crash severity", lg_ped="Pedestrian involved", lg_bike="Bicyclist involved", lg_inters="Intersections",
        lg_after="Circle size = after-school crashes (weekdays, 3⁠–⁠6 PM)", lg_size="Circle size = crashes",
        lg_color="Color = crashes where someone was killed or seriously injured", lg_lt="Las Tunas Dr",
        lg_school="School (After school view)",
        hours_aria="Weekday crashes by hour of day, peak {n} at {h}", hours_title="{h} · {n} weekday crashes",
        hours_ticks=["12a", "6a", "12p", "3p", "6p", "11p"],
        school_unnamed="School (name not in source)", agency_unknown="operator not listed",
    ),
    "zh-hant": dict(
        title="Safer Temple City · 天普市車禍地圖",
        desc="天普市 {period} 共有 {n} 宗造成傷亡的車禍：{killed} 人死亡，{serious} 人重傷，其中 {lt_pct} 發生在 Las Tunas Dr。地圖製作：Dante Fernandez。",
        attribution="資料：加州大學柏克萊分校 SafeTREC（TIMS）· 地圖製作：Dante Fernandez",
        basemap="底圖 &copy; Esri、HERE、Garmin，&copy; {osm} 貢獻者",
        lg_severity="車禍嚴重程度", lg_ped="涉及行人", lg_bike="涉及騎單車者", lg_inters="路口",
        lg_after="圓圈大小 = 放學後車禍數（平日下午3點至6點）", lg_size="圓圈大小 = 車禍數",
        lg_color="顏色 = 造成死亡或重傷的車禍數", lg_lt="Las Tunas Dr",
        lg_school="學校（「放學後」檢視）",
        hours_aria="平日每小時車禍數，最高為 {h} 的 {n} 宗", hours_title="{h} · 平日 {n} 宗車禍",
        hours_ticks=["0時", "6時", "12時", "15時", "18時", "23時"],
        school_unnamed="學校（資料未列名稱）", agency_unknown="營運機構未列明",
    ),
    "zh-hans": dict(
        title="Safer Temple City · 天普市车祸地图",
        desc="天普市 {period} 共有 {n} 起造成伤亡的车祸：{killed} 人死亡，{serious} 人重伤，其中 {lt_pct} 发生在 Las Tunas Dr。地图制作：Dante Fernandez。",
        attribution="数据：加州大学伯克利分校 SafeTREC（TIMS）· 地图制作：Dante Fernandez",
        basemap="底图 &copy; Esri、HERE、Garmin，&copy; {osm} 贡献者",
        lg_severity="车祸严重程度", lg_ped="涉及行人", lg_bike="涉及骑自行车者", lg_inters="路口",
        lg_after="圆圈大小 = 放学后车祸数（工作日下午3点至6点）", lg_size="圆圈大小 = 车祸数",
        lg_color="颜色 = 造成死亡或重伤的车祸数", lg_lt="Las Tunas Dr",
        lg_school="学校（“放学后”视图）",
        hours_aria="工作日每小时车祸数，最高为 {h} 的 {n} 起", hours_title="{h} · 工作日 {n} 起车祸",
        hours_ticks=["0时", "6时", "12时", "15时", "18时", "23时"],
        school_unnamed="学校（数据未列名称）", agency_unknown="运营机构未列明",
    ),
    "vi": dict(
        title="Safer Temple City · Bản đồ tai nạn giao thông",
        desc="{n} vụ tai nạn có người bị thương ở Temple City, CA ({period}): {killed} người tử vong, {serious} người bị thương nặng. {lt_pct} xảy ra trên Las Tunas Dr. Bản đồ của Dante Fernandez.",
        attribution="Dữ liệu: UC Berkeley SafeTREC (TIMS) · Bản đồ của Dante Fernandez",
        basemap="Bản đồ nền &copy; Esri, HERE, Garmin, &copy; những người đóng góp {osm}",
        lg_severity="Mức độ tai nạn", lg_ped="Có người đi bộ", lg_bike="Có người đi xe đạp", lg_inters="Giao lộ",
        lg_after="Kích thước vòng tròn = số vụ sau giờ tan học (ngày thường, 3⁠–⁠6 giờ chiều)", lg_size="Kích thước vòng tròn = số vụ tai nạn",
        lg_color="Màu = số vụ có người tử vong hoặc bị thương nặng", lg_lt="Las Tunas Dr",
        lg_school="Trường học (chế độ Sau giờ học)",
        hours_aria="Số vụ tai nạn ngày thường theo giờ, cao nhất {n} vụ lúc {h}", hours_title="{h} · {n} vụ ngày thường",
        hours_ticks=["0h", "6h", "12h", "15h", "18h", "23h"],
        school_unnamed="Trường học (nguồn không ghi tên)", agency_unknown="không rõ đơn vị vận hành",
    ),
    "es": dict(
        title="Safer Temple City · Mapa de choques",
        desc="{n} choques con heridos en Temple City, CA ({period}): {killed} personas murieron y {serious} resultaron gravemente heridas. El {lt_pct} ocurrió en Las Tunas Dr. Mapa de Dante Fernandez.",
        attribution="Datos: UC Berkeley SafeTREC (TIMS) · Mapa de Dante Fernandez",
        basemap="Mapa base &copy; Esri, HERE, Garmin, &copy; colaboradores de {osm}",
        lg_severity="Gravedad del choque", lg_ped="Con peatón", lg_bike="Con ciclista", lg_inters="Intersecciones",
        lg_after="Tamaño del círculo = choques a la salida escolar (entre semana, 3⁠–⁠6 p. m.)", lg_size="Tamaño del círculo = choques",
        lg_color="Color = choques en que alguien murió o resultó gravemente herido", lg_lt="Las Tunas Dr",
        lg_school="Escuela (vista Salida escolar)",
        hours_aria="Choques entre semana por hora del día, máximo {n} a las {h}", hours_title="{h} · {n} choques entre semana",
        hours_ticks=["0 h", "6 h", "12 h", "15 h", "18 h", "23 h"],
        school_unnamed="Escuela (sin nombre en la fuente)", agency_unknown="operador no indicado",
    ),
}

# ----------------------------------------------------------------------------------------------
# map strings used by the page's JavaScript ({x} placeholders are filled in the browser)
# ----------------------------------------------------------------------------------------------
JS = {
    "en": dict(
        crash="Crash", cause="Cause", ctype="Collision type", killed="Killed", injured="Injured",
        inv=["Pedestrian", "Bicyclist", "Motorcyclist"],
        signal="Traffic signal", noSignal="No signal", intersection="Intersection",
        kAfter="After school", kCrashes="Crashes", kPed="Pedestrian", kBike="Bicycle", allHours=", all hours",
        ksi="Crashes that killed or seriously injured someone", ksiAll=" (all hours)",
        pKilled="People killed", pInjured="People injured", wk36="Weekday crashes, 3⁠–⁠6 PM",
        byYear="Crashes by year", yearAria="Crashes per year", partial="*{y} is partial ({r})",
        tipAfter1="{n} after-school crash ({t} at all hours)", tipAfterN="{n} after-school crashes ({t} at all hours)",
        tipAll="{n} crashes · {k} killed or seriously injured someone",
        lCrashes="Crashes", lInters="Intersections", lHeat="Heat map", lLt="Las Tunas Dr", lSchools="Schools", lBus="Bus stops",
        school="School", enrollment="Enrollment: {n}", busStop="Bus stop", routes=" · routes {r}",
        zoomLt="Zoom to Las Tunas", city="Whole city",
        vAll="Showing all {n} mapped crashes.",
        vAfter="Showing {n} crashes on weekdays, 3⁠–⁠6 PM. Circle size = after-school crashes at each intersection.",
        vKids="Showing {n} crashes that hurt a kid 17 or under.", vSeniors="Showing {n} crashes that hurt someone 65 or older.",
        expand="Expand panel", collapse="Collapse panel", zoomIn="Zoom in", zoomOut="Zoom out", layers="Map layers", locale="en-US",
    ),
    "zh-hant": dict(
        crash="車禍", cause="原因", ctype="碰撞類型", killed="死亡", injured="受傷",
        inv=["行人", "騎單車者", "電單車騎士"],
        signal="有交通燈", noSignal="沒有交通燈", intersection="路口",
        kAfter="放學後", kCrashes="車禍", kPed="涉及行人", kBike="涉及單車", allHours="（全日）",
        ksi="造成死亡或重傷的車禍", ksiAll="（全日）",
        pKilled="死亡人數", pInjured="受傷人數", wk36="平日下午3點至6點的車禍",
        byYear="每年車禍數", yearAria="每年車禍數", partial="*{y} 年只有部分資料（{r}）",
        tipAfter1="放學後 {n} 宗車禍（全日共 {t} 宗）", tipAfterN="放學後 {n} 宗車禍（全日共 {t} 宗）",
        tipAll="{n} 宗車禍 · {k} 宗造成死亡或重傷",
        lCrashes="車禍", lInters="路口", lHeat="熱度圖", lLt="Las Tunas Dr", lSchools="學校", lBus="巴士站",
        school="學校", enrollment="學生人數：{n}", busStop="巴士站", routes=" · 路線 {r}",
        zoomLt="放大至 Las Tunas", city="全市",
        vAll="顯示全部 {n} 宗已標示的車禍。",
        vAfter="顯示平日下午3點至6點的 {n} 宗車禍。圓圈大小 = 各路口的放學後車禍數。",
        vKids="顯示 {n} 宗有17歲或以下兒童受傷的車禍。", vSeniors="顯示 {n} 宗有65歲或以上長者受傷的車禍。",
        expand="展開面板", collapse="收起面板", zoomIn="放大", zoomOut="縮小", layers="地圖圖層", locale="en-US",
    ),
    "zh-hans": dict(
        crash="车祸", cause="原因", ctype="碰撞类型", killed="死亡", injured="受伤",
        inv=["行人", "骑自行车者", "摩托车骑手"],
        signal="有红绿灯", noSignal="没有红绿灯", intersection="路口",
        kAfter="放学后", kCrashes="车祸", kPed="涉及行人", kBike="涉及自行车", allHours="（全天）",
        ksi="造成死亡或重伤的车祸", ksiAll="（全天）",
        pKilled="死亡人数", pInjured="受伤人数", wk36="工作日下午3点至6点的车祸",
        byYear="每年车祸数", yearAria="每年车祸数", partial="*{y} 年只有部分数据（{r}）",
        tipAfter1="放学后 {n} 起车祸（全天共 {t} 起）", tipAfterN="放学后 {n} 起车祸（全天共 {t} 起）",
        tipAll="{n} 起车祸 · {k} 起造成死亡或重伤",
        lCrashes="车祸", lInters="路口", lHeat="热力图", lLt="Las Tunas Dr", lSchools="学校", lBus="公交车站",
        school="学校", enrollment="学生人数：{n}", busStop="公交车站", routes=" · 线路 {r}",
        zoomLt="放大到 Las Tunas", city="全市",
        vAll="显示全部 {n} 起已标出的车祸。",
        vAfter="显示工作日下午3点至6点的 {n} 起车祸。圆圈大小 = 各路口的放学后车祸数。",
        vKids="显示 {n} 起有17岁及以下儿童受伤的车祸。", vSeniors="显示 {n} 起有65岁及以上老人受伤的车祸。",
        expand="展开面板", collapse="收起面板", zoomIn="放大", zoomOut="缩小", layers="地图图层", locale="en-US",
    ),
    "vi": dict(
        crash="Tai nạn", cause="Nguyên nhân", ctype="Loại va chạm", killed="Tử vong", injured="Bị thương",
        inv=["Người đi bộ", "Người đi xe đạp", "Người đi xe máy"],
        signal="Có đèn giao thông", noSignal="Không có đèn", intersection="Giao lộ",
        kAfter="Sau giờ học", kCrashes="Tai nạn", kPed="Người đi bộ", kBike="Xe đạp", allHours=", mọi giờ",
        ksi="Số vụ có người tử vong hoặc bị thương nặng", ksiAll=" (mọi giờ)",
        pKilled="Số người tử vong", pInjured="Số người bị thương", wk36="Tai nạn ngày thường, 3⁠–⁠6 giờ chiều",
        byYear="Tai nạn theo năm", yearAria="Số vụ tai nạn mỗi năm", partial="*Năm {y} chưa đủ ({r})",
        tipAfter1="{n} vụ sau giờ tan học ({t} vụ ở mọi giờ)", tipAfterN="{n} vụ sau giờ tan học ({t} vụ ở mọi giờ)",
        tipAll="{n} vụ tai nạn · {k} vụ có người tử vong hoặc bị thương nặng",
        lCrashes="Tai nạn", lInters="Giao lộ", lHeat="Bản đồ nhiệt", lLt="Las Tunas Dr", lSchools="Trường học", lBus="Trạm xe buýt",
        school="Trường học", enrollment="Số học sinh: {n}", busStop="Trạm xe buýt", routes=" · tuyến {r}",
        zoomLt="Xem Las Tunas", city="Toàn thành phố",
        vAll="Đang hiện tất cả {n} vụ trên bản đồ.",
        vAfter="Đang hiện {n} vụ vào ngày thường, 3⁠–⁠6 giờ chiều. Kích thước vòng tròn = số vụ sau giờ tan học ở mỗi giao lộ.",
        vKids="Đang hiện {n} vụ có trẻ em từ 17 tuổi trở xuống bị thương.", vSeniors="Đang hiện {n} vụ có người từ 65 tuổi trở lên bị thương.",
        expand="Mở rộng bảng", collapse="Thu gọn bảng", zoomIn="Phóng to", zoomOut="Thu nhỏ", layers="Lớp bản đồ", locale="vi-VN",
    ),
    "es": dict(
        crash="Choque", cause="Causa", ctype="Tipo de choque", killed="Muertos", injured="Heridos",
        inv=["Peatón", "Ciclista", "Motociclista"],
        signal="Con semáforo", noSignal="Sin semáforo", intersection="Intersección",
        kAfter="Salida escolar", kCrashes="Choques", kPed="Peatones", kBike="Bicicletas", allHours=", todo el día",
        ksi="Choques en que alguien murió o resultó gravemente herido", ksiAll=" (todas las horas)",
        pKilled="Personas muertas", pInjured="Personas heridas", wk36="Choques entre semana, 3⁠–⁠6 p. m.",
        byYear="Choques por año", yearAria="Choques por año", partial="*{y} está incompleto ({r})",
        tipAfter1="{n} choque a la salida escolar ({t} en todas las horas)", tipAfterN="{n} choques a la salida escolar ({t} en todas las horas)",
        tipAll="{n} choques · en {k} alguien murió o resultó gravemente herido",
        lCrashes="Choques", lInters="Intersecciones", lHeat="Mapa de calor", lLt="Las Tunas Dr", lSchools="Escuelas", lBus="Paradas de autobús",
        school="Escuela", enrollment="Alumnos: {n}", busStop="Parada de autobús", routes=" · rutas {r}",
        zoomLt="Ver Las Tunas", city="Toda la ciudad",
        vAll="Se muestran los {n} choques del mapa.",
        vAfter="Se muestran {n} choques entre semana, de 3 a 6 p. m. Tamaño del círculo = choques a la salida escolar en cada intersección.",
        vKids="Se muestran {n} choques en que resultó herido un niño o joven de 17 años o menos.", vSeniors="Se muestran {n} choques en que resultó herida una persona de 65 años o más.",
        expand="Abrir panel", collapse="Cerrar panel", zoomIn="Acercar", zoomOut="Alejar", layers="Capas del mapa", locale="en-US",
    ),
}

# Every language must define the same keys as English.
for _lang in LANGS:
    assert set(MAP[_lang]) == set(MAP["en"]), (_lang, set(MAP["en"]) ^ set(MAP[_lang]))
    assert set(JS[_lang]) == set(JS["en"]), (_lang, set(JS["en"]) ^ set(JS[_lang]))
for _table in (CAUSES, COLLISION_TYPES, SEVERITY, SCHOOL_TYPES, DIRECTIONS):
    assert all(set(v) == set(LANGS) - {"en"} for v in _table.values())


def js_strings(lang: str) -> str:
    return json.dumps(dict(JS[lang], **NUDGE[lang]), ensure_ascii=False)


def switcher(current: str, page: str = "") -> list[dict]:
    """Links to the same page in every language. page: '' (landing) or 'map/'."""
    return [dict(href=f"/{v['prefix']}{page}", code=v["code"], name=v["name"], current=k == current)
            for k, v in LANGS.items()]


# ----------------------------------------------------------------------------------------------
# landing page bits built in code (head tags and the hour chart)
# ----------------------------------------------------------------------------------------------
LANDING = {
    "en": dict(
        title="Safer Temple City",
        desc="{n} injury crashes in Temple City, CA happened on weekdays from 3 to 6 PM ({period}), more than any other three hours of the week. A crash map for families and older adults, by Dante Fernandez.",
        ticks=["12 AM", "6 AM", "Noon", "3 PM", "6 PM", "9 PM"],
        chart_aria="Weekday injury crashes by hour of day. From 3 to 6 PM there were {a}, {b} and {c} crashes in each hour, {t} in all, the most of any three hours.",
        bar="{h}: {n} crashes",
    ),
    "zh-hant": dict(
        title="Safer Temple City · 天普市道路安全",
        desc="天普市（{period}）平日下午3點至6點共發生 {n} 宗有人受傷的車禍，比一週內任何其他三個小時都多。Dante Fernandez 為家庭和長者製作的車禍地圖。",
        ticks=["午夜", "上午6點", "中午", "下午3點", "下午6點", "晚上9點"],
        chart_aria="平日每小時有人受傷的車禍數。下午3點至6點每小時分別有 {a}、{b}、{c} 宗，共 {t} 宗，是一週中車禍最多的三個小時。",
        bar="{h}：{n} 宗車禍",
    ),
    "zh-hans": dict(
        title="Safer Temple City · 天普市道路安全",
        desc="天普市（{period}）工作日下午3点至6点共发生 {n} 起有人受伤的车祸，比一周内任何其他三个小时都多。Dante Fernandez 为家庭和老人制作的车祸地图。",
        ticks=["午夜", "上午6点", "中午", "下午3点", "下午6点", "晚上9点"],
        chart_aria="工作日每小时有人受伤的车祸数。下午3点至6点每小时分别有 {a}、{b}、{c} 起，共 {t} 起，是一周中车祸最多的三个小时。",
        bar="{h}：{n} 起车祸",
    ),
    "vi": dict(
        title="Safer Temple City · An toàn giao thông Temple City",
        desc="{n} vụ tai nạn có người bị thương ở Temple City, CA xảy ra vào ngày thường từ 3 đến 6 giờ chiều ({period}), nhiều hơn mọi khung ba giờ khác trong tuần. Bản đồ tai nạn cho các gia đình và người cao tuổi, của Dante Fernandez.",
        ticks=["0 giờ", "6 giờ", "12 giờ", "15 giờ", "18 giờ", "21 giờ"],
        chart_aria="Số vụ tai nạn có người bị thương vào ngày thường theo giờ. Từ 3 đến 6 giờ chiều, mỗi giờ lần lượt có {a}, {b} và {c} vụ, tổng cộng {t} vụ, nhiều nhất trong mọi khung ba giờ.",
        bar="{h}: {n} vụ",
    ),
    "es": dict(
        title="Safer Temple City · Seguridad vial en Temple City",
        desc="{n} choques con heridos en Temple City, CA ocurrieron entre semana de 3 a 6 p. m. ({period}), más que en cualquier otro bloque de tres horas. Un mapa de choques para familias y adultos mayores, de Dante Fernandez.",
        ticks=["12 a. m.", "6 a. m.", "Mediodía", "3 p. m.", "6 p. m.", "9 p. m."],
        chart_aria="Choques con heridos entre semana por hora del día. De 3 a 6 p. m. hubo {a}, {b} y {c} choques en cada hora, {t} en total, más que en cualquier otro bloque de tres horas.",
        bar="{h}: {n} choques",
    ),
}
for _lang in LANGS:
    assert set(LANDING[_lang]) == set(LANDING["en"]), _lang


# "Pass it on" strip under every landing page: share link + printable flyer.
SHARE = {
    "en": dict(h="Know a family who walks home from school?", p="Send them the map, or print a flyer for a school, library or bulletin board.",
               share="Share the map", copylink="Copy link", copied="Link copied", flyer="Print a flyer (PDF, 5 languages)"),
    "zh-hant": dict(h="認識走路放學回家的家庭嗎？", p="把地圖傳給他們，或印一張傳單貼在學校、圖書館或公告欄。",
                    share="分享地圖", copylink="複製連結", copied="已複製連結", flyer="列印傳單（PDF，五種語言）"),
    "zh-hans": dict(h="认识走路放学回家的家庭吗？", p="把地图发给他们，或打印一张传单贴在学校、图书馆或公告栏。",
                    share="分享地图", copylink="复制链接", copied="已复制链接", flyer="打印传单（PDF，五种语言）"),
    "vi": dict(h="Bạn biết gia đình nào đi bộ từ trường về nhà?", p="Gửi bản đồ cho họ, hoặc in tờ rơi dán ở trường, thư viện hay bảng thông báo.",
               share="Chia sẻ bản đồ", copylink="Sao chép liên kết", copied="Đã sao chép", flyer="In tờ rơi (PDF, 5 ngôn ngữ)"),
    "es": dict(h="¿Conoce a una familia que camina de la escuela a casa?", p="Envíeles el mapa, o imprima un volante para una escuela, biblioteca o tablero de anuncios.",
               share="Compartir el mapa", copylink="Copiar enlace", copied="Enlace copiado", flyer="Imprimir un volante (PDF, 5 idiomas)"),
}


# Map: ask for a note (panel card text lives in site_src/map_panel; these are for the one-time nudge).
NUDGE = {
    'en': dict(nudgeQ='Did the map help? A short note helps me improve it.', nudgeGo='Leave a short note', nudgeClose='Close'),
    'zh-hant': dict(nudgeQ='這個地圖有幫助嗎？留下簡短留言，幫我把它做得更好。', nudgeGo='留下簡短留言', nudgeClose='關閉'),
    'zh-hans': dict(nudgeQ='这个地图有帮助吗？留下简短留言，帮我把它做得更好。', nudgeGo='留下简短留言', nudgeClose='关闭'),
    'vi': dict(nudgeQ='Bản đồ có giúp ích không? Vài dòng nhận xét giúp tôi làm nó tốt hơn.', nudgeGo='Để lại vài dòng', nudgeClose='Đóng'),
    'es': dict(nudgeQ='¿Le sirvió el mapa? Una nota breve me ayuda a mejorarlo.', nudgeGo='Dejar una nota breve', nudgeClose='Cerrar'),
}
