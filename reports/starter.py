"""The ready-made report: a notebook for its data, two snippets and the pages.

The layout, colours and cards follow the report in https://github.com/SC-TPP/LGBF.
"""

from django.db import transaction

from gold.models import Notebook
from gold.runner import queue as queue_notebook

from .designs import clean_body
from .models import Design, Report

PURPLE, BLUE, GREEN, GREY = "#5d2381", "#2b4563", "#23815d", "#808080"
NOTEBOOK = "Report data"

CODE = """COUNCIL = {council!r}
BASIS = "real"  # or "cash"
YEARS = 10

values = load("indicator_values", price_basis=BASIS, local_authority=COUNCIL)
indicators = load("indicators")
averages = load("averages", price_basis=BASIS)
len(values)"""

CODE_2 = """medians = averages[["code", "year", "group", "value_median"]].rename(
    columns={"group": "family_group", "value_median": "family_median"}
)
about = indicators[[
    "code", "sort_code", "title", "report_group", "report_subgroup",
    "number_format", "axis_min", "axis_max", "dashed_years",
]].copy()
for column in ("report_group", "report_subgroup"):
    about[column] = about[column].fillna("").replace("", "Other")
about["sort_code"] = about["sort_code"].fillna("").where(about["sort_code"] != "", about["code"])
about["section"] = about["report_group"] + ": " + about["report_subgroup"]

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

data = data.sort_values(["report_group", "report_subgroup", "sort_code", "year"])
data = data[[
    "section", "report_group", "report_subgroup", "sort_code", "title", "year", "value",
    "family_median", "previous_value", "value_change", "value_better",
    "family_rank", "previous_family_rank", "family_rank_gain",
    "scot_rank", "previous_scot_rank", "scot_rank_gain",
    "number_format", "axis_min", "axis_max", "dashed_years", "is_latest",
]]
data = data[data["value"].notna()]
latest = data[data["is_latest"]].drop(columns="is_latest")
trends = data.groupby("sort_code").tail(YEARS).drop(columns="is_latest")
save(latest, "Latest")
save(trends, "Trends")
latest.head()"""


def cells(council: str) -> list[dict]:
    return [
        {
            "kind": "text",
            "source": "Makes the data for your report. To report on another council, change\n"
            "COUNCIL and run this again.",
        },
        {"kind": "code", "source": CODE.replace("{council!r}", repr(council))},
        {"kind": "code", "source": CODE_2},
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
    rank = "{% if row.family_rank %}#{{ row.family_rank }}{% endif %}"
    middle = {"align": "center", "valign": "middle"}
    return body(
        card(),
        box("text", 2, 1, 68, 14.5, text="{{ row.sort_code }}: {{ row.title }}",
            size=7, weight=700, **middle),
        box("text", 2, 17, 22, 5, text=value, size=9, weight=600, **middle),
        box("text", 2, 22, 22, 5, text="{{ row.year }}", size=8, **middle),
        box("trend", 23, 16, 26, 13, change="value_change", better="value_better",
            size=9, align="center"),
        box("text", 55, 17, 11, 11, text=rank,
            css="width: 11mm; height: 11mm; left: auto; right: 4%;",
            size=10, weight=700, color="#ffffff", background=BLUE, radius=6, **middle),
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
        box("text", 4, 1, 34, 12, text="{{ row.sort_code }}", size=9, color=PURPLE,
            valign="middle"),
        box("text", 38, 1, 153, 12, text="{{ row.title }}", size=8, weight=700,
            align="center", valign="middle"),
        box("chart", 3, 14, 134, 108, kind="area", across="year", series=series,
            low="@axis_min", high="@axis_max", format="@number_format", dashed="@dashed_years"),
        box("table", 140, 14, 52, 108, columns=columns, header=BLUE, size=7, weight=600,
            css="table { height: 100% } th, td { padding: .2em; white-space: nowrap }",
            border=BLUE, border_width=0.25, radius=1),
        sample=read(trends) | {"limit": 10},
    )  # fmt: skip


def overview_table(latest: str) -> dict:
    number = "|number(row.number_format) }}"
    columns = [
        {"text": "{{ row.sort_code }}: {{ row.title }}", "label": "Indicator",
         "align": "left", "width": 40},
        {"text": "{{ row.year }}", "label": "Period"},
        {"text": "{{ row.value" + number, "label": "Value",
         "change": "value_change", "better": "value_better"},
        {"text": "{{ row.previous_value" + number, "label": "Previous value"},
        {"text": "{{ row.family_rank }}", "label": "Rank (family group)",
         "change": "family_rank_gain", "better": "family_rank_gain"},
        {"text": "{{ row.previous_family_rank }}", "label": "Previous rank (family group)"},
        {"text": "{{ row.scot_rank }}", "label": "Rank (Scotland)",
         "change": "scot_rank_gain", "better": "scot_rank_gain"},
        {"text": "{{ row.previous_scot_rank }}", "label": "Previous rank (Scotland)"},
    ]  # fmt: skip
    data = read(latest, report_group="{{ each }}")
    return box("table", 12, 23, 396, 260, data, columns=columns, group="report_subgroup",
               header=BLUE, size=8.5)  # fmt: skip


def cover() -> dict:
    return body(
        box("text", 304, 0, 10, 297, text="", background=GREY),
        box("text", 325, 0, 95, 297, text="", background=BLUE),
        box("text", 12, 40, 280, 52, text="{{ vars.title }}", size=50, weight=300, valign="bottom"),
        box("text", 14, 95, 62, 1.2, text="", background=PURPLE, radius=0.6),
        box("text", 13, 101, 280, 14, text="{{ vars.subtitle }}", size=26),
        box("text", 13, 117, 280, 10, text="{{ vars.date }}", size=19),
        plain=True,
    )


def every_page() -> dict:
    return body(
        box("text", 12, 4, 396, 15, text="{{ page_name }}", size=27, weight=300, color=PURPLE,
            valign="middle"),
        box("text", 0, 289.5, 420, 7.5, text="Page {{ page_number }}", size=12, weight=600,
            color="#ffffff", background=PURPLE, align="right", valign="middle",
            css="padding-right: 12mm;"),
    )  # fmt: skip


INTRODUCTION = """Write your introduction here.

This report compares {{ vars.council }} with the other councils in Scotland, using the \
Local Government Benchmarking Framework. Each indicator has a card with its latest figure, \
whether it got better or worse, and its rank within the family group of similar councils. \
Below that, a chart shows the trend next to the family group median."""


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
            "subtitle": f"{council} by theme",
            "date": "",
        },
    )
    cards = box("snippet", 12, 20, 396, 30, read(latest, section="{{ each }}"),
                snippet=snippets[0].pk, by="sort_code", columns=-1, gap=5)  # fmt: skip
    charts = box("snippet", 12, 54, 396, 231, read(trends, section="{{ each }}"),
                 snippet=snippets[1].pk, by="sort_code", columns=0, gap=6)  # fmt: skip
    pages = [
        ("base", "Every page", every_page()),
        ("page", "Cover", cover()),
        ("page", "Contents", body(box("contents", 12, 24, 396, 260, size=11,
            css="ol { columns: 2; column-gap: 20mm }"))),
        ("page", "Introduction", body(box("text", 12, 26, 260, 240, text=INTRODUCTION, size=13))),
        ("page", "Overview: {{ each }}", body(overview_table(latest), repeat={
            "data": read(latest), "column": "report_group"})),
        ("page", "{{ each }}", body(cards, charts, repeat={
            "data": read(latest), "column": "section"})),
    ]  # fmt: skip
    for position, (kind, title, design) in enumerate(pages):
        report.designs.create(owner=owner, kind=kind, name=title, position=position, body=design)
    return report
