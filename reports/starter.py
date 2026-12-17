"""The ready-made report: a notebook for its data, two snippets and the pages.

The layout, colours, pictures and wording follow the report in https://github.com/SC-TPP/LGBF
(see silver/starting/LICENSE-LGBF.txt).
"""

from django.db import transaction

from gold.models import Notebook
from gold.runner import queue as queue_notebook

from .designs import clean_body
from .models import Design, Report

PURPLE, BLUE, GREEN, GREY = "#5d2381", "#2b4563", "#23815d", "#808080"
NOTEBOOK = "Report data"

SETTINGS = """COUNCIL = {council!r}
BASIS = "real"  # or "cash"
YEARS = 10

values = load("indicator_values", price_basis=BASIS, local_authority=COUNCIL)
indicators = load("indicators")
averages = load("averages", price_basis=BASIS)
len(values)"""

LAYOUT = """# Shorter or clearer names for some themes
TITLES = {
    "Education: Other": "Education: Satisfaction",
    "Care: Children & Families Social Work": "Care: Social Work (Looked After Children)",
    "Care: Adult Care - At Home Care": "Care: At Home Care",
    "Care: Adult Care - Adult Health Care": "Care: Adult Health Care",
    "Environment: Climate Change Emissions": "Environment: Climate Change",
    "Property & Regulation: Housing - Property and Assets":
        "Property & Regulation: Housing Property & Assets",
    "Corporate: Housing - Management & Homelessness": "Corporate: Housing Rent",
}

# A page for each line. Themes with a + between them share a page.
PAGES = [
    "Education: Early Years",
    "Education: Primary Schools",
    "Education: Secondary Schools",
    "Education: School Leaver Tariff + Education: Satisfaction",
    "Education: School Attendance",
    "Care: Social Work (Looked After Children)",
    "Care: At Home Care",
    "Care: Adult Health Care",
    "Environment: Waste & Recycling",
    "Environment: Road Maintenance",
    "Environment: Parks & Open Spaces",
    "Environment: Climate Change",
    "Environment: Street Cleaning",
    "Economy: Leisure Facilities & Attractions",
    "Economy: Employment",
    "Economy: Economic Growth",
    "Property & Regulation: Cost of Regulation",
    "Property & Regulation: Corporate Property Assets + Property & Regulation: Planning",
    "Property & Regulation: Housing Property & Assets",
    "Corporate: Housing Rent + Corporate: Council Tax",
    "Corporate: Financial Position",
    "Corporate: Grants & Funding",
    "Corporate: Absence + Corporate: Gender Pay Gap",
]

# The last theme on each overview page. The tables fill one column, then the next.
OVERVIEW_ENDS = [
    "Care: Social Work (Looked After Children)",
    "Environment: Street Cleaning",
    "Property & Regulation: Housing Property & Assets",
]

# A line under the title of a page
NOTES = {notes}"""

DATA = """medians = averages[["code", "year", "group", "value_median"]].rename(
    columns={"group": "family_group", "value_median": "family_median"}
)
about = indicators[[
    "code", "sort_code", "title", "report_group", "report_subgroup", "family_grouping",
    "number_format", "axis_min", "axis_max", "dashed_years",
]].copy()
for column in ("report_group", "report_subgroup"):
    about[column] = about[column].fillna("").replace("", "Other")
about["sort_code"] = about["sort_code"].fillna("").where(about["sort_code"] != "", about["code"])
about["section"] = (about["report_group"] + ": " + about["report_subgroup"]).replace(TITLES)
about["report_subgroup"] = about["section"].str.split(": ", n=1).str[1]

# Some indicators use the other family grouping than most of their kind do.
people = about["sort_code"].str.match("CHN|SW|HSN")
about["other_grouping"] = (people != (about["family_grouping"] == "People's services")).map(
    {True: "yes", False: "no"}
)

data = values.merge(medians, on=["code", "year", "family_group"], how="left")
data = data.merge(about, on="code")
data = data.rename(columns={
    "previous_value_change": "value_change",
    "previous_aim_change": "value_better",
})
# Above 0 means moving up the ranking, such as from 5th to 3rd.
for rank in ("family_rank", "scot_rank"):
    data[f"{rank}_gain"] = data[f"previous_{rank}_change"]
    data[f"previous_{rank}"] = data[rank] + data[f"{rank}_gain"]
data = data[data["value"].notna()]

# Which page each theme is on. Any that aren't in PAGES get a page of their own at the end.
places = {}
found = list(dict.fromkeys(data.sort_values("section")["section"]))
listed = {section for page in PAGES for section in page.split(" + ")}
for page in [*PAGES, *(section for section in found if section not in listed)]:
    sections = [section for section in page.split(" + ") if section in found]
    sizes = [data.loc[data["section"] == section, "code"].nunique() for section in sections]
    if len(sections) == 2 and max(sizes) <= 2:
        layout = "two themes"
    else:
        layout = "cards at the side" if sum(sizes) > 6 else "cards on top"
    names = [section.split(": ", 1)[1] for section in sections]
    for side, section in enumerate(sections, 1):
        places[section] = {
            "theme": " + ".join(sections),
            "theme_name": " + ".join(names),
            "page_title": section if layout == "two themes"
                else section.split(": ", 1)[0] + ": " + " + ".join(names),
            "side": side,
            "layout": layout,
            "note": next((NOTES[name] for name in sections if name in NOTES), ""),
            "position": len(places),
        }
everything = [section for page in PAGES for section in page.split(" + ")]
for section, place in places.items():
    # Count the ends before this theme, even if this council has nothing under one of them.
    before = everything[:everything.index(section)] if section in everything else everything
    place["overview"] = f"Overview {1 + sum(end in before for end in OVERVIEW_ENDS)}"
for column in (
    "theme", "theme_name", "page_title", "side", "layout", "note", "position", "overview",
):
    data[column] = data["section"].map({name: place[column] for name, place in places.items()})

data = data.sort_values(["position", "sort_code", "year"])
data = data[[
    "overview", "theme", "theme_name", "page_title", "note", "layout", "side",
    "section", "report_group", "report_subgroup", "sort_code", "title", "year", "value",
    "family_median", "previous_value", "value_change", "value_better",
    "family_rank", "previous_family_rank", "family_rank_gain",
    "scot_rank", "previous_scot_rank", "scot_rank_gain",
    "number_format", "axis_min", "axis_max", "dashed_years", "other_grouping", "is_latest",
]]
latest = data[data["is_latest"]].drop(columns="is_latest")
trends = data.groupby("sort_code").tail(YEARS).drop(columns="is_latest")
save(latest, "Latest")
save(trends, "Trends")
latest.head()"""

FAMILIES = """# The councils in each family group, with yours first
import pandas as pd

councils = load("indicator_values", price_basis=BASIS, is_latest=1)
councils = councils.merge(indicators[["code", "family_grouping"]], on="code")
order = {"Least Deprived": 1, "Rural": 1, "2": 2, "3": 3, "Most Deprived": 4, "Urban": 4}
councils["number"] = councils["family_group"].map(order)
councils = councils.dropna(subset=["number"]).drop_duplicates(
    ["family_grouping", "local_authority"]
)
tables = []
for grouping, rows in councils.groupby("family_grouping"):
    columns = {}
    for number in (1, 2, 3, 4):
        names = sorted(rows.loc[rows["number"] == number, "local_authority"])
        names.sort(key=lambda name: name != COUNCIL)
        columns[f"group_{number}"] = pd.Series(names, dtype=str)
    table = pd.DataFrame(columns).fillna("")
    table.insert(0, "family_grouping", grouping)
    tables.append(table)
families = pd.concat(tables)
save(families, "Family groups")
families"""

COVID = (
    "Note: the Covid-19 pandemic has impacted approaches to certification of school leaver "
    "attainment. For this reason the lines are dashed for the years affected, and care must be "
    "taken when comparing attainment."
)
NOTES = {"Education: Secondary Schools": COVID, "Education: School Leaver Tariff": COVID}
STIRLING_NOTES = {
    "Economy: Leisure Facilities & Attractions": "The spike for C&L 01 is due to Covid-19. The "
    "spike for C&L 03 is related to an isolated event that went globally viral."
}


def cells(council: str) -> list[dict]:
    notes = NOTES | (STIRLING_NOTES if council == "Stirling" else {})
    lines = "".join(f"    {name!r}:\n        {note!r},\n" for name, note in notes.items())
    intro = (
        "Makes the data for your report. To report on another council, change\n"
        "COUNCIL and run this again."
    )
    sources = [
        SETTINGS.replace("{council!r}", repr(council)),
        LAYOUT.replace("{notes}", f"{{\n{lines}}}"),
        DATA,
        FAMILIES,
    ]
    return [
        {"kind": "text", "source": intro},
        *({"kind": "code", "source": source} for source in sources),
    ]


def box(kind, x, y, w, h, /, data=None, css="", **more) -> dict:
    """An element. Anything that isn't one of its own properties is styling."""
    names = ("size", "weight", "color", "background", "border", "border_width", "radius")
    names += ("padding", "align", "valign", "shadow")
    style = {name: more.pop(name) for name in names if name in more}
    place = {"type": kind, "x": x, "y": y, "w": w, "h": h}
    return {**place, "data": data, "css": css, "style": style, **more}


def read(source: str, sort: str = "", **filters) -> dict:
    tests = [{"column": name, "is": True, "value": value} for name, value in filters.items()]
    return {"source": source, "filters": tests, "sort": sort}


def body(*elements, **more) -> dict:
    return clean_body({"elements": list(elements), **more})


def card() -> dict:
    border = {"border": "#d3d3d3", "border_width": 0.3, "radius": 1.3, "shadow": True}
    return box("text", 0, 0, 72, 30, text="", background="#ffffff", **border)


def data_card(latest: str) -> dict:
    value = "{{ row.value|number(row.number_format) }}"
    middle = {"align": "center", "valign": "middle"}
    return body(
        card(),
        box("text", 2, 1, 68, 14.5, text="{{ row.sort_code }}: {{ row.title }}",
            size=7, weight=700, css="text-wrap: balance;", **middle),
        box("text", 2, 17, 22, 5, text=value, size=9, weight=600, **middle),
        box("text", 2, 22, 22, 5, text="{{ row.year }}", size=8, **middle),
        box("trend", 23, 16, 26, 13, change="value_change", better="value_better",
            size=9, align="center"),
        box("badge", 53, 16, 14, 13, value="family_rank"),
        sample=read(latest) | {"limit": 1},
    )  # fmt: skip


def chart_card(trends: str) -> dict:
    back = card() | {"w": 195, "h": 125}
    series = [
        {"column": "value", "label": "{{ vars.council }}", "color": PURPLE},
        {"column": "family_median", "label": "Family group median", "color": GREEN},
    ]
    columns = [
        {"text": "{{ row.year }}", "label": "Period"},
        {"text": "{{ row.value|number(row.number_format) }}", "label": "Value"},
        {"text": "{% if row.family_rank %}#{{ row.family_rank }}{% endif %}", "label": "Rank"},
    ]
    return body(
        back,
        box("text", 4, 1, 34, 14, text="{{ row.sort_code }}", size=9, color=PURPLE,
            valign="middle"),
        box("text", 38, 1, 153, 14, text="{{ row.title }}", size=8, weight=700,
            align="center", valign="middle", css="text-wrap: balance; line-height: 1.1;"),
        box("chart", 3, 16, 134, 106, kind="area", across="year", series=series,
            low="@axis_min", high="@axis_max", format="@number_format", dashed="@dashed_years"),
        box("table", 140, 16, 52, 106, columns=columns, header=BLUE, size=7, weight=600,
            css="table { height: 100% } th, td { padding: .2em; white-space: nowrap }",
            border=BLUE, border_width=0.25, radius=1),
        sample=read(trends) | {"limit": 10},
    )  # fmt: skip


CLOSE = """line-height: 1.15;
h2 { margin-bottom: 1mm; }
h3 { margin-bottom: .7mm; }
td { white-space: nowrap; }
td:first-child { white-space: normal; }"""


def overview_table() -> dict:
    number = "|number(row.number_format) }}"
    columns = [
        {"text": "{{ row.sort_code }}: {{ row.title }}", "label": "Indicator",
         "align": "left", "width": 35},
        {"text": "{{ row.year }}", "label": "Period", "width": 9},
        {"text": "{{ row.value" + number, "label": "Value",
         "change": "value_change", "better": "value_better", "width": 10},
        {"text": "{{ row.previous_value" + number, "label": "Previous value", "width": 10},
        {"text": "{{ row.family_rank }}", "label": "Rank (FG)",
         "change": "family_rank_gain", "better": "family_rank_gain"},
        {"text": "{{ row.previous_family_rank }}", "label": "Previous rank (FG)"},
        {"text": "{{ row.scot_rank }}", "label": "Rank (Scotland)",
         "change": "scot_rank_gain", "better": "scot_rank_gain"},
        {"text": "{{ row.previous_scot_rank }}", "label": "Previous rank (Scotland)"},
    ]  # fmt: skip
    return {"columns": columns, "header": BLUE, "below": True, "css": CLOSE}


def cover(council: str) -> dict:
    logo = [box("image", 350, 236, 46, 48, picture="stirling", color="#ffffff")]
    return body(
        box("image", 98, 3, 186, 276, picture="scotland", color="#9b9b9b"),
        box("text", 304, 0, 10, 297, text="", background=GREY),
        box("text", 325, 0, 95, 297, text="", background=BLUE),
        box("text", 12, 30, 280, 52, text="{{ vars.title }}", size=50, weight=300, valign="bottom"),
        box("text", 14, 84, 62, 1.2, text="", background=PURPLE, radius=0.6),
        box("text", 13, 89, 280, 14, text="{{ vars.subtitle }}", size=26),
        box("text", 13, 105, 280, 10, text="{{ vars.date }}", size=19),
        *(logo if council == "Stirling" else []),
        plain=True,
    )


def every_page() -> dict:
    return body(
        box("text", 12, 4, 396, 14, text="{{ page_title }}", size=23, weight=300, color=PURPLE,
            valign="middle"),
        box("text", 0, 289.5, 420, 7.5, text="Page {{ page_number }}", size=12, weight=600,
            color="#ffffff", background=PURPLE, align="right", valign="middle",
            css="padding-right: 12mm;"),
    )  # fmt: skip


def contents() -> dict:
    sideways = "writing-mode: vertical-rl; transform: rotate(180deg); "
    sideways += "letter-spacing: .12em; line-height: 1;"
    return body(
        box("text", 5, 24, 53, 258, text="Contents", size=112, weight=300, color=BLUE,
            align="left", valign="middle", css=sideways),
        box("contents", 58, 24, 350, 258, size=15, weight=300, header=PURPLE, columns=4,
            stacked=True, css="h2, p { height: 24mm; margin: 0 0 4mm; padding: 0 2mm 0 0; }\n"
            "h2 { height: 14mm; margin: 5mm 0 9mm; padding: 2mm 3mm 0; font-weight: 300; }"),
    )  # fmt: skip


INTRODUCTION = """The Local Government Benchmarking Framework (LGBF) is a nationally \
co-ordinated initiative developed by SOLACE (Scotland) and COSLA, and supported by the \
Improvement Service. It provides a consistent and transparent approach to benchmarking across \
all 32 Scottish councils. Now well into its second decade, the LGBF continues to play a vital \
role in supporting evidence-based decision-making, enabling councils to compare performance, \
identify good practice, and drive improvement.

This year's report is published at a time when councils continue to navigate sustained and \
deepening financial, workforce and demand pressures. The operating environment remains \
challenging; rising inflation, persistent workforce pressures, and the ongoing cost of living \
crisis have placed sustained strain on services and resources.

Against this backdrop, {{ vars.council }} Council remains focused on delivering high-quality, \
person-centred services that meet the needs of our diverse communities. The Council has \
demonstrated adaptability and innovation in responding to complex and shifting demands; \
sustaining core services while also piloting new approaches and delivery models.

Partnership working continues to be a cornerstone of our approach. Strong and responsive \
relationships with local communities, third sector organisations, and private sector partners \
have enabled us to target support where it's needed most, protect vulnerable residents, and \
build community resilience.

Our commitment to transparency and accountability is underpinned by our ongoing participation \
in the LGBF. The framework provides robust and accessible data that helps local residents, \
stakeholders, and decision-makers understand our performance within the wider national context. \
This evidence not only helps track progress and identify areas for development, but also \
supports shared learning and innovation across the sector.

As {{ vars.council }} Council looks ahead, the insights provided through the LGBF will remain \
central to shaping priorities, informing resource allocation, and ensuring continuous \
improvement in the delivery of public services."""


def introduction() -> dict:
    return body(
        box("text", 12, 26, 206, 255, text=INTRODUCTION, size=13, css="line-height: 1.45;"),
        box("image", 236, 8, 172, 276, picture="councils", highlight="{{ vars.council }}",
            highlight_color=PURPLE),
        title="Local Government Benchmarking Framework Report",
    )  # fmt: skip


ABOUT = """<h2>What is the LGBF?</h2>
<p>The LGBF is a benchmarking instrument with a primary objective of empowering senior
management teams and elected officials to scrutinise council services. Rooted in the
collaborative efforts of SOLACE (Scotland) and COSLA it uses measurement standards and
comparable data as catalysts for improving services.</p>
<p>The framework is a key component of each council's legal obligations for public performance
reporting. It supersedes the preceding Statutory Performance Indicators (SPI) regimen,
reflecting an evolved approach to measuring and enhancing council services.</p>
<h2>Key points</h2>
<ol>
  <li>This report presents indicators grouped in an order that reflects the citizen's journey,
  creating a more meaningful experience both in terms of analytical insights and readability.
  The indicators are arranged starting from: early education, care, environment, economy,
  property &amp; regulation, and corporate.</li>
  <li>This report is run at a point in time. Each indicator will be as up to date as the data
  published by the Improvement Service at that time.</li>
</ol>"""

SYMBOLS = """<table>
  <thead><tr><th>Item</th><th>Explanation</th></tr></thead>
  <tbody>
  <tr><td>{{ row.value|number(row.number_format) }}<br>{{ row.year }}</td>
    <td>Data collection period and result.</td></tr>
  <tr><td>Improving &amp; increasing</td>
    <td>Direction of travel (increasing or decreasing) and whether this means improvement or
    deterioration.</td></tr>
  <tr><td>{{ trend(1, 1, caption=false) }}<br>{{ trend(0, 0, caption=false) }}<br>{{ \
trend(-1, -1, caption=false) }}</td>
    <td>Green arrow: ranking or performance improved compared to before.<br>
    Grey line: ranking or performance stayed the same as before.<br>
    Red arrow: ranking or performance deteriorated compared to before.</td></tr>
  <tr><td class="rank">{{ badge(row.family_rank) }}</td>
    <td>Rank within {{ vars.council }} Council's family group.<br>
    NB. there are two family groupings. See the next page.</td></tr>
  <tr><td>FG</td>
    <td>FG stands for family group. For more information, please refer to the next page.</td></tr>
  <tr><td>Scotland</td>
    <td>The national ranking illustrates where {{ vars.council }} Council stands in relation to
    all other local authorities in Scotland. Please note that this may not always provide useful
    insights, as certain outcomes may involve comparisons that are not strictly
    comparable.</td></tr>
  </tbody>
</table>"""


def about(latest: str, data_card_id: int, table: dict) -> dict:
    example = read(latest, sort_code="CHN 10") | {"limit": 1}
    words = "h2 { margin: 0 0 3mm; font-size: 1.35em; font-weight: 400; }\n"
    words += "p, li { margin-bottom: 4mm; }\nol { padding-left: 6mm; }\nol + h2, p + h2 "
    words += "{ margin-top: 12mm; }"
    cells = "table { border-collapse: separate; border-spacing: 2mm; }\n"
    cells += "td { height: 19mm; padding: 2mm 4mm; border: .25mm solid #a9a9a9; "
    cells += "border-radius: 1mm; text-align: center; line-height: 1.5; }\n"
    cells += f"th {{ padding: 2mm; border-radius: 1mm; background: {BLUE}; color: #fff; }}\n"
    cells += "td:first-child { width: 20%; }\n.badge { height: 14mm; }\n"
    cells += ".arrow { width: 1.8em; height: 1.2em; }"
    short = {**table, "columns": [c for c in table["columns"] if c["label"] not in NOT_SHOWN]}
    short["columns"] = [column | {"width": 0} for column in short["columns"]]
    return body(
        box("html", 12, 26, 146, 250, text=ABOUT, size=13, css=words),
        box("text", 170, 26, 238, 8, text="Symbology", size=17.5),
        box("text", 170, 36, 238, 8, text="Below is an explanation of the symbology used in "
            "this report.", size=13),
        box("snippet", 176, 50, 72, 30, example, snippet=data_card_id),
        box("table", 266, 53, 140, 24, example, size=9.5, weight=600, border=BLUE,
            border_width=0.25, radius=1, **short),
        box("html", 168, 90, 242, 192, example, text=SYMBOLS, size=13, css=cells),
    )  # fmt: skip


NOT_SHOWN = ("Indicator", "Period")
ARROW = (
    '<svg viewBox="0 0 170 4" fill="#222"><path d="M0 2 4 .4V1.7H166V.4L170 2 166 3.6V2.3H4V3.6Z"/>'
    "</svg>\n<p><span>{}</span><span>{}</span></p>"
)


def families(source: str, latest: str) -> dict:
    parts = []
    for left, grouping, title, words, ends in (
        (12, "People's services", "Children, Social Work and Housing indicators",
         "These councils are grouped by the <b>type of population</b> they serve, "
         "e.g. level of deprivation and affluence.", ("Least deprived", "Most deprived")),
        (220, "Other services",
         "Environmental, Culture &amp; Leisure, Economic Development, Corporate &amp; Property "
         "indicators", "These councils are grouped by the <b>type of area</b> they serve, "
         "e.g. rural, semi-rural and urban.", ("Rural", "Urban")),
    ):  # fmt: skip
        columns = [
            {"text": f"{{{{ row.group_{n} }}}}", "label": f"Family group {n}", "width": 25}
            for n in (1, 2, 3, 4)
        ]
        parts += [
            box("html", left, 44, 188, 31, text=f"<h2>{title}</h2>\n<p>{words}</p>", size=13,
                align="center", valign="bottom",
                css="h2 { margin-bottom: 2mm; font-size: 1.3em; font-weight: 400; }\n"
                "b { padding: 0 1mm; border-radius: 1mm; background: #d3d3d3; }"),
            box("table", left, 78, 188, 126, read(source, family_grouping=grouping), size=12,
                columns=columns, header=BLUE, border=BLUE, border_width=0.25, radius=1.5,
                mark="{{ vars.council }}", mark_color=PURPLE,
                css="table { height: 100%; }\n"
                "td { height: 11%; padding: 0; white-space: nowrap; }"),
            box("html", left + 9, 207, 170, 13, text=ARROW.format(*ends), size=13,
                css="p { display: flex; justify-content: space-between; }"),
        ]  # fmt: skip
    return body(
        box("text", 12, 22, 396, 20, size=13, text="To facilitate meaningful comparisons from "
            'the LGBF data, communities and councils are grouped into "family groups" based on '
            "similarities in the populations they serve (e.g. relative affluence or deprivation) "
            "and the type of area they serve (e.g. urban, semi-rural, rural). Comparing like with "
            "like allows for more useful insights and opportunities for learning and improvement."),
        *parts,
        box("html", 12, 226, 396, 58, read(latest, other_grouping="yes"), size=10.5,
            text="<p>The following indicators use the other family grouping than their category "
            "would suggest. The Improvement Service feels that this better represents the "
            "data.</p>\n<ul>\n{% for row in rows %}<li>{{ row.sort_code }}: {{ row.title }}</li>\n"
            "{% endfor %}</ul>",
            css="p { margin-bottom: 2mm; font-size: 1.24em; }\n"
            "ul { columns: 3; column-gap: 8mm; padding-left: 4mm; }\nli { break-inside: avoid; }"),
    )  # fmt: skip


def theme_pages(latest: str, trends: str, card_id: int, chart_id: int) -> list[tuple]:
    """Three layouts. Pages of all three are mixed, to keep the themes in order."""
    heading = {"heading": "{{ row.report_group }}", "title": "{{ row.page_title }}"}
    note = box("text", 13, 16.5, 395, 5, text="{{ row.note }}", size=9)

    def cards(x, y, w, h, /, columns=-1, **filters):
        rows = read(latest, theme="{{ each }}", **filters)
        return box("snippet", x, y, w, h, rows, snippet=card_id, by="sort_code",
                   columns=columns, gap=4)  # fmt: skip

    def charts(x, y, w, h, /, columns=2, rows=2, **filters):
        data = read(trends, theme="{{ each }}", **filters)
        return box("snippet", x, y, w, h, data, snippet=chart_id, by="sort_code",
                   columns=columns, rows=rows, gap=6)  # fmt: skip

    def page(name, layout, *elements, mix=True):
        repeat = {"data": read(latest, layout=layout), "column": "theme", "mix": mix}
        return ("page", name, body(*elements, repeat=repeat, **heading))

    second = read(latest, theme="{{ each }}", side="2")
    return [
        page("{{ row.theme_name }}", "cards on top", note, cards(12, 22.5, 396, 30),
             charts(12, 57, 396, 229), mix=False),
        page("{{ row.theme_name }}", "cards at the side", note, cards(12, 22.5, 58, 263, columns=1),
             charts(76, 22.5, 332, 263, rows=4)),
        page("{{ row.theme_name }}", "two themes", cards(12, 22.5, 186, 30, side="1"),
             charts(12, 57, 186, 229, columns=1, side="1"),
             box("text", 209.5, 0, 1, 289.5, text="", background=PURPLE),
             box("text", 222, 4, 186, 14, second, text="{{ row.page_title }}", size=23, weight=300,
                 color=PURPLE, valign="middle"),
             cards(222, 22.5, 186, 30, side="2"),
             charts(222, 57, 186, 229, columns=1, side="2")),
    ]  # fmt: skip


def free_name(taken, name: str) -> str:
    """The name, with a number if it's already used."""
    taken, wanted, number = set(taken), name, 1
    while name in taken:
        number += 1
        name = f"{wanted[:94]} {number}"
    return name


@transaction.atomic
def create_report(owner, name: str, council: str) -> Report:
    notebook = Notebook.objects.filter(
        owner=owner, name__startswith=NOTEBOOK, cells=cells(council)
    ).first()
    if notebook is None:
        taken = Notebook.objects.filter(owner=owner).values_list("name", flat=True)
        notebook = Notebook.objects.create(
            owner=owner, name=free_name(taken, NOTEBOOK), cells=cells(council)
        )
        queue_notebook(notebook)
    latest, trends = f"{notebook.name} / Latest", f"{notebook.name} / Trends"
    groups = f"{notebook.name} / Family groups"

    used = Design.objects.filter(owner=owner, kind=Design.Kind.SNIPPET)
    snippets = []
    for title, size, design in (
        ("Data card", (72, 30), data_card(latest)),
        ("Chart and table card", (195, 125), chart_card(trends)),
    ):
        # Use the same snippet again if it hasn't been changed.
        snippet = next(
            (
                item
                for item in used.filter(name__startswith=title, use_code=False)
                if item.body.get("elements") == design["elements"] and item.size == size
            ),
            None,
        )
        snippets.append(
            snippet
            or Design.objects.create(
                owner=owner,
                kind=Design.Kind.SNIPPET,
                name=free_name(used.values_list("name", flat=True), title),
                width=size[0],
                height=size[1],
                body=design,
            )
        )

    report = Report.objects.create(
        owner=owner,
        name=name,
        values={
            "council": council,
            "title": "Local Government Benchmarking Framework",
            "subtitle": f"{council} Council by theme",
            "date": "",
        },
    )
    table = overview_table()
    overview = box("table", 12, 22, 396, 264, read(latest, overview="{{ each }}"), size=9,
                   weight=600, split=True, heading="report_group", group="report_subgroup",
                   across=2, gap=20, **table)  # fmt: skip
    opening = {"heading": "Opening"}
    pages = [
        ("base", "Every page", every_page()),
        ("page", "Cover", cover(council)),
        ("page", "Table of contents", contents()),
        ("page", "Introduction", introduction() | opening),
        ("page", "About this report", about(latest, snippets[0].pk, table) | opening),
        ("page", "Family groups", families(groups, latest) | opening),
        ("page", "Overview", body(overview, repeat={"data": read(latest), "column": "overview"},
                                  **opening)),
        *theme_pages(latest, trends, snippets[0].pk, snippets[1].pk),
    ]  # fmt: skip
    for position, (kind, title, design) in enumerate(pages):
        report.designs.create(owner=owner, kind=kind, name=title, position=position, body=design)
    return report
