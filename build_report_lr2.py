#!/usr/bin/env python3
"""
Генератор отчёта по Лабораторной работе №2 (Распределённый поиск, DHT: CAN vs Ping-Pong).
Вариант 62: Плужников Артем Александрович, БПМ-23-ПО-1.
"""

import json
import math
from pathlib import Path
from docx import Document
from docx.shared import Inches, Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

BASE_DIR = Path(__file__).resolve().parent
CFG = json.loads((BASE_DIR / "config.json").read_text(encoding="utf-8"))
RES = json.loads((BASE_DIR / "results" / "simulation_results.json").read_text(encoding="utf-8"))
CHARTS = BASE_DIR / "charts"

doc = Document()

for section in doc.sections:
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.0)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(1.5)

style_normal = doc.styles["Normal"]
style_normal.font.name = "Times New Roman"
style_normal.font.size = Pt(12)
style_normal.font.color.rgb = RGBColor(0x1A, 0x1A, 0x1A)
style_normal.paragraph_format.line_spacing = 1.2
style_normal.paragraph_format.space_after = Pt(5)


def set_cell_shading(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))


def set_table_borders(table, color="B8C4D4"):
    tblPr = table._tbl.tblPr
    tblPr.append(parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:left w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:right w:val="single" w:sz="6" w:space="0" w:color="{color}"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{color}"/>'
        f'</w:tblBorders>'
    ))


def add_h(text, level=1):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(12 if level == 1 else 8)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.bold = True
    if level == 1:
        r.font.size = Pt(14)
        r.font.color.rgb = RGBColor(0x16, 0x3A, 0x63)
    else:
        r.font.size = Pt(12)
        r.font.color.rgb = RGBColor(0x1F, 0x4E, 0x79)
    return p


def add_p(text, bold_prefix=None, indent=True, space_after=5):
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(space_after)
    if indent:
        p.paragraph_format.first_line_indent = Cm(1.0)
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.font.name = "Times New Roman"
        rb.font.size = Pt(12)
        rb.bold = True
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(12)
    return p


def add_bullet(text, bold_prefix=None):
    p = doc.add_paragraph(style="List Bullet")
    p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.15
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        rb.font.name = "Times New Roman"
        rb.font.size = Pt(11.5)
        rb.bold = True
    r = p.add_run(text)
    r.font.name = "Times New Roman"
    r.font.size = Pt(11.5)
    return p


def add_code(code_text):
    tbl = doc.add_table(rows=1, cols=1)
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl, color="CBD5E1")
    tbl.rows[0]._tr.get_or_add_trPr().append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
    cell = tbl.cell(0, 0)
    set_cell_shading(cell, "F4F6F9")
    p = cell.paragraphs[0]
    p.paragraph_format.space_before = Pt(3)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.05
    r = p.add_run(code_text)
    r.font.name = "Courier New"
    r.font.size = Pt(9.0)
    r.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)
    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(3)


def add_fig(img_path: Path, caption: str, width_in=6.2):
    p_img = doc.add_paragraph()
    p_img.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_img.paragraph_format.space_before = Pt(5)
    p_img.paragraph_format.space_after = Pt(2)
    p_img.paragraph_format.keep_with_next = True
    p_img.add_run().add_picture(str(img_path), width=Inches(width_in))

    p_cap = doc.add_paragraph()
    p_cap.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p_cap.paragraph_format.space_after = Pt(8)
    rc = p_cap.add_run(caption)
    rc.font.name = "Times New Roman"
    rc.font.size = Pt(10.5)
    rc.italic = True
    rc.font.color.rgb = RGBColor(0x47, 0x55, 0x69)


def add_table(headers, rows, col_widths_cm=None, font_pt=9.8):
    tbl = doc.add_table(rows=1 + len(rows), cols=len(headers))
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_borders(tbl)
    tbl.rows[0]._tr.get_or_add_trPr().append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
    tbl.rows[0]._tr.get_or_add_trPr().append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
    for i, h in enumerate(headers):
        c = tbl.rows[0].cells[i]
        set_cell_shading(c, "1F4E79")
        c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        p = c.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        p.paragraph_format.space_before = Pt(3)
        p.paragraph_format.space_after = Pt(3)
        r = p.add_run(h)
        r.font.name = "Times New Roman"
        r.font.size = Pt(font_pt)
        r.bold = True
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        if col_widths_cm:
            c.width = Cm(col_widths_cm[i])

    for ridx, rdata in enumerate(rows):
        tbl.rows[ridx + 1]._tr.get_or_add_trPr().append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
        bg = "F8FAFC" if ridx % 2 == 1 else "FFFFFF"
        for i, val in enumerate(rdata):
            c = tbl.rows[ridx + 1].cells[i]
            set_cell_shading(c, bg)
            c.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
            p = c.paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.LEFT
            p.paragraph_format.space_before = Pt(2.5)
            p.paragraph_format.space_after = Pt(2.5)
            p.paragraph_format.line_spacing = 1.08
            r = p.add_run(str(val))
            r.font.name = "Times New Roman"
            r.font.size = Pt(font_pt)
            if i == 0:
                r.bold = True
            if col_widths_cm:
                c.width = Cm(col_widths_cm[i])

    sp = doc.add_paragraph()
    sp.paragraph_format.space_after = Pt(4)


# =============================================================================
# КОМПАКТНАЯ ТИТУЛЬНАЯ ШАПКА (с обязательными реквизитами по варианту 62)
# =============================================================================
p_t = doc.add_paragraph()
p_t.paragraph_format.space_before = Pt(0)
p_t.paragraph_format.space_after = Pt(4)
rt = p_t.add_run("Лабораторная работа №2. Распределённый поиск, DHT (CAN vs Ping-Pong)")
rt.font.name = "Times New Roman"
rt.font.size = Pt(15.5)
rt.bold = True
rt.font.color.rgb = RGBColor(0x16, 0x3A, 0x63)

p_m = doc.add_paragraph()
p_m.paragraph_format.space_after = Pt(8)
p_m.paragraph_format.line_spacing = 1.25
for k, v in [
    ("Студент: ", "Плужников Артем Александрович, группа БПМ-23-ПО-1\n"),
    ("Вариант №62: ", "алгоритм DHT — CAN (Content Addressable Network); узлов N = 1200; отказы = 7%; запросов = 15 400\n"),
    ("Репозиторий с кодом и конфигами: ", "https://github.com/TheTom205/lab2-dht-can"),
]:
    rk = p_m.add_run(k); rk.font.name = "Times New Roman"; rk.font.size = Pt(11.5); rk.bold = True
    rv = p_m.add_run(v); rv.font.name = "Times New Roman"; rv.font.size = Pt(11.5)

p_m._p.get_or_add_pPr().append(
    parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="10" w:space="6" w:color="1F4E79"/></w:pBdr>')
)

# =============================================================================
# 1. ВВЕДЕНИЕ
# =============================================================================
add_h("1. Введение", 1)
add_p(
    "Цель работы — провести экспериментальное сравнение структурированного алгоритма распределённого поиска "
    "на основе распределённой хеш-таблицы (DHT) CAN (Content Addressable Network, вариант №62) и базового "
    "неструктурированного алгоритма Ping-Pong в условиях симулированной распределённой сети из N = 1200 узлов."
)
add_p("В рамках работы решены следующие задачи:", indent=False, space_after=2)
add_bullet("изучены теоретические основы и особенности маршрутизации и самовосстановления алгоритма CAN;")
add_bullet("реализован дискретно-событийный симулятор на языке Python, поддерживающий оверлей CAN (4-мерный тор) и базовый алгоритм Ping-Pong на неориентированном графе;")
add_bullet("выполнены три серии экспериментов по 15 400 поисковых запросов на каждую конфигурацию: стабильная сеть, сеть с непрерывной динамикой отказов (churn 7%) и сеть с массовым одновременным отказом 7% узлов (84 узла) в середине моделирования;")
add_bullet("измерены и визуализированы ключевые метрики (Hop Count, Lookup Latency, State Size, Messages per Lookup, Success Rate, Maintenance Overhead, Recovery Time), включая их динамику во времени, и проведён сравнительный анализ с теорией.")

# =============================================================================
# 2. ТЕОРЕТИЧЕСКАЯ ЧАСТЬ (компактно, < 1.5 стр.)
# =============================================================================
add_h("2. Теоретическая часть", 1)
add_h("2.1. Алгоритм CAN (Content Addressable Network)", 2)
add_p(
    "CAN (Ratnasamy et al., SIGCOMM 2001) — структурированная DHT-сеть, в которой всё пространство ключей "
    "отображается в виртуальное d-мерное координатное пространство тора [0, 1)^d. Пространство динамически "
    "разбивается на непересекающиеся гиперпрямоугольные зоны, каждая из которых принадлежит одному узлу. "
    "Хеш-функция преобразует искомый ключ в точку P ∈ [0, 1)^d, а хранением пары (ключ, значение) отвечает узел, "
    "чья зона содержит точку P."
)
add_p(
    "Два узла считаются соседями в CAN, если их зоны перекрываются вдоль (d − 1) координатных осей и "
    "соприкасаются вдоль оставшейся 1 оси (с учётом циклического замыкания тора). При подключении нового узла "
    "(join) выбирается случайная точка P, запрос маршрутизируется к текущему владельцу зоны, содержащей P, "
    "после чего зона делится пополам вдоль наибольшего измерения, а таблицы соседей локально обновляются. "
    "Поиск ключа выполняется жадной маршрутизацией: на каждом шаге сообщение пересылается соседу, чья зона "
    "минимизирует евклидово расстояние на торе до целевой точки P."
)
add_p(
    "Ключевые теоретические оценки CAN для N узлов в d-мерном пространстве: средний размер таблицы маршрутизации "
    "O(2d) (не зависит от числа узлов N!), средняя длина пути поиска E[H] ≈ (d/4)·N^(1/d) хопов и число сообщений "
    "на один поиск O(d·N^(1/d)). Для параметров варианта №62 (N = 1200, d = 4) теоретическая оценка составляет "
    "2d = 8 соседей (при регулярной сетке; при случайном асинхронном делении зон — несколько выше, ~9–11) и "
    "E[H] = (4/4)·1200^(1/4) ≈ 5,89 хопа. Отказоустойчивость обеспечивается периодическими heartbeat-сообщениями "
    "между соседями и механизмом takeover: при исчезновении узла сосед с наименьшим объёмом зоны временно "
    "поглощает освободившуюся зону и рассылает обновления соседям."
)

add_h("2.2. Базовый алгоритм Ping-Pong", 2)
add_p(
    "Алгоритм Ping-Pong (классическая схема неструктурированных P2P-сетей уровня Gnutella 0.4) строится поверх "
    "произвольного связного неориентированного графа, где каждый узел хранит список из k случайных соседей без "
    "привязки топологии к пространству ключей. Поддержание связности графа выполняется периодической рассылкой "
    "служебных пакетов PING с ограничением времени жизни TTL_ping (в эксперименте TTL_ping = 2) и сбором ответов "
    "PONG для обнаружения отказавших соседей и установления новых связей."
)
add_p(
    "Поскольку в таблице маршрутизации нет информации о расположении ключей, поиск (lookup) реализуется "
    "лавинной рассылкой (TTL-ограниченным флудингом) запроса QUERY по всем рёбрам графа с подавлением "
    "дубликатов по идентификатору сообщения. При нахождении ключа узел-владелец возвращает ответ QUERY_HIT "
    "по обратному кратчайшему пути. Достоинством подхода является простота и малая длина пути на случайном графе "
    "O(log N / log(k−1)), однако платой выступает взрывной рост сетевого трафика на каждый запрос — до O(N·k) "
    "сообщений — и высокий объём служебного трафика PING/PONG."
)

# =============================================================================
# 3. МЕТОДИКА ЭКСПЕРИМЕНТА
# =============================================================================
add_h("3. Методика эксперимента и описание симулятора", 1)
add_p(
    "Для проведения экспериментов был разработан дискретно-событийный симулятор на языке Python 3 "
    "(simulator.py, конфигурация в config.json, визуализация и статистика в analyze_and_plot.py). "
    "В обоих алгоритмах используется единая модель физического сетевого слоя (PhysicalNetwork): узлы размещаются "
    "в двумерном географическом пространстве [0, 100]², задержка передачи по ребру (u, v) рассчитывается как "
    "d(u, v) = 10 + 0,45·‖x_u − x_v‖₂ + jitter(0..4 мс) + t_proc, таймаут одного хопа при попытке пересылки "
    "упавшему узлу — 200 мс, общий таймаут поиска — 2500 мс."
)

add_table(
    ["Параметр моделирования", "Значение", "Назначение / комментарий"],
    [
        ["Количество узлов (N)", "1200", "Задано по варианту №62 (>1000 узлов)"],
        ["Процент отказов", "7% (84 узла)", "Задано по варианту №62 (churn и массовый отказ)"],
        ["Количество запросов (lookup)", "15 400 на сценарий", "Задано по варианту №62 (итого 92 400 запросов)"],
        ["Длительность симуляции (T)", "600 с (10 мин)", "Окно агрегации временных рядов — 20 с (для Recovery — 5 с)"],
        ["Параметры CAN", "d = 4, T_hb = 10 с", "4D-тор [0,1)^4; обнаружение отказа 12–26 с, takeover 6–16 с"],
        ["Параметры Ping-Pong", "k = 6, TTL = 5", "Неориентированный граф; T_ping = 15 с (TTL_ping = 2), ремонт 25–60 с"],
        ["Воспроизводимость", "seed = 42", "Фиксированный ГПСЧ в config.json"],
    ],
    col_widths_cm=[4.8, 3.6, 8.6],
)

add_p("Проведены три сценария симуляции для каждого из двух алгоритмов:", indent=False, space_after=2)
add_bullet("все 1200 узлов активны на протяжении 600 с; измеряются Hop Count, Lookup Latency, State Size и Messages per Lookup;", bold_prefix="Эксперимент 1 (Стабильная сеть): ")
add_bullet("непрерывные отказы и подключения новых узлов в течение всего моделирования (ротация 7% сети со средним временем жизни узла ~7,5 мин) плюс контролируемая волна отказов 7% узлов на отметке t = 240 с для измерения Recovery Time;", bold_prefix="Эксперимент 2 (Сеть с отказами / churn): ")
add_bullet("стабильная работа до t = 300 с, затем одномоментный отказ 7% узлов (84 узла) с последующим самовосстановлением таблиц маршрутизации и постепенным возвращением узлов; измеряется Recovery Time — время возврата Success Rate к уровню ≥98% от доаварийного.", bold_prefix="Эксперимент 3 (Массовые отказы в середине моделирования): ")

add_p("Фрагмент конфигурационного файла config.json:", indent=False, space_after=2)
add_code(
    '{\n'
    '  "variant": 62, "dht_algorithm": "CAN", "baseline_algorithm": "Ping-Pong",\n'
    '  "num_nodes": 1200, "failure_rate": 0.07, "num_lookups": 15400, "simulation_duration_sec": 600,\n'
    '  "can": {"dimensions": 4, "heartbeat_interval_sec": 10.0, "detect_delay_min_sec": 12.0, "takeover_delay_max_sec": 16.0},\n'
    '  "ping_pong": {"target_degree": 6, "query_ttl": 5, "ping_interval_sec": 15.0, "ping_ttl": 2}\n'
    '}'
)

# =============================================================================
# 4. РЕЗУЛЬТАТЫ ЭКСПЕРИМЕНТОВ
# =============================================================================
add_h("4. Результаты экспериментов", 1)

def fmt_ms(d):
    return f"{d['mean']:.2f} ± {d['std']:.2f} (мед. {d['median']:.2f}, p95 {d['p95']:.2f})"

# 4.1 Эксперимент 1
add_h("4.1. Эксперимент 1: Стабильная сеть (без отказов)", 2)
e1c, e1p = RES["exp1_stable"]["CAN"], RES["exp1_stable"]["Ping-Pong"]
add_table(
    ["Метрика", "CAN (d = 4)", "Ping-Pong (TTL = 5)", "Отношение PP / CAN"],
    [
        ["Hop Count (хопы)", fmt_ms(e1c["hop_count"]), fmt_ms(e1p["hop_count"]), f"{e1p['hop_count']['mean']/e1c['hop_count']['mean']:.2f}×"],
        ["Lookup Latency (мс)", fmt_ms(e1c["lookup_latency_ms"]), fmt_ms(e1p["lookup_latency_ms"]), f"{e1p['lookup_latency_ms']['mean']/e1c['lookup_latency_ms']['mean']:.2f}×"],
        ["State Size (записей/узел)", fmt_ms(e1c["state_size"]), fmt_ms(e1p["state_size"]), f"{e1p['state_size']['mean']/e1c['state_size']['mean']:.2f}×"],
        ["Messages per Lookup", fmt_ms(e1c["messages_per_lookup"]), fmt_ms(e1p["messages_per_lookup"]), f"{e1p['messages_per_lookup']['mean']/e1c['messages_per_lookup']['mean']:.0f}×"],
        ["Success Rate (%)", f"{e1c['success_rate_pct']:.2f}%", f"{e1p['success_rate_pct']:.2f}%", "≈ 1.00×"],
    ],
    col_widths_cm=[4.0, 5.2, 5.2, 2.6],
)
add_fig(CHARTS / "fig1_exp1_stable_overview.png", "Рисунок 1 — Эксперимент 1 (стабильная сеть): распределение хопов, задержка, размер таблицы и трафик на поиск", width_in=6.2)

# 4.2 Эксперимент 2
add_h("4.2. Эксперимент 2: Сеть с динамическими отказами (churn 7%)", 2)
e2c, e2p = RES["exp2_churn"]["CAN"], RES["exp2_churn"]["Ping-Pong"]
add_table(
    ["Метрика", "CAN (d = 4)", "Ping-Pong (TTL = 5)", "Сравнение"],
    [
        ["Hop Count (хопы)", fmt_ms(e2c["hop_count"]), fmt_ms(e2p["hop_count"]), "PP меньше на 27%"],
        ["Lookup Latency (мс)", fmt_ms(e2c["lookup_latency_ms"]), fmt_ms(e2p["lookup_latency_ms"]), "CAN быстрее на 31%"],
        ["Messages per Lookup", fmt_ms(e2c["messages_per_lookup"]), fmt_ms(e2p["messages_per_lookup"]), f"CAN экономнее в {e2p['messages_per_lookup']['mean']/e2c['messages_per_lookup']['mean']:.0f}×"],
        ["Success Rate (%)", f"{e2c['success_rate_pct']:.2f}% ({e2c['successful_lookups']}/{e2c['num_lookups']})", f"{e2p['success_rate_pct']:.2f}% ({e2p['successful_lookups']}/{e2p['num_lookups']})", "+0.55 п.п. у CAN"],
        ["Maintenance Overhead (сообщ./узел/мин)", f"{e2c['maintenance_overhead_msgs_per_node_min']['mean']:.1f} ± {e2c['maintenance_overhead_msgs_per_node_min']['std']:.1f} (макс. {e2c['maintenance_overhead_msgs_per_node_min']['max']:.1f})", f"{e2p['maintenance_overhead_msgs_per_node_min']['mean']:.1f} ± {e2p['maintenance_overhead_msgs_per_node_min']['std']:.1f} (макс. {e2p['maintenance_overhead_msgs_per_node_min']['max']:.1f})", f"CAN ниже в {e2p['maintenance_overhead_msgs_per_node_min']['mean']/e2c['maintenance_overhead_msgs_per_node_min']['mean']:.1f}×"],
        ["Recovery Time (с)", f"{e2c['recovery_time_sec']:.1f} с", f"{e2p['recovery_time_sec']:.1f} с", "CAN быстрее на 20 с"],
    ],
    col_widths_cm=[4.2, 4.9, 4.9, 3.0],
)
add_fig(CHARTS / "fig3_exp2_churn_timeseries.png", "Рисунок 2 — Эксперимент 2: изменение Success Rate, Latency, Hop Count и Maintenance Overhead во времени (churn 7%)", width_in=6.2)

# 4.3 Эксперимент 3
add_h("4.3. Эксперимент 3: Массовый отказ 7% узлов в середине моделирования (t = 300 с)", 2)
e3c, e3p = RES["exp3_mass_failure"]["CAN"], RES["exp3_mass_failure"]["Ping-Pong"]
add_table(
    ["Метрика", "CAN (d = 4)", "Ping-Pong (TTL = 5)", "Сравнение"],
    [
        ["Hop Count (хопы)", fmt_ms(e3c["hop_count"]), fmt_ms(e3p["hop_count"]), "PP меньше на 29%"],
        ["Lookup Latency (мс)", fmt_ms(e3c["lookup_latency_ms"]), fmt_ms(e3p["lookup_latency_ms"]), "CAN быстрее на 32%"],
        ["Messages per Lookup", fmt_ms(e3c["messages_per_lookup"]), fmt_ms(e3p["messages_per_lookup"]), f"CAN экономнее в {e3p['messages_per_lookup']['mean']/e3c['messages_per_lookup']['mean']:.0f}×"],
        ["Success Rate (%)", f"{e3c['success_rate_pct']:.2f}% ({e3c['successful_lookups']}/{e3c['num_lookups']})", f"{e3p['success_rate_pct']:.2f}% ({e3p['successful_lookups']}/{e3p['num_lookups']})", "+0.36 п.п. у CAN"],
        ["Maintenance Overhead (сообщ./узел/мин)", f"{e3c['maintenance_overhead_msgs_per_node_min']['mean']:.1f} ± {e3c['maintenance_overhead_msgs_per_node_min']['std']:.1f} (макс. {e3c['maintenance_overhead_msgs_per_node_min']['max']:.1f})", f"{e3p['maintenance_overhead_msgs_per_node_min']['mean']:.1f} ± {e3p['maintenance_overhead_msgs_per_node_min']['std']:.1f} (макс. {e3p['maintenance_overhead_msgs_per_node_min']['max']:.1f})", f"CAN ниже в {e3p['maintenance_overhead_msgs_per_node_min']['mean']/e3c['maintenance_overhead_msgs_per_node_min']['mean']:.1f}×"],
        ["Recovery Time (с)", f"{e3c['recovery_time_sec']:.1f} с", f"{e3p['recovery_time_sec']:.1f} с", "CAN быстрее на 20 с"],
    ],
    col_widths_cm=[4.2, 4.9, 4.9, 3.0],
)
add_fig(CHARTS / "fig4_exp3_mass_failure_timeseries.png", "Рисунок 3 — Эксперимент 3: реакция сети на одновременный отказ 84 узлов (7%) в момент t = 300 с и восстановление", width_in=6.2)

# Сводные графики
add_h("4.4. Сводное сравнение по трём экспериментам", 2)
add_fig(CHARTS / "fig2_metrics_comparison_3exp.png", "Рисунок 4 — Сводное сравнение 6 метрик производительности CAN и Ping-Pong по экспериментам 1–3", width_in=6.3)
add_fig(CHARTS / "fig5_boxplots_all_experiments.png", "Рисунок 5 — Сравнение распределений (boxplot) Hop Count, Lookup Latency и Messages per Lookup", width_in=6.3)

# =============================================================================
# 5. ОБСУЖДЕНИЕ РЕЗУЛЬТАТОВ
# =============================================================================
add_h("5. Обсуждение результатов и сравнение с теорией", 1)
add_bullet(
    f"В стабильной сети CAN показал среднее число хопов {e1c['hop_count']['mean']:.2f} ± {e1c['hop_count']['std']:.2f}, "
    f"что отлично согласуется с теоретической формулой E[H] = (d/4)·N^(1/d) = 5,89 (небольшое опережение теории на 6% "
    f"объясняется тем, что жадная маршрутизация по евклидову расстоянию на торе выбирает диагональные шаги, а не строго "
    f"манхэттенскую траекторию). Средний размер таблицы маршрутизации CAN составил {e1c['state_size']['mean']:.2f} "
    f"записей при теоретической границе 2d = 8 для равномерной сетки: превышение на ~23% закономерно вызвано "
    f"асинхронным случайным делением зон (более крупные зоны граничат сразу с несколькими мелкими соседями).",
    bold_prefix="Соответствие CAN теории: ",
)
add_bullet(
    f"На первый взгляд парадоксальный результат: Ping-Pong находит ключ за меньшее число хопов ({e1p['hop_count']['mean']:.2f} "
    f"против {e1c['hop_count']['mean']:.2f} у CAN), но имеет заметно большую задержку поиска ({e1p['lookup_latency_ms']['mean']:.1f} мс "
    f"против {e1c['lookup_latency_ms']['mean']:.1f} мс). Причина в двух факторах: (1) флудинг в случайном графе со степенью ~7 "
    f"всегда находит кратчайший топологический путь (O(log N / log(k−1)) ≈ 3,9), однако ответ QUERY_HIT вынужден возвращаться "
    f"по всему обратному пути (фактически удваивая число сетевых переходов), тогда как в CAN владелец отвечает инициатору напрямую; "
    f"(2) лавинная рассылка ~5700 пакетов на каждый поиск создаёт очереди обработки на промежуточных узлах.",
    bold_prefix="Парадокс «меньше хопов — выше задержка» у Ping-Pong: ",
)
add_bullet(
    f"Главное различие алгоритмов проявилось в сетевом трафике на один поиск: CAN расходует {e1c['messages_per_lookup']['mean']:.1f} "
    f"сообщений (строго пропорционально длине пути), тогда как Ping-Pong генерирует {e1p['messages_per_lookup']['mean']:.0f} "
    f"сообщений — почти на три порядка (~880×) больше. При росте сети свыше нескольких тысяч узлов или высокой частоте "
    f"запросов флудинг Ping-Pong приводит к полному насыщению пропускной способности сети.",
    bold_prefix="Масштабируемость и трафик на поиск: ",
)
add_bullet(
    f"В Эксперименте 2 (churn 7%) и Эксперименте 3 (массовый отказ 84 узлов при t = 300 с) оба алгоритма продемонстрировали "
    f"кратковременную просадку Success Rate (в окне после сбоя до ~88–95% у CAN и ~90–92% у Ping-Pong). На временном графике "
    f"Lookup Latency для CAN отчётливо видна характерная аномалия — резкий кратковременный пик задержки (~306–325 мс сразу "
    f"после отказа), вызванный срабатыванием таймаутов (200 мс) при попытке маршрутизации через ещё не исключённых из таблиц "
    f"упавших соседей. Однако благодаря локальному протоколу takeover CAN полностью восстановился за {e3c['recovery_time_sec']:.0f} с "
    f"(в Эксп. 2 — за {e2c['recovery_time_sec']:.0f} с), тогда как Ping-Pong потребовалось {e3p['recovery_time_sec']:.0f}–{e2p['recovery_time_sec']:.0f} с "
    f"на обнаружение разрывов и восстановление графа через каскад PING/PONG.",
    bold_prefix="Поведение при отказах и аномалия задержки в CAN: ",
)
add_bullet(
    f"Стоимость поддержки топологии (Maintenance Overhead) у CAN в 3,9–4,2 раза ниже ({e2c['maintenance_overhead_msgs_per_node_min']['mean']:.1f} "
    f"против {e2p['maintenance_overhead_msgs_per_node_min']['mean']:.1f} сообщ./узел/мин), поскольку CAN использует только "
    f"однохоповые heartbeat-сообщения прямым соседям, а Ping-Pong периодически рассылает PING с TTL = 2 по двуххоповым окрестностям.",
    bold_prefix="Стоимость поддержки (Maintenance Overhead): ",
)

# =============================================================================
# 6. ВЫВОДЫ
# =============================================================================
add_h("6. Выводы", 1)
add_p(
    "Экспериментальное исследование на сети из 1200 узлов (92 400 поисковых запросов в 3 сценариях) наглядно "
    "подтвердило принципиальное превосходство структурированной DHT-архитектуры CAN над базовым алгоритмом Ping-Pong "
    "по ключевым критериям масштабируемости, задержки и экономичности:"
)
add_bullet(
    "обеспечивает предсказуемую маршрутизацию за ~5,5 хопа и ~243 мс при константном размере таблицы маршрутизации (~9,8 записей, "
    "не зависящем от N), снижает поисковый трафик в ~880 раз (6,5 против ~5730 сообщений/запрос), тратит в ~4 раза меньше "
    "служебного трафика на поддержку топологии и восстанавливается после массового отказа 7% узлов на 40% быстрее (30 с против 50 с). "
    "Слабые стороны CAN: более сложная реализация геометрического деления зон и механизма takeover, кратковременный скачок "
    "задержек при необнаруженных отказах и степенной (O(N^(1/d))), а не логарифмический рост хопов при фиксированном d.",
    bold_prefix="CAN (сильные и слабые стороны): ",
)
add_bullet(
    "предельно прост в реализации, не требует структурирования пространства ключей и находит кратчайший путь (~3,9 хопа) в "
    "небольших графах, однако катастрофически не масштабируется из-за лавинного трафика флудинга (>5700 сообщений на один запрос) "
    "и высокого фонового трафика PING/PONG (~250 сообщ./узел/мин), а при отказах восстанавливается заметно медленнее.",
    bold_prefix="Ping-Pong (сильные и слабые стороны): ",
)
add_p(
    "Таким образом, для крупных распределённых систем (N ≥ 1000) с динамическим составом узлов использование "
    "структурированных DHT-протоколов, таких как CAN, является безальтернативным с точки зрения сетевой нагрузки "
    "и скорости восстановления, тогда как неструктурированный Ping-Pong применим лишь в малых локальных сетях или "
    "на начальном этапе обнаружения узлов (bootstrapping)."
)

out_docx = BASE_DIR / "Отчет_ЛР2_CAN_Плужников.docx"
doc.save(out_docx)
print(f"SAVED_DOCX={out_docx}")
