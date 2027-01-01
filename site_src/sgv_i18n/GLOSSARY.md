# Translating Safer SGV

You edit **one file**: `site_src/sgv_i18n/<lang>.json` (`es`, `vi`, `zh-hant` or `zh-hans`). Never `en.json`, a template or a script.

1. Open `en.json` next to your file. Each key has the English and often a `note` that says where the sentence shows up.
2. Fill in every `""`. Keep the keys and their order.
3. Check it: `python scripts/sgv_i18n_check.py <lang>` (a second, builds nothing). Exit code 0 = done, 2 = strings still empty, 1 = something is wrong.

The language stays off the site until the check says `complete, 0 problem(s)`.

## Rules the checker enforces
- **Placeholders** like `{n}` or `{city}`: keep every one, spelled the same. Move them wherever your grammar needs them.
- **Tags** like `<b>` and `<a>`: the same ones, closed. Put `<a>` around the words that should be the link.
- **Numbers**: the same digits as the English, in digits. `3 to 6 PM` -> `下午3點至6點`. If the English spells it out ("Three corners"), so do you.
- **Plurals**: Spanish fills in `one` and `other`. Chinese and Vietnamese have no `one`, so your file asks only for `other` (and `zero`, for "no one").
- No English left over. Street, school and city names arrive through placeholders and stay in English. The only translated city name is
  Temple City -> 天普市 (both Chinese versions); the page does that for `{city}` by itself, but write 天普市 where the sentence names it.
  Names that may stay in Latin letters: Safer SGV, Dante Fernandez, UC Berkeley, TIMS, CCRS, SWITRS, CHP, OpenStreetMap, data.ca.gov, PTA, K-12.
- A sentence that's right in spite of the "English left over" or "safe" rule: add `"_exceptions": {"the.key": "why"}` in your file.

## Rules about meaning (a person has to check these)
- **Never promise safety.** No "safe", "safest" or "safe route" for a street, corner, school or city. The checker stops that word where the English has none.
  Fewer crashes doesn't mean a street is safe. "Most dangerous" is out too: we say "highest risk score" or "most crashes".
- **Past crashes that police reported, not predictions.** Never "will happen" or "is likely to happen here".
- **Crashes or people?** A crash can hurt several people. If the English counts crashes, count crashes (宗 / 起 / vụ / choques); if people, people (人 or 名 / người / personas).
- "Crash", not "accident" (Spanish: choque, not accidente). 車禍, 车祸 and tai nạn are the everyday words and the sister site's.
- Plain, warm words for families and older adults. Short sentences. Formal "you": usted, 您, bạn (as on the sister site). No slogans.
- Don't blame drivers, people walking, or schools.

## Words (same as safer-temple-city.com unless marked *)

| English | es | vi | zh-hant | zh-hans |
|---|---|---|---|---|
| crash | choque | vụ tai nạn | 車禍 (counted in 宗) | 车祸 (counted in 起) |
| crash that hurt someone | choque con heridos | tai nạn có người bị thương | 有人受傷的車禍 | 有人受伤的车祸 |
| killed or seriously injured someone (crash) | alguien murió o resultó gravemente herido | có người tử vong hoặc bị thương nặng | 造成死亡或重傷 | 造成死亡或重伤 |
| corner, intersection | intersección (corner: esquina *) | giao lộ | 路口 | 路口 |
| walking or biking | al caminar o andar en bicicleta | đi bộ hoặc đạp xe | 步行或騎單車 | 步行或骑自行车 |
| kid, 17 or younger | niños y jóvenes de 17 años o menos | trẻ em từ 17 tuổi trở xuống | 17歲或以下兒童 | 17岁及以下儿童 |
| older adults, 65 or older | adultos mayores, de 65 años o más | người cao tuổi, từ 65 tuổi trở lên | 65歲或以上長者 | 65岁及以上老人 |
| weekdays | entre semana | ngày thường | 平日 | 工作日 |
| after school (time) | a la salida escolar | sau giờ học, sau giờ tan học | 放學後 | 放学后 |
| after dark | cuando ya estaba oscuro | sau khi trời tối | 天黑後 | 天黑后 |
| 3 to 6 PM | de 3 a 6 p. m. | từ 3 đến 6 giờ chiều | 下午3點至6點 | 下午3点至6点 |
| police report | informe policial | biên bản của cảnh sát | 警方報告 | 警方报告 |
| source (of data) | fuente | nguồn | 資料來源 | 数据来源 |
| map | mapa | bản đồ | 地圖 | 地图 |
| the city (government) | la ciudad | thành phố | 市政府 | 市政府 |
| risk score * | puntaje de riesgo | điểm rủi ro | 風險分數 | 风险分数 |
| not a prediction * | no son predicciones | không phải là dự đoán | 不是預測 | 不是预测 |
| commute * | trayecto diario | đường đi làm | 通勤 | 通勤 |
| half a mile * | media milla | nửa dặm | 半英里 | 半英里 |
| ft | ft | ft | 英尺 | 英尺 |

**Names of places and agencies**

| English | es | vi | zh-hant | zh-hans |
|---|---|---|---|---|
| San Gabriel Valley * | Valle de San Gabriel | Thung lũng San Gabriel | 聖蓋博谷 | 圣盖博谷 |
| California Department of Education (names from its own translated documents; es and zh-hant follow) | Departamento de Educación de California | Sở Giáo dục California | 加州教育部 | 加州教育部 |
| California Highway Patrol (no official translation found) * | Patrulla de Caminos de California | Sở Tuần tra Xa lộ California | 加州公路巡警 | 加州公路巡警 |
| hurt or killed (people) | resultaron heridas o murieron | bị thương hoặc tử vong | 受傷或死亡 | 受伤或死亡 |

**How bad the injury was**

| English | es | vi | zh-hant | zh-hans |
|---|---|---|---|---|
| Serious injury | Lesión grave | Bị thương nặng | 重傷 | 重伤 |
| Visible injury | Lesión visible | Bị thương thấy rõ | 明顯受傷 | 明显受伤 |
| Complaint of pain | Dolor reportado | Than đau | 自述疼痛 | 自述疼痛 |

**Kinds of collision**

| English | es | vi | zh-hant | zh-hans |
|---|---|---|---|---|
| Broadside | Impacto lateral | Đâm ngang hông | 側面撞擊 | 侧面撞击 |
| Head-on | Choque de frente | Đâm trực diện | 正面相撞 | 正面相撞 |
| Hit object | Choque contra un objeto | Đâm vào vật cản | 撞擊物體 | 撞击物体 |
| Not stated | No indicado | Không ghi rõ | 未註明 | 未注明 |
| Other | Otro | Khác | 其他 | 其他 |
| Overturned | Volcadura | Lật xe | 翻車 | 翻车 |
| Rear end | Choque por alcance | Đâm từ phía sau | 追撞 | 追尾 |
| Sideswipe | Roce lateral | Quẹt ngang | 側面擦撞 | 侧面刮擦 |
| Vehicle/pedestrian | Vehículo contra peatón | Xe tông người đi bộ | 車輛撞行人 | 车辆撞行人 |

**Kinds of school**

| English | es | vi | zh-hant | zh-hans |
|---|---|---|---|---|
| Elementary | Primaria | Tiểu học | 小學 | 小学 |
| Middle | Secundaria | Trung học cơ sở | 初中 | 初中 |
| High | Preparatoria | Trung học phổ thông | 高中 | 高中 |
| Continuation | Escuela de continuación | Trường trung học tiếp nối | 延續高中 | 延续高中 |
| Alternative Schools of Choice | Escuela alternativa | Trường thay thế | 另類選擇學校 | 另类选择学校 |
| Community Day | Escuela comunitaria diurna | Trường cộng đồng ban ngày | 社區日間學校 | 社区日间学校 |

**Where a crash happened** (`js.place.offset`)

| | |
|---|---|
| en | {road}, {feet} ft {direction} of {cross} |
| es | {road}, a {feet} ft al {direction} de {cross} (norte, sur, este, oeste) |
| vi | {road}, cách {cross} {feet} ft về phía {direction} (bắc, nam, đông, tây) |
| zh-hant | {road}，{cross} 以{direction} {feet} 英尺 (北, 南, 東, 西) |
| zh-hans | {road}，{cross} 以{direction} {feet} 英尺 (北, 南, 东, 西) |

**The AI note in the footer** (`foot.ai`)

- es: Esta página se tradujo del inglés con ayuda de IA. Si algo no queda claro, consulte la `<a>`versión en inglés`</a>`.
- vi: Trang này được dịch từ bản tiếng Anh với sự hỗ trợ của AI. Nếu có chỗ chưa rõ, vui lòng xem `<a>`bản tiếng Anh`</a>`.
- zh-hant and zh-hans: copy the sentence from the footer of `site_src/landing/<lang>.html.j2`.

Dates, hours like "4 PM", and thousands (1,057, or 1.057 in Vietnamese) are written by the page itself.
