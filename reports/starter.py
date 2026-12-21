"""The ready-made report: a flow for its data, snippets and the pages.

The flow's "Ready-made report data" block runs SETTINGS, LAYOUT, DATA and FAMILIES below: the
app's own code, in the flow process. Before flows they were the cells of a notebook, and
untouched notebooks like that become flows (`update_notebooks`).

The layout, colours, pictures and wording follow the report in https://github.com/SC-TPP/LGBF
(see silver/starting/LICENSE-LGBF.txt).
"""

import ast
import hashlib
import json
import urllib.parse

from django.db import transaction

from gold.flow import blank
from gold.models import Notebook
from gold.runner import queue as queue_notebook

from .designs import clean_body
from .models import Design, Report
from .pictures import THEMES, theme_icon_svg

PURPLE, BLUE, GREEN, GREY = "#5d2381", "#2b4563", "#23815d", "#808080"
MUTED = "#5f5f5f"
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
    "number_format", "axis_min", "axis_max", "dashed_years", "aim",
    "numerator_title", "numerator_format", "denominator_title", "denominator_format",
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

# The period each result really covers, such as 2024 for a calendar year the LGBF labels 2023-24.
# It replaces "year" at the end; the LGBF's own label stays as "lgbf_year".
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August",
          "September", "October", "November", "December"]

def shown(period, kind, year):
    period, kind = str(period or ""), str(kind or "")
    if not period or period == "nan":
        return year
    if kind == "month" and len(period) == 7:
        return f"{MONTHS[int(period[5:]) - 1]} {period[:4]}"
    if kind == "date" and len(period) == 10:
        return f"{int(period[8:])} {MONTHS[int(period[5:7]) - 1]} {period[:4]}"
    if kind == "pooled" and "+" in period:
        parts = period.split("+")
        numbers = [int(part[:4]) for part in parts]
        if numbers == list(range(numbers[0], numbers[0] + len(numbers))):
            return f"{parts[0]} to {parts[-1]}"
        return ", ".join(parts[:-1]) + f" and {parts[-1]}"
    return period

def periods_of(rows):
    kinds = rows["period_kind"] if "period_kind" in rows else [""] * len(rows)
    found = rows["period"] if "period" in rows else [""] * len(rows)
    return [shown(p, k, y) for p, k, y in zip(found, kinds, rows["year"])]

data["period_shown"] = periods_of(data)
labels = dict(zip(zip(data["code"], data["year"]), data["period_shown"]))
data["label"] = data["sort_code"] + ": " + data["title"]
data["council"] = COUNCIL

# The change in words. Percentages change by points.
percentage = data["number_format"].fillna("").str.contains("%")
data["change_size"] = data["value_change"].abs() * percentage.map({True: 100, False: 1})
data["change_format"] = data["number_format"].where(~percentage, '0.0 "pts"')
data["change_way"] = data["value_change"].map(
    lambda change: "" if change != change else
    "higher than" if change > 0 else "lower than" if change < 0 else "same as"
)
data["direction"] = data["value_better"].map(
    lambda better: "" if better != better else
    "Improved" if better > 0 else "Deteriorated" if better < 0 else "No change"
)
data["direction_group"] = data["direction"].replace("", "Nothing to compare")
data["aim_text"] = data["aim"].map({
    "higher": "Higher is better", "lower": "Lower is better",
    "target": "Closer to the target is better",
}).fillna("")

# How far from the family group median, as a part of it. Above 0 is better.
way = data["aim"].map({"higher": 1, "lower": -1})
median = data["family_median"].where(data["family_median"] != 0)
data["median_gap"] = (data["value"] - median) / median.abs() * way
data["median_side"] = data["median_gap"].map(
    lambda gap: "" if gap != gap else "Better" if gap > 0 else "Worse" if gap < 0 else "Same"
)

# Quarters of however many councils had a result, because some don't supply every indicator
BANDS = ["Best quarter", "Second quarter", "Third quarter", "Lowest quarter"]
def band(rank, count):
    if rank != rank or count != count or count < 4:
        return "Not ranked"
    return BANDS[-int(-rank * 4 // count) - 1]
data["family_band"] = [
    band(*pair) for pair in zip(data["family_rank"], data["family_count"], strict=True)
]

# What each figure is worked out from, where that's published
for part in ("numerator", "denominator"):
    data[part] = data[f"scaled_{part}"]
    data[f"{part}_title"] = (
        data[f"{part}_title"].fillna("").str.replace(r"\\s*\\(£000s?\\)\\s*$", "", regex=True)
    )
data["has_parts"] = (data["numerator"].notna() & data["denominator"].notna()).map(
    {True: "yes", False: "no"}
)
ratio = data["numerator"] / data["denominator"].where(data["denominator"] != 0)
data["is_ratio"] = ((ratio - data["value"]).abs() <= data["value"].abs() * 0.01).map(
    {True: "yes", False: "no"}
)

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

# The last few results of each indicator. They aren't always a year apart.
recent = data.groupby("sort_code").tail(YEARS).groupby("sort_code")
data["history"] = data["sort_code"].map(
    recent["value"].agg(lambda numbers: ";".join(f"{number:.6g}" for number in numbers))
)
first, last = data["sort_code"].map(recent["year"].first()), data["sort_code"].map(
    recent["year"].last()
)
first_shown = data["sort_code"].map(recent["period_shown"].first())
last_shown = data["sort_code"].map(recent["period_shown"].last())
data["history_span"] = (first_shown + " to " + last_shown).where(first != last, last_shown)

def since(name):
    # Such as: Up 18% since 2016-17
    start = data["sort_code"].map(recent[name].first())
    change = (data[name] - start) / start.abs().where(start != 0)
    words = change.map(
        lambda part: "" if part != part else
        "About the same as in" if abs(part) < 0.005 else
        f"{'Up' if part > 0 else 'Down'} {abs(part):.0%} since"
    )
    return (words + " " + first_shown).where((words != "") & (data["year"] != first), "")

for name in ("value", "numerator", "denominator"):
    data[f"{name}_since"] = since(name)

everyone = load("indicator_values", price_basis=BASIS)
everyone = everyone.merge(indicators[["code", "family_grouping"]], on="code")

# Say so if other councils have newer results than yours.
newest = data["code"].map(everyone.groupby("code")["year"].max())
late = (data["is_latest"] == 1) & (data["year"] < newest)
data["year_note"] = data["period_shown"] + late.map({True: ", none since", False: ""})
data["history_span"] += late.map({True: ", none since", False: ""})

# Indicators that you have no results for at all
every = about.groupby("report_group")["code"].nunique()
yours = data.groupby("report_group")["code"].nunique()
data["group_missing"] = data["report_group"].map(every - yours).fillna(0).astype(int)

# Your family group in the same year as your latest, with the councils that have no result
members = everyone.sort_values("year").drop_duplicates(
    ["family_grouping", "local_authority"], keep="last"
)[["family_grouping", "family_group", "local_authority"]]

# Mark ranks that leave out councils with no result, now or for the previous result.
full = {
    "family": data.merge(
        members.groupby(["family_grouping", "family_group"]).size().rename("size").reset_index(),
        on=["family_grouping", "family_group"], how="left",
    )["size"].set_axis(data.index),
    "scot": everyone["local_authority"].nunique(),
}
for name, size in full.items():
    marked = (data[f"{name}_count"] < size) & data[f"{name}_rank"].notna()
    data[f"{name}_mark"] = marked.map({True: "*", False: ""})
    data[f"previous_{name}_mark"] = (
        data.groupby("sort_code")[f"{name}_mark"].shift().fillna("")
        .where(data[f"previous_{name}_rank"].notna(), "")
    )
marks = ["family_mark", "scot_mark", "previous_family_mark", "previous_scot_mark"]
data["incomplete"] = (data[marks] == "*").any(axis=1).map({True: "yes", False: "no"})
mine = data.loc[data["is_latest"] == 1, [
    "code", "year", "family_group", "theme", "section", "report_group", "position", "sort_code",
    "title", "label", "aim_text", "number_format", "family_median", "council", "year_note",
    "family_grouping", "family_count",
]]
family = mine.merge(members, on=["family_grouping", "family_group"]).merge(
    everyone[["code", "year", "local_authority", "value", "family_rank"]],
    on=["code", "year", "local_authority"], how="left",
)
family["lgbf_year"] = family["year"]
family["year"] = [labels.get(key, key[1]) for key in zip(family["code"], family["year"])]
family["family_total"] = family.groupby("code")["local_authority"].transform("count")
family = family.sort_values(["position", "sort_code", "family_rank", "local_authority"])
save(family.drop(columns=["code", "position"]), "Family comparison")

# For the condensed layout. Each theme is a block of panels of one size, in the shape that suits
# it (4 as 2 by 2). Blocks sit side by side on shelves, and each group starts a page. It looks for
# the fewest pages, then the fewest empty places, then the tallest panels that keep that plan.
from functools import lru_cache
import itertools, math

ACROSS, ROOM, HEADING, GAP, SHELF_GAP = 3, 267, 10.5, 4.0, 4.0

def shapes(count):
    found = {(wide, math.ceil(count / wide)) for wide in range(1, min(ACROSS, count) + 1)}
    # No empty line, and nothing tall and thin
    return [(wide, high) for wide, high in found if wide * high - count < wide and wide >= high - 1]

order = data.drop_duplicates("section").sort_values("position")
themes = [
    (section, group, int(data.loc[data["section"] == section, "code"].nunique()))
    for section, group in zip(order["section"], order["report_group"])
]

def shelf_height(lines, panel):
    return HEADING + lines * panel + (lines - 1) * GAP + 3

def plan(items, panel):
    # The best (pages, empty places, shelves) for one group of themes
    @lru_cache(None)
    def best(start, used):
        if start == len(items):
            return (0, 0, ())
        options = []
        for end in range(start + 1, min(start + ACROSS, len(items)) + 1):
            for chosen in itertools.product(*(shapes(n) for _, _, n in items[start:end])):
                if sum(wide for wide, _ in chosen) > ACROSS:
                    continue
                lines = max(high for _, high in chosen)
                empty = ACROSS * lines - sum(n for _, _, n in items[start:end])
                # A gap inside a theme looks odder than a free column beside it.
                empty += 2 * sum(
                    wide * high - n for (wide, high), (_, _, n) in zip(chosen, items[start:end])
                )
                tall = shelf_height(lines, panel)
                if tall > ROOM:
                    continue
                shelf = tuple(zip((name for name, _, _ in items[start:end]), chosen))
                if used and used + SHELF_GAP + tall <= ROOM:  # on the same page
                    pages, more, rest = best(end, round(used + SHELF_GAP + tall, 1))
                    options.append((pages, empty + more, ((False, shelf),) + rest))
                pages, more, rest = best(end, round(tall, 1))  # on a new page
                options.append((pages + 1, empty + more, ((True, shelf),) + rest))
        return min(options, key=lambda option: option[:2]) if options else (999, 999, ())
    return best(0, 0)

def arrange(panel):
    score, shelves = [0, 0], []
    for _, items in itertools.groupby(themes, key=lambda theme: theme[1]):
        pages, empty, found = plan(tuple(items), panel)
        score, shelves = [score[0] + pages, score[1] + empty], shelves + list(found)
    return score, shelves

panel = 55
score, shelves = arrange(panel)
for taller in [size / 2 for size in range(111, 141)]:
    if arrange(taller) == (score, shelves):
        panel = taller
page_of, shelf_of, shape = {}, {}, {}
page = shelf = 0
for new_page, parts in shelves:
    page, shelf = (page + 1, 1) if new_page else (page, shelf + 1)
    for section, size in parts:
        page_of[section], shelf_of[section], shape[section] = page, shelf, size
data["condensed_page"] = data["section"].map(page_of).map("{:02d}".format)
data["condensed_title"] = data["condensed_page"].map(
    data.drop_duplicates("section").groupby("condensed_page")["report_subgroup"].agg(" · ".join)
)
data["shelf"] = data["section"].map(shelf_of)
data["block_columns"] = data["section"].map(lambda section: shape[section][0])
data["block_rows"] = data["section"].map(lambda section: shape[section][1])
data["panel_height"] = panel
data["theme_note"] = data["section"].map(NOTES).fillna("")

# The overview tables, in order, over 3 pages of 2 columns. It picks the breaks that leave the
# most room for every row, and the rows all get that same room.
LINE, HEADER, GROUP_HEADING, TABLE_GAP, ROOM, PAGES = 2.95, 9.3, 9.2, 3.2, 261, 3
NARROW = dict.fromkeys(".,-'() il", 0.33) | {"%": 0.9, "m": 0.95, "w": 0.85}

def text_width(text):
    return sum(NARROW.get(letter, 0.6) for letter in text)

tables = []
latest_rows = data[data["is_latest"] == 1].sort_values(["position", "sort_code"])
for section, rows in latest_rows.groupby("section", sort=False):
    lines = [math.ceil(text_width(label) / 33) for label in rows["label"]]
    tables.append({"section": section, "group": rows["report_group"].iloc[0],
                   "rows": len(lines), "height": sum(lines) * LINE + HEADER})

def room(part):
    used = sum(table["height"] for table in part) + TABLE_GAP * (len(part) - 1)
    used += (GROUP_HEADING + TABLE_GAP) * sum(
        1 for n, table in enumerate(part) if n == 0 or table["group"] != part[n - 1]["group"]
    )
    rows = sum(table["rows"] for table in part)
    return (ROOM - used - rows * 0.15) / (2 * rows)  # above and below each row

found = (-999, [0, *range(1, PAGES * 2), len(tables)])
if len(tables) >= PAGES * 2:
    for cuts in itertools.combinations(range(1, len(tables)), PAGES * 2 - 1):
        edges = [0, *cuts, len(tables)]
        padding = min(room(tables[a:b]) for a, b in zip(edges, edges[1:]))
        if padding > found[0]:
            found = (padding, edges)
padding, edges = found
place = {}
for part, (a, b) in enumerate(zip(edges, edges[1:])):
    for n, table in enumerate(tables[a:b]):
        before = tables[a + n - 1]["group"] if a + n else None
        heading = "new" if table["group"] != before else "continued" if n == 0 else "no"
        place[table["section"]] = (f"Overview {part // 2 + 1}", part % 2 + 1, heading)
for n, column in enumerate(("overview_page", "overview_side", "overview_heading")):
    data[column] = data["section"].map(lambda section: place.get(section, ("", 0, ""))[n])
data["overview_padding"] = round(max(min(padding, 4), 0.5), 2)

# The lowest and highest result in the family group each year, and which indicators are costs
spread = everyone.groupby(["code", "year", "family_group"])["value"].agg(
    family_low="min", family_high="max"
).reset_index()
data = data.merge(spread, on=["code", "year", "family_group"], how="left")
data["is_cost"] = data["number_format"].fillna("").str.startswith("£").map(
    {True: "yes", False: "no"}
)
CONDENSED_COLUMNS = [
    "condensed_page", "condensed_title", "shelf", "block_columns", "block_rows", "panel_height",
    "theme_note", "overview_page", "overview_side", "overview_heading", "overview_padding",
    "family_low", "family_high", "is_cost",
]

# Show the true periods (the column is labelled Period in the designs).
data["lgbf_year"] = data["year"]
data["year"] = data["period_shown"]
data["previous_year"] = [
    labels.get((code, year), year) if isinstance(year, str) and year else year
    for code, year in zip(data["code"], data["previous_year"])
]
data["dashed_years"] = [
    ";".join(labels.get((code, part.strip()), part.strip()) for part in str(dashed).split(";"))
    if isinstance(dashed, str) and dashed else dashed
    for code, dashed in zip(data["code"], data["dashed_years"])
]
data = data[[
    "overview", "theme", "theme_name", "page_title", "note", "layout", "side",
    "section", "report_group", "report_subgroup", "sort_code", "title", "year", "lgbf_year",
    "value",
    "family_median", "previous_value", "value_change", "value_better",
    "family_rank", "previous_family_rank", "family_rank_gain",
    "scot_rank", "previous_scot_rank", "scot_rank_gain",
    "number_format", "axis_min", "axis_max", "dashed_years", "other_grouping", "is_latest",
    "council", "label", "aim_text", "previous_year", "change_size", "change_format",
    "change_way", "direction", "direction_group", "year_note", "group_missing",
    "median_gap", "median_side", "family_band", "family_count", "scot_count",
    "history", "history_span", "value_since",
    *marks, "incomplete",
    "has_parts", "is_ratio", "numerator", "numerator_title", "numerator_format",
    "numerator_since", "denominator", "denominator_title", "denominator_format",
    "denominator_since", *CONDENSED_COLUMNS,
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


def card(width: float = 72, height: float = 30) -> dict:
    border = {"border": "#d3d3d3", "border_width": 0.3, "radius": 1.3, "shadow": True}
    return box("text", 0, 0, width, height, text="", background="#ffffff", **border)


def data_card(latest: str) -> dict:
    value = "{{ row.value|number(row.number_format) }}"
    change = (
        "{% if row.change_way %}{{ trend(row.value_change, row.value_better, caption=false) }}\n"
        "{% if row.direction %}<b>{{ row.direction }}</b> · {% endif %}"
        "{% if row.value_change %}{{ row.change_size|number(row.change_format) }} {% endif %}"
        "{{ row.change_way }} <span>{{ row.previous_year }}</span>{% endif %}"
    )
    return body(
        card(),
        box("text", 2.5, 1.4, 67, 12.2, text="{{ row.label }}", size=7, weight=700,
            css="line-height: 1.2; text-wrap: balance;"),
        box("html", 2.5, 13.5, 52, 7.8, size=17, weight=600, valign="middle",
            text=f"{value} <small>{{{{ row.year_note }}}}</small>",
            css="line-height: 1; white-space: nowrap;\n"
            f"small {{ font-size: .42em; font-weight: 400; color: {MUTED}; }}"),
        box("html", 2.5, 21.6, 54, 7, size=6.8, valign="middle", text=change,
            css="line-height: 1.15;\nspan { white-space: nowrap; }\n"
            ".arrow { width: 1.5em; height: 1em; }"),
        box("badge", 56, 13.2, 13, 11.2, value="family_rank"),
        box("text", 56, 24.9, 13, 4, size=6.5, color=MUTED, align="center", valign="middle",
            text="{% if row.family_rank %}of {{ row.family_count }}{% endif %}"),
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


SOME_MARKED = "'*' in rows|map(attribute='family_mark')|list + rows|map(attribute='scot_mark')|list"


def title(width: float, text: str = "{{ row.label }}", under: str = "") -> list[dict]:
    """The name at the top of a snippet, with a quieter line below it."""
    return [
        card(width, 0),  # its height is set below
        box("text", 4, 3, width - 8, 9.5, text=text, size=9.5, weight=700, valign="middle",
            css="line-height: 1.15;"),
        *([box("text", 4, 12.5, width - 8, 5, text=under, size=8, color=MUTED)] if under else []),
    ]  # fmt: skip


def snippet(height: float, parts: list[dict], *elements, sample: dict) -> dict:
    parts[0]["h"] = height
    return body(*parts, *elements, sample=sample)


PLAIN = f"""th, td {{ border-bottom: .2mm solid #e2e2e2; }}
thead tr th {{ background: none; color: {MUTED}; font-weight: 600; border-color: #999; \
vertical-align: bottom; }}"""


def ranks_card(trends: str) -> dict:
    """Like the chart and table card, with both ranks and the latest year picked out."""
    series = [
        {"column": "value", "label": "{{ row.council }}", "color": PURPLE},
        {"column": "family_median", "label": "Family group median", "color": GREEN},
    ]
    columns = [
        {"text": "{{ row.year }}", "label": "Period"},
        {"text": "{{ row.value|number(row.number_format) }}", "label": "Value",
         "change": "value_change", "better": "value_better"},
        {"text": "{{ row.family_rank }}{{ row.family_mark }}", "label": "Family rank"},
        {"text": "{{ row.scot_rank }}{{ row.scot_mark }}", "label": "Scotland rank"},
    ]  # fmt: skip
    return snippet(
        125,
        title(195, under="{{ row.aim_text }}"
              f"{{% if {SOME_MARKED} %}} · * some councils had no result{{% endif %}}"),
        box("chart", 3, 19, 122, 103, kind="area", across="year", series=series, ends=True,
            low="@axis_min", high="@axis_max", format="@number_format", dashed="@dashed_years"),
        box("table", 128, 19, 63, 103, columns=columns, size=7, stripes=False,
            css=PLAIN + "\ntable { height: 100%; }\nth, td { padding: .2em; }\n"
            "td { white-space: nowrap; }\n"
            "tbody tr:last-child { background: #f3eef7; font-weight: 700; }"),
        sample=read(trends) | {"limit": 10},
    )  # fmt: skip


def scorecard(latest: str) -> dict:
    columns = [
        {"text": "{{ row.sort_code }}", "label": "", "align": "left", "width": 8},
        {"text": "{{ row.title }}", "label": "Indicator", "align": "left", "width": 28},
        {"text": "{{ row.history_span }}", "label": "Recent results", "spark": "history",
         "width": 16},
        {"text": "{{ row.value|number(row.number_format) }}", "label": "Latest", "width": 11},
        {"text": "{{ row.change_size|number(row.change_format) }}", "label": "Since previous",
         "change": "value_change", "better": "value_better", "width": 11},
        {"text": "{{ row.family_median|number(row.number_format) }}", "label": "Family median"},
        {"text": "{{ row.median_side }}", "label": "Than median"},
        {"text": "{% if row.family_rank %}{{ row.family_rank }} of {{ row.family_count }}"
         "{% endif %}", "label": "Family rank"},
        {"text": "{% if row.scot_rank %}{{ row.scot_rank }} of {{ row.scot_count }}{% endif %}",
         "label": "Scotland rank"},
    ]  # fmt: skip
    return body(
        card(250, 130),
        box("table", 4, 3, 242, 124, columns=columns, size=8, stripes=False,
            css=PLAIN + "\ntd { line-height: 1.2; }\ntd:first-child { font-weight: 700; "
            "white-space: nowrap; }\n"
            f"td:nth-child(3) {{ font-size: .75em; color: {MUTED}; }}\n"
            "td:nth-child(4) { font-size: 1.2em; font-weight: 700; }\n"
            "td:nth-child(n + 4) { white-space: nowrap; }"),
        sample=read(latest, report_group="Environment") | {"limit": 10},
    )  # fmt: skip


def family_ranking(family: str) -> dict:
    return snippet(
        95,
        title(112, under="Family group, best first · {{ row.year }} · "
              "{{ row.family_count }} of {{ row.family_total }} have a result"),
        box("chart", 4, 19, 104, 73, kind="across", across="local_authority",
            series=[{"column": "value", "label": "Value", "color": "#bdb7c4"}],
            rank="family_rank", line="family_median", format="@number_format",
            mark="{{ row.council }}", mark_color=PURPLE),
        sample=read(family, sort_code="ENV 06"),
    )  # fmt: skip


def rank_history(trends: str) -> dict:
    parts = []
    for left, name, words in ((4, "family", "In the family group"), (101, "scot", "In Scotland")):
        rank, count = f"{name}_rank", f"{name}_count"
        parts += [
            box("text", left, 18.5, 90, 5, size=8, weight=600,
                text=f"{words} (latest: {{{{ last.{rank} }}}} of {{{{ last.{count} }}}})"),
            box("chart", left, 24.5, 90, 45, kind="rank", across="year", high=f"@{count}",
                series=[{"column": rank, "label": "Rank", "color": PURPLE}]),
        ]  # fmt: skip
    return snippet(
        72,
        title(
            195,
            under="Rank over time, 1 is best. Green: the best quarter. "
            "Grey: fewer councils had a result.",
        ),
        *parts,
        sample=read(trends, sort_code="ENV 06"),
    )


def behind_it(trends: str) -> dict:
    parts = []
    for left, name, words in (
        (4, "value", "Result"),
        (71, "numerator", "{{ last.numerator_title }}"),
        (138, "denominator", "{{ last.denominator_title }}"),
    ):
        pattern = "number_format" if name == "value" else f"{name}_format"
        parts += [
            box("text", left, 18.5, 53, 8, text=words, size=7.5, valign="bottom",
                css="line-height: 1.1;"),
            box("text", left, 27, 53, 7, text=f"{{{{ last.{name}|number(last.{pattern}) }}}}",
                size=14, weight=600, valign="middle", css="line-height: 1;"),
            box("text", left, 34.5, 53, 4.5, text=f"{{{{ last.{name}_since }}}}", size=7,
                color=MUTED),
            box("chart", left, 40, 53, 23, kind="small", across="year", low="0",
                series=[{"column": name, "label": name, "color": PURPLE}]),
        ]  # fmt: skip
    for left, sign in ((59, "="), (126, "÷")):
        text = f"{{% if last.is_ratio == 'yes' %}}{sign}{{% endif %}}"
        parts.append(box("text", left, 27, 10, 7, text=text, size=16, color=MUTED, align="center",
                         valign="middle", css="line-height: 1;"))  # fmt: skip
    return snippet(
        66,
        title(195, under="What is behind the change"),
        *parts,
        sample=read(trends, sort_code="CHN 01"),
    )


def at_a_glance(latest: str) -> dict:
    changes = [
        ("Improved", "#2f8f2f"),
        ("No change", "#bdbdbd"),
        ("Deteriorated", "#d02a2a"),
        ("Nothing to compare", "#e6e6e6"),
    ]
    bands = [("Best quarter", "#4a1b68"), ("Second quarter", "#8456a5"),
             ("Third quarter", "#bfa3d1"), ("Lowest quarter", "#e4d8ec"),
             ("Not ranked", "#e6e6e6")]  # fmt: skip

    def split(top, words, column, parts):
        series = [{"column": column, "label": name, "color": color} for name, color in parts]
        return [
            box("text", 4, top, 104, 5, text=words, size=8, weight=600),
            box("chart", 4, top + 5.5, 104, 14.5, kind="share", series=series),
        ]

    return snippet(
        63,
        title(112, "{{ row.report_group }} at a glance",
              "{{ rows|length }} indicators, latest result of each"
              "{% if row.group_missing %} ({{ row.group_missing }} more have none){% endif %}"),
        *split(19, "Since the previous result", "direction_group", changes),
        *split(41, "Place in the family group", "family_band", bands),
        sample=read(latest, report_group="Environment"),
    )  # fmt: skip


def median_distance(latest: str) -> dict:
    return snippet(
        130,
        title(195, "{{ row.report_group }}: distance from the family group median",
              "Difference between the latest result and the median, as a % of the median"),
        box("chart", 4, 19, 187, 108, kind="across", across="label", signs=True, format="0%",
            series=[{"column": "median_gap", "label": "Gap", "color": PURPLE}]),
        sample=read(latest, report_group="Environment"),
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
        {"text": "{{ row.family_rank }}{{ row.family_mark }}", "label": "Rank (FG)",
         "change": "family_rank_gain", "better": "family_rank_gain"},
        {"text": "{{ row.previous_family_rank }}{{ row.previous_family_mark }}",
         "label": "Previous rank (FG)"},
        {"text": "{{ row.scot_rank }}{{ row.scot_mark }}", "label": "Rank (Scotland)",
         "change": "scot_rank_gain", "better": "scot_rank_gain"},
        {"text": "{{ row.previous_scot_rank }}{{ row.previous_scot_mark }}",
         "label": "Previous rank (Scotland)"},
    ]  # fmt: skip
    return {"columns": columns, "header": BLUE, "below": True, "css": CLOSE}


def missing_note(data: dict) -> dict:
    """Under the overview tables, if any of their ranks are marked."""
    return box("html", 12, 285.2, 396, 4.2, data, size=8, color=MUTED, valign="middle", text=(
        "{% if 'yes' in rows|map(attribute='incomplete')|list %}* Some councils had no result, so "
        "this rank is out of fewer. A change in rank can be partly because of that.{% endif %}"
    ))  # fmt: skip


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
"""

MARK_ROW = """  <tr><td>4*</td>
    <td>Some councils had no result, so this rank is out of fewer councils than usual. An arrow
    beside it can be partly because of that.</td></tr>
"""
SYMBOLS_END = """  </tbody>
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
        box("html", 168, 90, 242, 192, example, size=13, css=cells,
            text=SYMBOLS + MARK_ROW + SYMBOLS_END),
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


# The condensed layout: an overview, then each theme as a block of panels that are all one size.
PANEL = (123.33, 55)
CHANGE = (
    "{% if last.change_way %}{{ trend(last.value_change, last.value_better, caption=false) }} "
    "{% if last.direction %}<b>{{ last.direction }}</b><br>{% endif %}"
    "{% if last.value_change %}{{ last.change_size|number(last.change_format) }} {% endif %}"
    "{{ last.change_way }} <span class=y>{{ last.previous_year }}</span>{% endif %}"
)
# Costs are columns, everything else is lines. Both show the family group's range in grey.
PANEL_CHART = (
    f'{{% set lines = [("value", row.council, "{PURPLE}"), '
    f'("family_median", "Family group median", "{GREEN}")] %}}'
    '{% set size = dict(x="year", low=last.axis_min, high=last.axis_max, '
    "format=last.number_format, dashed=last.dashed_years, legend=false, ends=true, "
    'band="family_low;family_high", width=74, height=(row.panel_height|float) - 21) %}'
    '{% if row.is_cost == "yes" %}{{ chart(rows, lines, kind="columns", **size) }}'
    '{% else %}{{ chart(rows, lines, kind="line", **size) }}{% endif %}'
)
PANEL_TABLE = f"""th, td {{ height: 3.55mm; padding: 0 .25em; white-space: nowrap; \
border-bottom: .15mm solid #e6e6e6; }}
thead tr th {{ background: none; color: {MUTED}; font-weight: 600; border-color: #999; }}
tbody tr:last-child td {{ font-weight: 700; background: #f1ebf6; }}"""


def indicator_panel(trends: str) -> dict:
    columns = [
        {"text": "{{ row.year }}", "label": "Period"},
        {"text": "{{ row.value|number(row.number_format) }}", "label": "Value"},
        {"text": "{% if row.family_rank %}{{ row.family_rank }} of {{ row.family_count }}"
                 "{% endif %}", "label": "Family"},
        {"text": "{% if row.scot_rank %}{{ row.scot_rank }} of {{ row.scot_count }}{% endif %}",
         "label": "Scotland"},
    ]  # fmt: skip
    width, height = PANEL
    return body(
        box("text", 0, 0, width, height, text="", background="#ffffff", border="#dcdcdc",
            border_width=0.25, radius=1.2),
        box("html", 4.5, 1.6, 114, 7.6, size=7.8, weight=700, valign="middle",
            css=f"line-height: 1.12; text-wrap: balance; b {{ color: {PURPLE}; }}",
            text="<b>{{ row.sort_code }}</b>&ensp;{{ row.title }}"),
        box("html", 4.5, 9, 37, 9, size=16, weight=600, valign="middle",
            css=f"line-height: 1; white-space: nowrap; small {{ font-size: .42em; "
            f"font-weight: 400; color: {MUTED}; }}",
            text="{{ last.value|number(last.number_format) }} <small>{{ last.year_note }}</small>"),
        box("html", 40, 9, 30, 9, size=6.4, valign="middle", text=CHANGE,
            css="line-height: 1.2; padding-left: 5mm; .y { white-space: nowrap; }\n"
            ".arrow { width: 4mm; height: 2.6mm; margin-left: -5mm; }"),
        box("html", 69, 9.2, 9.5, 9, text="{{ badge(last.family_rank) }}"),
        box("html", 3, 19.5, 74, 33.5, css="svg { overflow: visible; }", text=PANEL_CHART),
        box("table", 77, 9.6, 43.5, 43.5, columns=columns, size=6.4, stripes=False,
            css=PANEL_TABLE),
        sample=read(trends, sort_code="CHN 02"),
    )  # fmt: skip


THEME_KEY = (
    f'<p><i style="background: {PURPLE}"></i>{{{{ vars.council }}}} '
    f'<i style="background: {GREEN}"></i>Family group median '
    '<i class="range"></i>Family group range, lowest to highest '
    "<span>Rank is in the family group · 1 is best</span></p>"
)
THEME_BLOCKS = """{% for shelf in rows|groups("shelf") %}<div class="shelf">\
{% for part in shelf|groups("section") %}\
{% set wide, high, tall = part[0].block_columns|int, part[0].block_rows|int, \
part[0].panel_height|float %}
<section style="grid-column: span {{ wide }}"><h2>{{ part[0].report_subgroup }}\
{% if part[0].theme_note %} <small>{{ part[0].theme_note }}</small>{% endif %}</h2>
{{ repeat(PANEL, part, by="sort_code", columns=wide, gap=10, lines=high, \
width=123.33 * wide + 10 * (wide - 1), height=high * tall + (high - 1) * 4) }}</section>\
{% endfor %}</div>{% endfor %}"""
THEME_CSS = f""".shelf {{ display: grid; grid-template-columns: repeat(3, 129.33mm); \
column-gap: 4mm; align-items: start; margin-bottom: 4mm; }}
section {{ padding: 0 3mm 3mm; background: #edf1f6; border-radius: 1.2mm; }}
h2 {{ display: flex; align-items: center; gap: 3mm; height: 7.5mm; margin: 0 -3mm 3mm; \
padding: 0 3mm; border-radius: 1.2mm 1.2mm 0 0; background: {BLUE}; color: #fff; \
font-size: 11.5pt; font-weight: 600; white-space: nowrap; overflow: hidden; }}
h2 small {{ color: #d5deea; font-size: 7.5pt; font-weight: 400; overflow: hidden; \
text-overflow: ellipsis; }}
.repeat {{ justify-content: start !important; row-gap: 4mm !important; }}"""


def condensed_theme_page(latest: str, trends: str, panel: str) -> dict:
    blocks = THEME_BLOCKS.replace("PANEL", json.dumps(panel))
    key_css = "i { display: inline-block; width: 6mm; height: 1.2mm; margin: 0 1.5mm 0 4mm; "
    key_css += "vertical-align: middle; }\ni.range { height: 3mm; background: #e4e4e4; }\n"
    key_css += f"span {{ margin-left: 5mm; color: {MUTED}; }}"
    return body(
        box("html", 190, 6.5, 218, 10, text=THEME_KEY, size=8.5, align="right", valign="middle",
            css=key_css),
        box("html", 12, 20, 396, 268, read(trends, condensed_page="{{ each }}"), text=blocks,
            css=THEME_CSS),
        repeat={"data": read(latest), "column": "condensed_page"},
        heading="{{ row.report_group }}",
        title="{{ row.report_group }}",
    )  # fmt: skip


OVERVIEW_ROW = """{% for row in ROWS %}<tr><td><b>{{ row.sort_code }}</b> {{ row.title }}</td>\
<td>{{ row.year }}</td>
<td class="v">{{ row.value|number(row.number_format) }} \
{{ trend(row.value_change, row.value_better, caption=false) }}</td>\
<td class="p">{{ row.previous_value|number(row.number_format) }}</td>
<td class="v">{{ row.family_rank }}{{ row.family_mark }} \
{{ trend(row.family_rank_gain, row.family_rank_gain, caption=false) }}</td>\
<td class="p">{{ row.previous_family_rank }}{{ row.previous_family_mark }}</td>
<td class="v">{{ row.scot_rank }}{{ row.scot_mark }} \
{{ trend(row.scot_rank_gain, row.scot_rank_gain, caption=false) }}</td>\
<td class="p">{{ row.previous_scot_rank }}{{ row.previous_scot_mark }}</td></tr>
{% endfor %}"""
OVERVIEW_HEAD = """<thead><tr><th>NAME</th><th>Period</th><th>Value</th>\
<th>Previous value</th><th>Family rank</th><th>Previous family rank</th>\
<th>Scotland rank</th><th>Previous Scotland rank</th></tr></thead>"""
OVERVIEW_COLUMNS = (
    '<colgroup><col><col style="width: 14.5mm"><col style="width: 20mm">'
    '<col style="width: 16mm"><col style="width: 13mm"><col style="width: 15mm">'
    '<col style="width: 14mm"><col style="width: 16mm"></colgroup>'
)
OVERVIEW_TABLES = (
    '<div class="two">{% for side in rows|groups("overview_side") %}<div class="column">\n'
    '{% for part in side|groups("section") %}{% if part[0].overview_heading != "no" %}'
    "<h2>{{ icon(part[0].report_group) }}{{ part[0].report_group }}"
    '{% if part[0].overview_heading == "continued" %} <small>continued</small>{% endif %}</h2>'
    '{% endif %}\n<table style="--pad: {{ part[0].overview_padding }}mm">\n'
    + OVERVIEW_COLUMNS
    + OVERVIEW_HEAD.replace("NAME", "{{ part[0].report_subgroup }}")
    + "<tbody>\n"
    + OVERVIEW_ROW.replace("ROWS", "part")
    + "</tbody></table>{% endfor %}</div>{% endfor %}</div>"
)
OVERVIEW_CSS = f""".two {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10mm; \
height: 100%; }}
.column {{ display: flex; flex-direction: column; gap: 3.2mm; }}
h2 {{ flex: none; margin: 1.5mm 0 -1.4mm; color: {PURPLE}; font-size: 15pt; \
font-weight: 300; }}
h2:first-child {{ margin-top: 0; }}
h2 small {{ font-size: .6em; color: {MUTED}; }}
h2 .icon {{ width: 6.5mm; height: 6.5mm; vertical-align: -1.3mm; margin-right: 2mm; }}
table {{ table-layout: fixed; line-height: 1.12; border: .25mm solid {BLUE}; \
border-radius: 1mm; border-collapse: separate; border-spacing: 0; overflow: hidden; }}
th, td {{ padding: .5mm 1.2mm; text-align: center; }}
td {{ padding-top: var(--pad); padding-bottom: var(--pad); white-space: nowrap; \
border-top: .15mm solid #e2e2e2; }}
td:first-child, th:first-child {{ text-align: left; white-space: normal; padding-left: 2.5mm; \
padding-right: 2mm; }}
td:last-child, th:last-child {{ padding-right: 2mm; }}
thead tr {{ height: 9mm; }}
thead th {{ background: {BLUE}; color: #fff; font-weight: 400; font-size: .86em; \
line-height: 1.05; vertical-align: middle; }}
thead th:first-child {{ font-size: 1.12em; font-weight: 600; }}
tbody tr:first-child td {{ border-top: 0; }}
.v {{ font-weight: 700; }}
.p {{ color: {MUTED}; }}
td b {{ color: {BLUE}; }}
.arrow {{ width: 3.2mm; height: 2.2mm; }}"""


def condensed_overview(latest: str) -> dict:
    each = read(latest, overview_page="{{ each }}")
    return body(
        box("html", 12, 20, 396, 262.5, each, text=OVERVIEW_TABLES, size=7.6, css=OVERVIEW_CSS),
        missing_note(each),
        repeat={"data": read(latest), "column": "overview_page"},
        heading="Opening",
    )


def condensed_every_page() -> dict:
    design = every_page()
    design["elements"][0] |= {
        "type": "html",
        "text": "{% if icon(page_title) %}<i>{{ icon(page_title) }}</i>{% endif %}{{ page_title }}",
        "css": "display: flex; align-items: center; gap: 3mm;\n"
        f"i {{ display: flex; width: 11mm; height: 11mm; border-radius: 50%; "
        f"background: {PURPLE}; color: #fff; padding: 2mm; }}\ni .icon {{ width: 100%; "
        "height: 100%; }",
    }
    return design


def contents_icons() -> str:
    """Icons before the group headings in the contents, in the usual order of the groups."""
    rules = []
    for number, name in enumerate(THEMES, 1):
        picture = urllib.parse.quote(theme_icon_svg(name, "#ffffff", 2, standalone=True))
        rules.append(
            f'h2:nth-of-type({number})::before {{ content: ""; display: inline-block; '
            "width: 1.15em; height: 1.15em; margin-right: 2mm; vertical-align: -.22em; "
            f'background: url("data:image/svg+xml,{picture}") center / contain no-repeat; }}'
        )
    return "\n".join(rules)


def condensed_introduction() -> dict:
    words, councils = introduction()["elements"]
    words |= {"x": 150, "y": 26, "w": 150, "h": 258}
    words["style"]["size"] = 12
    councils |= {"x": 306, "y": 24, "w": 104, "h": 170}
    spacing = "h2 { margin: 4.5mm 0 .6mm; padding: .5mm 2.5mm; font-size: 1.1em; }\n"
    spacing += "h2:first-child { margin-top: 0; }\np { padding: 1.5mm 0; }"
    listing = box("contents", 12, 24, 126, 262, size=13.5, header=PURPLE, columns=1,
                  stacked=False, css=contents_icons() + "\n" + spacing)  # fmt: skip
    return body(listing, words, councils, title="Contents and introduction")


PANEL_NOTE = """<p>Each indicator has a panel like this, all the same size.</p>
<p><b>Top:</b> the latest result, its change since the previous one and the family group
rank.</p>
<p><b>Chart:</b> columns for costs and lines for everything else, with the family group median
in green and its range in grey.</p>
<p><b>Table:</b> the recent results, with the ranks in the family group and in Scotland.</p>"""


def condensed_about(latest: str, trends: str, panel_id: int) -> dict:
    design = about(latest, 0, overview_table())
    kept = []
    for item in design["elements"]:
        if item["type"] == "snippet":
            item |= {"snippet": panel_id, "x": 170, "y": 47, "w": PANEL[0], "h": PANEL[1]}
            item["data"] = read(trends, sort_code="CHN 10")
        elif item["type"] == "html" and "Explanation" in item["text"]:
            item |= {"y": 108, "h": 176}
            item["style"]["size"] = 11.5
            item["css"] = item["css"].replace("height: 19mm", "height: 15mm")
        elif item["type"] == "table":
            continue
        kept.append(item)
    example = (
        "<table>"
        + OVERVIEW_HEAD.replace("NAME", "Indicator")
        + "<tbody>\n"
        + OVERVIEW_ROW.replace("ROWS", "rows")
        + "</tbody></table>"
    )
    example_css = OVERVIEW_CSS.replace("var(--pad)", "1.4mm") + (
        "\ntable { table-layout: auto; }\nth, td { padding-left: .8mm; padding-right: .8mm; }"
    )
    kept += [
        box("html", 305, 49, 103, 52, size=10.5, text=PANEL_NOTE,
            css=f"line-height: 1.4; p {{ margin-bottom: 2mm; }} b {{ color: {PURPLE}; }}"),
        box("text", 12, 196, 146, 8, text="How each indicator appears in the overview tables:",
            size=12),
        box("html", 12, 206, 146, 24, read(latest, sort_code="CHN 10"), text=example, size=7,
            css=example_css),
    ]  # fmt: skip
    return clean_body(design | {"elements": kept})


def free_name(taken, name: str) -> str:
    """The name, with a number if it's already used."""
    taken, wanted, number = set(taken), name, 1
    while name in taken:
        number += 1
        name = f"{wanted[:94]} {number}"
    return name


# What 0.3.0 and 0.9.1 made, to replace it only if nobody has changed it
OLD_DATA = {
    "58a86b1bc0474f6af561c52ae7986042e157c33a24d18c60d0ea8f8d688432ac",
    "bd31f7b7dae076dd9bf8683ed7f6fa6bb20d321c7cb671e6fe9fcf6de3693977",
}
OLD_DATA_CARD = "abac3fb1b2cf31c9bcfe09444517cc12757025b3b353267973d34522bdac344e"


def fingerprint(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def is_old_data_card(design: Design) -> bool:
    shape = [
        [*(item.get(name) for name in ("type", "x", "y", "w", "h")), item.get("text", "")]
        for item in design.body.get("elements", [])
    ]
    unchanged = not design.use_code and design.size == (72, 30)
    return unchanged and fingerprint(json.dumps(shape)) == OLD_DATA_CARD


OUTPUTS = ["Latest", "Trends", "Family comparison", "Family groups"]


def ready_flow(council: str, basis: str = "real", years: int = 10, notes=None) -> dict:
    """The flow behind the ready-made report: its data block and a Save block for each table."""
    if notes is None:
        notes = NOTES | (STIRLING_NOTES if council == "Stirling" else {})
    data = blank("report_data", "b1", 40, 160)
    data["settings"] = {
        "council": council,
        "basis": basis,
        "years": years,
        "notes": [{"theme": theme, "note": note} for theme, note in notes.items()],
    }
    blocks, lines = [data], []
    for number, name in enumerate(OUTPUTS, 2):
        save = blank("save", f"b{number}", 420, 40 + (number - 2) * 110)
        save["settings"] = {"name": name, "descriptions": {}}
        blocks.append(save)
        lines.append({"from": "b1", "port": name, "to": save["id"], "input": 0})
    return {"version": 1, "blocks": blocks, "lines": lines}


def ready_settings(notebook: Notebook):
    """The council, basis, years and notes of a ready-made report notebook nobody has changed
    in any other way, or None."""
    code = [cell.get("source", "") for cell in notebook.cells if cell.get("kind") == "code"]
    if len(code) != 4 or code[3] != FAMILIES:
        return None
    if code[2] != DATA and fingerprint(code[2]) not in OLD_DATA:
        return None
    try:
        settings, layout = ast.parse(code[0]), ast.parse(code[1])
    except SyntaxError:
        return None
    found = {}
    for node in settings.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", "")
            if name in ("COUNCIL", "BASIS", "YEARS"):
                if not isinstance(node.value, ast.Constant):
                    return None
                found[name] = node.value.value
                node.value = ast.Constant(value=None)
    expected = ast.parse(SETTINGS.replace("{council!r}", "None"))
    for node in expected.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") in found:
            node.value = ast.Constant(value=None)
    if ast.dump(settings) != ast.dump(expected):
        return None
    notes = None
    for node in layout.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "NOTES":
            try:
                notes = ast.literal_eval(node.value)
            except ValueError:
                return None
            node.value = ast.Dict(keys=[], values=[])
    if ast.dump(layout) != ast.dump(ast.parse(LAYOUT.replace("{notes}", "{}"))):
        return None
    council, basis, years = found.get("COUNCIL"), found.get("BASIS"), found.get("YEARS")
    if not isinstance(notes, dict) or not all(
        isinstance(item, str) for pair in notes.items() for item in pair
    ):
        return None
    if not isinstance(council, str) or basis not in ("real", "cash"):
        return None
    if not isinstance(years, int) or isinstance(years, bool) or not 1 <= years <= 50:
        return None
    return {"council": council, "basis": basis, "years": years, "notes": notes}


def update_notebooks(owner) -> None:
    """Turn untouched ready-made report notebooks into flows. Their datasets keep their names."""
    for notebook in Notebook.objects.filter(owner=owner, flow__isnull=True):
        found = ready_settings(notebook)
        if found:
            notebook.flow = ready_flow(**found)
            notebook.save()
            queue_notebook(notebook)


def is_ready(notebook: Notebook) -> bool:
    """Whether a flow makes the ready-made report's datasets under their usual names."""
    if not notebook.flow:
        return False
    blocks = {block["id"]: block for block in notebook.flow.get("blocks", [])}
    saved = {
        line["port"]
        for line in notebook.flow.get("lines", [])
        if blocks.get(line["from"], {}).get("kind") == "report_data"
        and blocks.get(line["to"], {}).get("kind") == "save"
        and blocks[line["to"]]["settings"].get("name") == line["port"]
    }
    return saved >= set(OUTPUTS)


def has_data(notebook: Notebook) -> bool:
    return is_ready(notebook)


def mark_missing(owner) -> None:
    """Add the marks for missing results to ready-made reports from 0.3.0."""
    marks = {
        f"{{{{ row.{before}{name}_rank }}}}": f"{{{{ row.{before}{name}_mark }}}}"
        for before in ("", "previous_")
        for name in ("family", "scot")
    }
    ready = [
        f"{notebook.name} / Latest"
        for notebook in Notebook.objects.filter(owner=owner)
        if has_data(notebook)
    ]
    for design in Design.objects.filter(owner=owner, kind=Design.Kind.PAGE):
        body, changed = clean_body(design.body), False
        for item in list(body["elements"]):
            if not item["data"] or item["data"]["source"] not in ready:
                continue
            if item["type"] == "html" and item["text"] == SYMBOLS + SYMBOLS_END:
                item["text"], changed = SYMBOLS + MARK_ROW + SYMBOLS_END, True
            for column in item["columns"] if item["type"] == "table" else ():
                if mark := marks.get(column["text"]):
                    column["text"], changed = column["text"] + mark, True
                    if item["split"] and not any(
                        other["type"] == "html" and "'incomplete'" in other["text"]
                        for other in body["elements"]
                    ):
                        body["elements"].append(missing_note(item["data"]))
        if changed:
            design.body, design.version = clean_body(body), design.version + 1
            design.save()


def has_notebook(owner) -> bool:
    """Whether there's a flow the ready-made snippets can use, now or once it's updated."""
    return any(
        is_ready(notebook) or (notebook.flow is None and ready_settings(notebook))
        for notebook in Notebook.objects.filter(owner=owner, name__startswith=NOTEBOOK)
    )


def data_notebook(owner, council: str) -> Notebook:
    """The ready-made flow for this council, made if there isn't one."""
    wanted = ready_flow(council)
    notebook = Notebook.objects.filter(owner=owner, name__startswith=NOTEBOOK, flow=wanted).first()
    if notebook is None:
        taken = Notebook.objects.filter(owner=owner).values_list("name", flat=True)
        notebook = Notebook.objects.create(
            owner=owner, name=free_name(taken, NOTEBOOK), flow=wanted
        )
        queue_notebook(notebook)
    return notebook


def add_snippets(owner, notebook: Notebook) -> dict[str, Design]:
    """Every ready-made snippet by name, making those that aren't there yet."""
    latest, trends, family = (
        f"{notebook.name} / {name}" for name in ("Latest", "Trends", "Family comparison")
    )
    used = Design.objects.filter(owner=owner, kind=Design.Kind.SNIPPET)
    # Other notebooks like this one, if changed by hand, don't have what the new card needs.
    others = Notebook.objects.filter(owner=owner, name__startswith=NOTEBOOK)
    can_replace = all(has_data(item) for item in others)
    result = {}
    for name, size, design in (
        ("Data card", (72, 30), data_card(latest)),
        ("Chart and table card", (195, 125), chart_card(trends)),
        ("Chart and ranks card", (195, 125), ranks_card(trends)),
        ("Scorecard", (250, 130), scorecard(latest)),
        ("Family group ranking", (112, 95), family_ranking(family)),
        ("Rank over time", (195, 72), rank_history(trends)),
        ("What is behind it", (195, 66), behind_it(trends)),
        ("Theme at a glance", (112, 63), at_a_glance(latest)),
        ("Distance from the median", (195, 130), median_distance(latest)),
        ("Indicator panel", PANEL, indicator_panel(trends)),
    ):
        # Use the same snippet again if it hasn't been changed.
        snippet = next(
            (
                item
                for item in used.filter(name__startswith=name, use_code=False)
                if clean_body(item.body)["elements"] == design["elements"] and item.size == size
            ),
            None,
        )
        if snippet is None and name == "Data card" and can_replace:
            snippet = next(filter(is_old_data_card, used.filter(name__startswith=name)), None)
            if snippet:
                snippet.body, snippet.version = design, snippet.version + 1
                snippet.save()
        result[name] = snippet or Design.objects.create(
            owner=owner,
            kind=Design.Kind.SNIPPET,
            name=free_name(used.values_list("name", flat=True), name),
            width=size[0],
            height=size[1],
            body=design,
        )
    return result


@transaction.atomic
def ready_snippets(owner, council: str) -> None:
    """Add the ready-made snippets on their own, or the ones missing from an older report."""
    update_notebooks(owner)
    mark_missing(owner)
    notebooks = Notebook.objects.filter(owner=owner, name__startswith=NOTEBOOK)
    notebook = next(filter(has_data, notebooks), None) or data_notebook(owner, council)
    add_snippets(owner, notebook)


@transaction.atomic
def create_report(owner, name: str, council: str, layout: str = "standard") -> Report:
    """A ready-made report. The condensed layout fits the same figures in fewer pages."""
    update_notebooks(owner)
    mark_missing(owner)
    notebook = data_notebook(owner, council)
    latest, trends = f"{notebook.name} / Latest", f"{notebook.name} / Trends"
    groups = f"{notebook.name} / Family groups"
    snippets = add_snippets(owner, notebook)
    data_card_id = snippets["Data card"].pk
    chart_card_id = snippets["Chart and table card"].pk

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
    opening = {"heading": "Opening"}
    if layout == "condensed":
        panel = snippets["Indicator panel"]
        pages = [
            ("base", "Every page", condensed_every_page()),
            ("page", "Cover", cover(council)),
            ("page", "Contents and introduction", condensed_introduction() | opening),
            ("page", "About this report", condensed_about(latest, trends, panel.pk) | opening),
            ("page", "Family groups", families(groups, latest) | opening),
            ("page", "Overview", condensed_overview(latest)),
            ("page", "{{ row.condensed_title }}", condensed_theme_page(latest, trends, panel.name)),
        ]
        for position, (kind, title, design) in enumerate(pages):
            report.designs.create(owner=owner, kind=kind, name=title, position=position,
                                  body=clean_body(design))  # fmt: skip
        return report
    table = overview_table()
    overview = box("table", 12, 22, 396, 264, read(latest, overview="{{ each }}"), size=9,
                   weight=600, split=True, heading="report_group", group="report_subgroup",
                   across=2, gap=20, **table)  # fmt: skip
    pages = [
        ("base", "Every page", every_page()),
        ("page", "Cover", cover(council)),
        ("page", "Table of contents", contents()),
        ("page", "Introduction", introduction() | opening),
        ("page", "About this report", about(latest, data_card_id, table) | opening),
        ("page", "Family groups", families(groups, latest) | opening),
        ("page", "Overview", body(overview, missing_note(read(latest, overview="{{ each }}")),
                                  repeat={"data": read(latest), "column": "overview"},
                                  **opening)),
        *theme_pages(latest, trends, data_card_id, chart_card_id),
    ]  # fmt: skip
    for position, (kind, title, design) in enumerate(pages):
        report.designs.create(owner=owner, kind=kind, name=title, position=position, body=design)
    return report
