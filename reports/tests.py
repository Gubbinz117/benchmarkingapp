import base64
import contextlib
import csv
import gzip
import io
import json
import os
import re
import tempfile
import time
from pathlib import Path
from unittest import skipUnless
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import User
from accounts.testing import SignedIn
from gold.models import Dataset, Notebook
from gold.views import starting_flow
from silver.formats import format_ticks

from . import export, render, starter
from .charts import (
    BAD,
    GOOD,
    across_svg,
    apart,
    chart_svg,
    curve,
    rank_svg,
    share_svg,
    shorten,
    small_svg,
    ticks,
)
from .designs import DesignError, clean_body, compile_body, rich_text, theme_css
from .models import Design, Export, Image, Report
from .pictures import FILES, badge_svg, picture_svg, plain_name, theme_icon_svg
from .render import RenderError, document

ROWS = [
    ["Care", "A <1>", "2020-21", "1.5", "2"],
    ["Care", "B", "2021-22", "", "1"],
    ["Roads & paths", "C", "2021-22", "3", ""],
]


def add_dataset(owner, notebook="Figures", name="Latest", rows=ROWS):
    labels = ("group", "code", "year", "value", "rank")
    text = io.StringIO()
    csv.writer(text, lineterminator="\n").writerows([labels, *rows])
    return Dataset.objects.create(
        notebook=Notebook.objects.create(owner=owner, name=notebook, flow=starting_flow()),
        name=name,
        columns=[{"name": label, "number": label in ("value", "rank")} for label in labels],
        row_count=len(rows),
        content=gzip.compress(text.getvalue().encode()),
        created_at=timezone.now(),
    )


def element(kind, data=None, **more):
    return {"id": 1, "type": kind, "x": 10, "y": 10, "w": 100, "h": 50, "data": data, **more}


class DesignTests(SimpleTestCase):
    def test_keeps_only_what_a_design_can_hold(self):
        bad = element("text", text="Hi", extra=1, style={"color": "red;}", "size": 1e9})
        bad["x"] = "0;}"
        body = clean_body({"elements": [bad, {**bad, "x": 5}, "no"], "other": 1})
        first, second = body["elements"]
        self.assertEqual(
            (first["x"], first["style"]["color"], first["style"]["size"]), (0, "", 200)
        )
        self.assertNotIn("extra", first)
        self.assertEqual((first["id"], second["id"]), (1, 2))
        with self.assertRaises(DesignError):
            clean_body({"elements": [{"type": "script"}]})

    def test_compiles_to_readable_code(self):
        data = {
            "source": 'My "own" / Latest',
            "filters": [
                {"column": "group", "value": "{{ each }}"},
                {"column": "year", "is": False, "value": "a; b"},
            ],
        }
        body = clean_body({"elements": [element("text", data, text="1 < 2 {{ row.value < 3 }}")]})
        html, css = compile_body(body, "page", (420, 297), {})
        self.assertIn(
            r'data("My \"own\" / Latest", where={"group": each}, where_not={"year": ["a", "b"]})',
            html,
        )
        self.assertIn("1 &lt; 2 {{ row.value < 3 }}", html)
        self.assertIn(".page-text-1 {\n  left: 10mm; top: 10mm;", css)


class DesignerTests(SimpleTestCase):
    """What the designer's panels can set, written as templates and CSS."""

    def compile(self, *elements):
        return compile_body(clean_body({"elements": list(elements)}), "page", (420, 297), {})

    def test_style_settings_write_css_only_when_used(self):
        style = {
            "italic": True, "letter": 1, "line": 1.5, "transform": "uppercase", "font": "serif",
            "pad": [1, 2, 3, 4], "border": "#123456", "border_width": 0.5, "border_style": "dashed",
            "border_sides": "tb", "shadow": True, "shadow_blur": 1, "shadow_color": "#000000",
            "background": "#ffffff", "background2": "#eeeeee", "angle": 90, "opacity": 50,
            "rotate": 10, "wrap": "ellipsis", "text_columns": 2, "align": "justify",
        }  # fmt: skip
        _, css = self.compile(element("text", text="Hi", style=style))
        for rule in (
            "font-style: italic;", "letter-spacing: 1pt;", "line-height: 1.5;",
            "text-transform: uppercase;", '"DejaVu Serif"', "padding: 1mm 2mm 3mm 4mm;",
            "border-top: 0.5mm dashed #123456;", "border-bottom: 0.5mm dashed #123456;",
            "box-shadow: 0.2mm 0.5mm 1mm #000000;",
            "background: linear-gradient(90deg, #ffffff, #eeeeee);", "opacity: 0.5;",
            "transform: rotate(10deg);", "white-space: nowrap;", "text-overflow: ellipsis",
            "columns: 2; column-gap: 5mm;", "text-align: justify;",
        ):  # fmt: skip
            self.assertIn(rule, css)
        self.assertNotIn("border-left", css)
        _, plain = self.compile(element("text", text="Hi"))
        self.assertEqual(
            plain,
            ".page-text-1 {\n  left: 10mm; top: 10mm;\n  width: 100mm; height: 50mm;\n"
            "  font-size: 11pt;\n}\n",
        )

    def test_formatted_text_keeps_only_simple_formatting(self):
        self.assertEqual(
            rich_text(
                '<b onclick="x()">Hi</b><script>bad()</script><br/>'
                '<span style="color: red; position: fixed">{{ row.a < 2 }}</span><p>x</p>'
            ),
            '<b>Hi</b>bad()<br><span style="color: red">{{ row.a < 2 }}</span>x',
        )
        body = clean_body(
            {"elements": [element("text", text="<i>{{ row.a }}</i> & <x>", rich=True)]}
        )
        html, _ = compile_body(body, "page", (420, 297), {})
        self.assertIn("<div><i>{{ row.a }}</i> & </div>", html)

    def test_conditions_and_rules_are_tests(self):
        show = {"tests": [{"left": "{{ row.value }}", "op": ">", "right": "2"},
                          {"left": "{{ each }}", "op": "is", "right": "a; {{ vars.b }}"},
                          {"left": "{{ row.code }}", "op": "<", "right": " "}]}  # fmt: skip
        rule = {"when": {"all": False, "tests": [{"left": "{{ row.rank }}", "op": "blank"}]},
                "color": "#a4262c", "weight": 700}  # fmt: skip
        html, css = self.compile(element("text", text="x", show_if=show, rules=[rule]),
                                 element("text", text="gone", hidden=True))  # fmt: skip
        self.assertIn(
            '{% if test(row.value, ">", "2") and test(each, "is", ["a", vars.b]) %}', html
        )
        self.assertIn('{% if test(row.rank, "blank") %} rule-1{% endif %}', html)
        self.assertIn(".page-text-1.rule-1 { color: #a4262c; font-weight: 700; }", css)
        self.assertNotIn("gone", html)

    def test_filters_lists_and_icons(self):
        data = {"source": "A / B", "filters": [
            {"column": "value", "op": ">", "value": "{{ vars.low }}"},
            {"column": "code", "op": "filled"},
            {"column": "code", "op": "contains", "value": ""},
            {"column": "group", "is": False, "value": "x"},
        ]}  # fmt: skip
        html, css = self.compile(
            element("list", data, text="{{ row.code }}", marker="bullets", empty="None"),
            element("list", data, text="{{ row.code }}", marker="commas"),
            element("image", icon="Education", style={"color": "#5d2381"}),
        )
        self.assertIn(
            'data("A / B", where_not={"group": "x"}, tests=[("value", ">", vars.low), '
            '("code", "filled")])',
            html,
        )
        self.assertIn(
            '<ul>{% for row in rows %}<li>{{ row.code }}</li>{% else %}<li class="empty">None'
            "</li>{% endfor %}</ul>",
            html,
        )
        self.assertIn("{% if not loop.last %}, {% endif %}", html)
        self.assertIn('{{ icon("Education", color="#5d2381") }}', html)
        self.assertIn(".page-list-1 li { margin-left: 1.2em; }", css)

    def test_table_columns_with_rules(self):
        rule = {"when": {"tests": [{"left": "{{ row.value }}", "op": ">=", "right": "3"}]},
                "background": "#d1e7dd"}  # fmt: skip
        table = element("table", {"source": "A / B"}, lines="grid", header_text="#000000",
                        columns=[{"text": "{{ row.value }}", "label": "V", "bold": True,
                                  "rules": [rule]}])  # fmt: skip
        html, css = self.compile(table)
        self.assertIn(
            '<td style="text-align: center" class="bold{% if test(row.value, ">=", "3") %} '
            'c1-1{% endif %}">',
            html,
        )
        self.assertIn(".page-table-1 td.c1-1 { background: #d1e7dd; }", css)
        self.assertIn("color: #000000;", css)
        self.assertIn("border: .2mm solid #cccccc;", css)

    def test_report_theme(self):
        self.assertEqual(theme_css({"font": "mono", "color": "#111111", "colours": ["#FFF", 3]}),
                         '.page { font-family: "DejaVu Sans Mono", Consolas, monospace; '
                         "color: #111111; }")  # fmt: skip
        self.assertEqual(theme_css({"font": "comic"}), "")


class ChartTests(SimpleTestCase):
    def test_ticks_are_round_and_cover_the_data(self):
        self.assertEqual(ticks(0, 17.4), [0, 5, 10, 15, 20])
        self.assertEqual(ticks(5, 5)[0], 5)
        self.assertLessEqual(ticks(-3, 0.2)[0], -3)

    def test_gaps_dashes_and_escaping(self):
        values = [1, 2, None, 4, 5, 6]
        years = ["a", "b", "c", "d", "e", "<f>"]
        svg = chart_svg(years, [(values, "<b>", "#000")], 100, 50, dashed={"e"})
        self.assertEqual(svg.count('fill="none"'), 3)  # a-b, d-e dashed, e-f
        self.assertEqual(svg.count("stroke-dasharray"), 1)
        self.assertNotIn("<b>", svg)
        self.assertNotIn("<f>", svg)
        self.assertEqual(chart_svg(["a"], [([None], "x", "#000")], 100, 50), "")

    def test_fixed_axis_stretches_to_fit_the_data(self):
        def heights(high):
            svg = chart_svg(["a", "b", "c"], [([500, 1000, 1100], "x", "#000")], 100, 50, "bar",
                            low=300, high=high)  # fmt: skip
            return [float(part.split('"')[0]) for part in svg.split('height="')[2:]][:3]

        first, second, third = heights(900)
        self.assertLess(first, second)
        self.assertLess(second, third)
        self.assertLess(heights(5000)[2], third)

    def test_columns_and_a_range(self):
        years = ["a", "b", "c"]
        series = [([5, None, 7], "Us", "#111111"), ([6, 6, 6], "Median", "#222222")]
        band = [(4, 9), (None, None), (3, 8)]
        svg = chart_svg(
            years, series, 100, 50, "columns", band=band, dashed={"c"}, ends=str, legend=False
        )
        self.assertEqual(svg.count('fill="#111111"'), 2)  # no column without a value
        self.assertEqual(svg.count('fill-opacity=".55"'), 1)  # a dashed year is faded
        self.assertEqual(svg.count('stroke="#222222"'), 3)  # a mark for each median
        self.assertEqual(svg.count('stroke="#a9a9a9"'), 2)  # whiskers where there's a range
        self.assertIn(">7<", svg)
        lines = chart_svg(years, series, 100, 50, "line", band=[(4, 9), (4, 9), (3, 8)])
        self.assertEqual(lines.count('fill="#e4e4e4"'), 1)
        broken = chart_svg(years, series, 100, 50, "line", band=band)
        self.assertNotIn("#e4e4e4", broken)  # no band from single points
        # The range counts for the axis
        self.assertIn(">10<", chart_svg(years, series, 100, 50, "line", band=[(0, 10)] * 3))

    def test_labels_are_the_same_size_however_many_years(self):
        def size(count):
            years = [f"20{n}-{n + 1}" for n in range(10, 10 + count)]
            svg = chart_svg(years, [(list(range(count)), "x", "#000")], 74, 34)
            return re.findall(r'font-size="([\d.]+)" text-anchor="middle"', svg)[0]

        self.assertEqual(size(3), size(10))

    def test_every_year_is_shown_if_there_is_room(self):
        years = [f"20{n}-{n + 1}" for n in range(14, 24)]
        svg = chart_svg(years, [(list(range(90, 100)), "x", "#000")], 125, 90)
        for year in years:
            self.assertIn(f">{year}</text>", svg)
        self.assertIn(">0</text>", svg)  # small changes shouldn't look big
        narrow = chart_svg(years, [(list(range(90, 100)), "x", "#000")], 50, 50)
        self.assertIn(f">{years[0]}</text>", narrow)
        self.assertIn(f">{years[-1]}</text>", narrow)
        self.assertNotIn(f">{years[-2]}</text>", narrow)

    def test_axis_labels_have_only_the_decimals_they_need(self):
        self.assertEqual(format_ticks([0.9, 0.95, 1], "0.0%"), ["90%", "95%", "100%"])
        self.assertEqual(format_ticks([0, 0.002], "0%"), ["0.0%", "0.2%"])
        self.assertEqual(format_ticks([-5000, 0], "£#,###.##"), ["-£5,000", "£0"])
        self.assertEqual(format_ticks([0, 10], '0.0 "pp"'), ["0 pp", "10 pp"])

    def test_pictures(self):
        names = set(re.findall(r'data-name="([^"]+)"', FILES["councils"]))
        self.assertEqual(len(names), 32)
        self.assertEqual(len({plain_name(name) for name in names}), 32)
        for name in ("Stirling", "Edinburgh City", "Argyll & Bute", "Eilean Siar", "Aberdeen City"):
            with self.subTest(name):
                svg = picture_svg("councils", highlight=name, highlight_color="#123456")
                self.assertEqual(svg.count('fill="#123456"'), 1)
        self.assertNotIn("<script", picture_svg("councils", '"><script>', "<script>", "<script>"))
        self.assertEqual(picture_svg("../charts"), "")
        self.assertIn(">#&lt;b&gt;</text>", badge_svg("#<b>"))
        self.assertIn('stroke="#123456"', theme_icon_svg("Care", "#123456"))
        self.assertIn('stroke="currentColor"', theme_icon_svg("Care", '"><script>'))
        self.assertEqual(theme_icon_svg("Nothing"), "")

    def test_curve_stays_between_its_points(self):
        path = curve([(0, 0), (1, 10), (2, 10), (3, 0)], 0, 10)
        heights = [float(pair.split(",")[1]) for pair in path[1:].replace("C", " ").split()]
        self.assertTrue(all(0 <= height <= 10 for height in heights))

    def test_latest_values_stay_apart(self):
        lines = [([1, 5], "a", "#111"), ([1, 5.01], "b", "#222")]
        svg = chart_svg(["x", "y"], lines, 100, 50, "line", ends=lambda value: f"{value:g}")
        heights = [float(y) for y in re.findall(r'y="([\d.]+)"[^>]*>5(?:\.01)?</text>', svg)]
        self.assertGreater(abs(heights[-1] - heights[-2]), 2.9)
        self.assertEqual(svg.count("<circle"), 2)
        self.assertEqual(apart([1, 1, 1], 2, 0, 3), [0, 2, 4])

    def test_small_line(self):
        svg = small_svg([], [3, None, 5, 4], "#111", 28, 7)
        self.assertEqual((svg.count("<path"), svg.count("<circle")), (1, 2))
        self.assertNotIn("<text", svg)
        self.assertEqual(small_svg([], [None], "#111", 28, 7), "")
        svg = small_svg(["2012-16", "2021-25"], [2, 2], "#111", 50, 20, low=0)
        self.assertIn("2012-16", svg)
        self.assertIn("2021-25", svg)

    def test_rank_one_is_at_the_top(self):
        svg = rank_svg(["a", "b"], [1, 8], "#111", 90, 45, [8, 8])
        heights = [float(y) for y in re.findall(r'cy="([\d.]+)"', svg)]
        self.assertLess(heights[0], heights[1])
        self.assertIn("<rect", svg)  # the best quarter
        self.assertNotIn("#ededed", svg)
        self.assertTrue(rank_svg(["a"], [1], "#111", 90, 45, [1]))
        self.assertTrue(rank_svg(["a", "b"], [None, 40], "#111", 90, 45, [None, 32]))

    def test_ranks_when_results_are_missing(self):
        svg = rank_svg(["a", "b", "c"], [8, 5, 3], "#111", 90, 45, [8, 5, 3])
        self.assertEqual(svg.count("#ededed"), 2)  # fewer councils in b and c
        self.assertEqual(svg.count("#e6f2e8"), 2)  # 3 councils have no best quarter
        self.assertIn(">8</text>", svg)

    def test_bars_across(self):
        items = [("A <1>", 5, 1), ("B", 3, 2), ("C", None, None)]
        svg = across_svg(items, 100, 40, "#111", str, mark="B", mark_color="#222", line=4)
        self.assertEqual((svg.count('fill="#111"'), svg.count('fill="#222"')), (1, 1))
        self.assertNotIn("<1>", svg)
        self.assertEqual(svg.count("No result"), 1)
        self.assertIn("stroke-dasharray", svg)
        svg = across_svg([("A", 0.5, None), ("B", -0.1, None)], 100, 40, "#111", str, signs=True)
        self.assertEqual((svg.count(GOOD), svg.count(BAD)), (1, 1))
        self.assertNotIn("-0.1<", svg)
        for figures in ([0], [-1, -2], [1]):  # one side only
            rows = [("A", value, None) for value in figures]
            self.assertTrue(across_svg(rows, 100, 40, "#111", str, signs=True))

    def test_shortening_names(self):
        self.assertEqual(shorten("Short", 10), "Short")
        self.assertEqual(shorten("Emissions per head (t CO2e)", 13), "Emissions per head…")

    def test_bar_split_by_count(self):
        svg = share_svg([("Good", 3, "#111"), ("None", 0, "#222"), ("Bad", 1, "#eee")], 100, 20)
        self.assertEqual(svg.count("<rect"), 2)
        self.assertNotIn("None", svg)
        self.assertEqual(share_svg([("None", 0, "#222")], 100, 20), "")


class RenderTests(SignedIn, TestCase):
    def setUp(self):
        super().setUp()
        add_dataset(self.user)
        self.report = Report.objects.create(
            owner=self.user, name="R", values={"council": "Fife & co"}
        )

    def page(self, html="", css="", name="P", **more):
        return Design.objects.create(
            owner=self.user, report=self.report, kind="page", name=name,
            html=html, css=css, **({"use_code": True} | more),
        )  # fmt: skip

    def render(self, *pages, **more):
        return render.render(self.user, self.report, list(pages), **more)

    def test_fills_in_data_safely(self):
        found = self.render(
            self.page(
                '{% for r in data("Figures / Latest", sort="value", descending=true) %}'
                '[{{ r.code }} {{ r.value|number("0.0") }} {{ r["rank"] }}]{% endfor %}'
                "{{ vars.council }}{{ nope }}{{ data('Figures / Latest')[0].wrong }}"
            )
        )
        self.assertIn("[C 3.0 ][A &lt;1&gt; 1.5 2][B  1]Fife &amp; co", found["html"])
        self.assertEqual(
            found["warnings"],
            [
                "P: There is nothing called “nope”.",
                "P: “Figures / Latest” has no column called “wrong”.",
            ],
        )

    def test_what_the_designer_uses(self):
        rows = 'data("Figures / Latest")'
        sums = (("value", "mean"), ("value", "median"), ("value", "count"), ("group", "distinct"))
        parts = [
            "[" + " ".join(f'{{{{ summary({rows}, "{a}", "{b}") }}}}' for a, b in sums),
            f' {{{{ summary({rows}, "value", "last") }}}} {{{{ summary([], "value", "max") }}}}]',
            '[{{ calc(1, "-", "") }} {{ calc(3, "% change", 2) }} {{ calc(1, "/", 0) }}]',
            '[{% if test("10", ">", 9) and test("", "blank") and not test("", ">", 1) %}yes',
            '{% endif %}{{ test("B", "is", ["a", "B"]) }} {{ test(2, "is", "2.0") }}]',
            '[{{ ""|blank("none") }}]',
            '[{% for r in data("Figures / Latest", tests=[("value", ">", 2)]) %}',
            "{{ r.code }}{% endfor %}",
            '{% for r in data("Figures / Latest", tests=[("value", "blank")]) %}',
            "{{ r.code }}{% endfor %}]",
        ]
        found = self.render(self.page("".join(parts)))
        self.assertIn("[2.25 2.25 2 2 3 ]", found["html"])
        self.assertIn("[ 0.5 ]", found["html"])
        self.assertIn("[yesTrue True]", found["html"])
        self.assertIn("[none]", found["html"])
        self.assertIn("[CB]", found["html"])

    def test_designed_rules_and_lists(self):
        data = {"source": "Figures / Latest", "filters": [], "sort": "code"}
        rule = {"when": {"tests": [{"left": "{{ row.value }}", "op": ">", "right": "2"}]},
                "color": "#a4262c"}  # fmt: skip
        hide = {"tests": [{"left": "{{ vars.council }}", "op": "contains", "right": "nowhere"}]}
        body = clean_body({"elements": [
            element("list", data, text="{{ row.code }}", marker="numbers"),
            element("text", {**data, "sort": "value", "descending": True}, text="T", rules=[rule]),
            element("text", text="never", show_if=hide),
        ]})  # fmt: skip
        page = self.page(body=body, use_code=False)
        found = self.render(page)
        self.assertIn("<ol><li>A &lt;1&gt;</li><li>B</li><li>C</li></ol>", found["html"])
        self.assertIn('class="item text page-text-2 rule-1"', found["html"])
        self.assertNotIn("never", found["html"])

    def test_chart_look(self):
        def chart(data, **more):
            return {**element("chart", data), **more}

        data = {"source": "Figures / Latest", "filters": [], "sort": "code"}
        style = {"dash": "dot", "marker": "square", "width": 2, "evil": "x"}
        styled = {"column": "value", "label": "V", "color": "#123456", "style": style}
        look = {"title": "Rank of {{ vars.council }}", "grid": "both", "legend_at": "bottom",
                "curve": "steps", "background": "red;}", "text_size": 99}  # fmt: skip
        body = clean_body({"elements": [
            chart(data, kind="line", across="code", series=[styled], look=look),
            chart(data, kind="donut", across="code", series=[styled],
                    look={"colors": ["#111111", "#222222", "bad"], "point_labels": True}),
            chart(data, kind="scatter", across="code", series=[styled]),
        ]})  # fmt: skip
        line = body["elements"][0]
        self.assertEqual(
            line["series"][0]["style"], {"dash": "dot", "marker": "square", "width": 2}
        )
        self.assertEqual((line["look"]["background"], line["look"]["text_size"]), ("", 24))
        self.assertEqual(body["elements"][1]["look"]["colors"], ["#111111", "#222222"])
        found = self.render(self.page(body=body, use_code=False))
        self.assertIn(">Rank of Fife &amp; co<", found["html"])
        self.assertIn('stroke-dasharray=".25 1"', found["html"])
        self.assertIn('class="chart pie"', found["html"])
        self.assertIn('fill="#222222"', found["html"])
        # Unchanged settings write nothing, so older designs compile as before.
        plain = chart(data, kind="line", across="code", series=[{"column": "value"}])
        html, _ = compile_body(clean_body({"elements": [plain]}), "page", (420, 297), {})
        self.assertNotIn("look=", html)
        self.assertIn('"#5d2381")', html)

    def test_mistakes_are_explained(self):
        for html, message in (
            ("ok\n{{ 1 + }}", "P, line 2: unexpected"),
            ("ok\n\n{{ 1 / 0 }}", "P, line 3: division by zero"),
            ('{{ data("A / B")[5].x }}{{ range(99999999) }}', "P, line 1: Range too big"),
        ):
            with self.subTest(html), self.assertRaisesMessage(RenderError, message):
                self.render(self.page(html))

    def test_repeats_pages_and_snippets(self):
        data = {
            "source": "Figures / Latest",
            "filters": [{"column": "group", "value": "{{ each }}"}],
        }
        snippet = Design.objects.create(
            owner=self.user, kind="snippet", name="Card",
            body=clean_body({"elements": [element("text", text="<{{ row.code }}>")]}),
        )  # fmt: skip
        body = {
            "elements": [element("snippet", data, snippet=snippet.pk, by="code")],
            "repeat": {"data": {"source": "Figures / Latest"}, "column": "group"},
        }
        page = self.report.designs.create(
            owner=self.user, kind="page", name="On {{ each }}", body=clean_body(body)
        )
        contents = self.page(
            "{% for part in contents %}{{ part.heading }}/"
            "{% for p in part.pages %}{{ p.numbers }}:{{ p.name }};{% endfor %}{% endfor %}"
        )
        found = self.render(contents, page)
        self.assertEqual(found["pages"], 3)
        self.assertIn("/2:On Care;3:On Roads &amp; paths;", found["html"])
        self.assertEqual(found["html"].count("&lt;A &lt;1&gt;&gt;"), 1)
        self.assertEqual(found["html"].count('class="snippet '), 3)
        one = self.render(page, show="Roads & paths")
        self.assertEqual((one["pages"], one["choices"]), (1, ["Care", "Roads & paths"]))
        self.assertIn("&lt;C&gt;", one["html"])

    def test_mixed_pages_follow_the_data(self):
        def repeated(name, group, mix):
            data = {"source": "Figures / Latest"}
            if group:
                data["filters"] = [{"column": "group", "value": group}]
            body = {"repeat": {"data": data, "column": "code", "mix": mix}, "title": "T {{ each }}"}
            body |= {"heading": "{{ row.group }}", "elements": [element("text", text=name)]}
            return self.report.designs.create(
                owner=self.user, kind="page", name=name, body=clean_body(body)
            )

        contents = self.page(
            "{% for part in contents %}{{ part.heading }}/"
            "{% for p in part.pages %}{{ p.numbers }}:{{ p.name }};{% endfor %}{% endfor %}"
        )
        # Roads comes last in the data, so its page does too, though its design is first.
        roads, care = repeated("R", "Roads & paths", False), repeated("C", "Care", True)
        found = self.render(contents, roads, care)
        self.assertEqual(found["pages"], 4)
        self.assertIn("Care/2–3:C;Roads &amp; paths/4:R;", found["html"])
        # One page on its own, in the designer, still has its place in the report.
        roads.body["elements"][0]["text"] = "{{ page_number }} of {{ page_count }} {{ page_title }}"
        found = self.render(roads, show="")
        self.assertEqual(found["pages"], 1)
        self.assertIn("4 of 4 T C", found["html"])

    def test_other_charts_and_old_designs(self):
        line = {"column": "value", "label": "Value", "color": "#123456"}
        source = {"source": "Figures / Latest"}

        def chart(kind, **more):
            item = element("chart", source, across="year", series=[line], **more) | {"kind": kind}
            return clean_body({"elements": [item]})

        for kind in ("small", "rank", "across", "area"):
            found = self.render(self.page(body=chart(kind, ends=True), use_code=False))
            self.assertIn("<svg", found["html"], kind)
            self.assertEqual(found["warnings"], [])
        parts = [{"column": "group", "label": name, "color": "#123456"} for name in ("Care", "X")]
        body = chart("share") | {}
        body["elements"][0]["series"] = parts
        self.assertIn(">2</text>", self.render(self.page(body=body, use_code=False))["html"])
        # Version 0.3.0 saved charts without these.
        old = chart("area")
        for name in ("ends", "signs", "mark", "mark_color", "line", "rank"):
            del old["elements"][0][name]
        self.assertIn("<svg", self.render(self.page(body=old, use_code=False))["html"])
        html = '{{ spark("1;2; ;x;3") }}'
        self.assertIn("chart small", self.render(self.page(html))["html"])

    def test_tables_in_columns(self):
        columns = [{"text": "{{ row.code }}", "label": "Code"}]
        table = {"columns": columns, "heading": "group", "group": "code", "split": True}
        body = {
            "elements": [
                element("table", {"source": "Figures / Latest"}, across=2, mark="B", **table),
                element("badge", {"source": "Figures / Latest"}, value="rank"),
                element("image", picture="councils", highlight="Fife", highlight_color="#123456"),
            ]
        }
        page = self.report.designs.create(
            owner=self.user, kind="page", name="P", body=clean_body(body)
        )
        found = self.render(page)
        self.assertEqual(found["warnings"], [])
        self.assertEqual(found["html"].count("<table"), 3)
        self.assertEqual(found["html"].count("<h2>"), 2)
        self.assertEqual(found["html"].count('class="marked"'), 1)
        self.assertEqual(found["html"].count('fill="#123456"'), 1)
        self.assertIn('class="badge"', found["html"])
        self.assertIn("columns: 2", "".join(found["css"]))

    def test_templates_cannot_get_out(self):
        for html in (
            "{{ ''.__class__.__mro__ }}",
            "{{ data.__globals__ }}",
            "{{ data.__self__.folder }}",
            "{{ data('Figures / Latest')[0]._values }}",
            "{% include '/etc/passwd' %}",
            "{{ cycler.__init__.__globals__.os.environ }}",
            "{{ self._TemplateReference__context.environment.globals }}",
            "{{ data.im_func }}{{ image.__func__.__code__ }}",
        ):
            with self.subTest(html):
                try:
                    found = self.render(self.page(html))["html"]
                except RenderError:
                    continue
                inside = found.split("</div>", 1)[1]
                self.assertEqual(inside, "</section>")

    def test_never_ending_templates_are_stopped(self):
        loop = "{% for a in range(99999) %}" * 3 + "{% endfor %}" * 3
        with self.assertRaises(RenderError), patch.object(render, "logger"):
            self.render(self.page(loop), seconds=1)

    def test_snippet_inside_itself(self):
        Design.objects.create(
            owner=self.user, kind="snippet", name="Loop", use_code=True,
            html='{{ snippet("Loop", rows, width=1, height=1) }}',
        )  # fmt: skip
        with self.assertRaisesMessage(RenderError, "nested too deeply"):
            self.render(self.page('{{ snippet("Loop", [], width=1, height=1) }}'))

    def test_only_the_owners_data(self):
        other = User.objects.create(username="other")
        add_dataset(other, "Private")
        image = Image.objects.create(owner=other, name="x", kind="image/png", content=b"x")
        page = self.page(f'{{{{ data("Private / Latest")|length }}}}{{{{ image({image.pk}) }}}}')
        found = self.render(page)
        self.assertEqual(len(found["warnings"]), 2)
        self.assertNotIn("data:image", found["html"])

    def test_css_stays_in_its_design(self):
        page = self.page("x", css=".a { color: red }</style><script>")
        html = document("<T>", (420, 297), **{k: self.render(page)[k] for k in ("html", "css")})
        self.assertIn(f".design-{page.pk} {{\n.a {{ color: red }}<\\/style><script>\n}}", html)
        self.assertLess(html.index("Content-Security-Policy"), html.index("<title>&lt;T&gt;"))


class PageTests(SignedIn, TestCase):
    def setUp(self):
        super().setUp()
        add_dataset(self.user)

    def save(self, design, status=200, **sent):
        design.refresh_from_db()
        body = {"version": design.version, "name": design.name, "body": design.body, **sent}
        answer = self.client.post(
            reverse("design-save", args=[design.pk]), json.dumps(body), "application/json"
        )
        self.assertEqual(answer.status_code, status, answer.content)
        design.refresh_from_db()
        return answer.json()

    def test_blank_report_and_its_pages(self):
        answer = self.client.post(reverse("reports"), {"name": "Mine", "start": "blank"})
        report = Report.objects.get()
        self.assertRedirects(answer, reverse("report", args=[report.pk]))
        change = reverse("report-change", args=[report.pk])
        self.client.post(change, {"action": "add"})
        first, second = report.designs.filter(kind="page")
        self.client.post(change, {"action": "up", "page": second.pk})
        self.client.post(change, {"action": "copy", "page": second.pk})
        names = list(report.designs.filter(kind="page").values_list("name", flat=True))
        self.assertEqual(names, ["New page", "New page (copy)", "Mine"])
        self.client.post(change, {"action": "copy-report"})
        self.assertEqual(Report.objects.count(), 2)
        self.assertEqual(Design.objects.count(), 8)
        self.client.post(
            reverse("report", args=[report.pk]),
            {"name": "New", "paper": "A4", "landscape": "no",
             "key": ["the date", ""], "value": ["May", "x"]},
        )  # fmt: skip
        report.refresh_from_db()
        self.assertEqual(
            (report.name, report.size, report.values),
            ("New", (210, 297), {"the_date": "May"}),
        )
        self.client.post(change, {"action": "delete-report"})
        self.assertEqual(Report.objects.count(), 1)

    def test_report_style(self):
        self.client.post(reverse("reports"), {"name": "Mine"})
        report = Report.objects.get()
        self.client.post(
            reverse("report", args=[report.pk]),
            {"name": "Mine", "paper": "A3", "font": "serif", "own_color": "yes",
             "text_color": "#123456", "colour": ["#ff0000", "#00ff00", "bad"],
             "remove_colour": ["1"], "add_colour": "yes", "new_colour": "#0000FF"},
        )  # fmt: skip
        report.refresh_from_db()
        self.assertEqual(
            report.theme,
            {"font": "serif", "color": "#123456", "colours": ["#ff0000", "#0000ff"]},
        )
        page = report.designs.get(kind="page")
        answer = self.client.get(reverse("design", args=[page.pk]))
        self.assertContains(answer, "#0000ff")
        found = self.save(page, body={"elements": []})
        self.assertIn('.page { font-family: "DejaVu Serif"', found["css"][0])

    def test_saving_a_design(self):
        self.client.post(reverse("reports"), {"name": "Mine"})
        page = Design.objects.get(kind="page")
        self.assertContains(self.client.get(reverse("design", args=[page.pk])), "Figures / Latest")
        body = {"elements": [element("text", text="Hello {{ page_name }}")]}
        found = self.save(page, body=body, name="Front")
        self.assertIn("Hello Front", found["html"])
        self.assertIn("{{ page_name }}", found["code"]["html"])
        self.assertEqual((page.version, page.name), (2, "Front"))
        self.save(page, body=body)  # nothing changed
        self.assertEqual(page.version, 2)
        self.save(page, status=409, version=1)
        self.save(page, status=400, body=[])
        found = self.save(page, use_code=True, html="{{", css="a")
        self.assertTrue(found["error"])
        self.assertEqual(
            (page.html, page.body["elements"][0]["text"]), ("{{", "Hello {{ page_name }}")
        )

    def test_renaming_is_followed(self):
        snippet = Design.objects.create(owner=self.user, kind="snippet", name="Card")
        Design.objects.create(owner=self.user, kind="snippet", name="Taken")
        user = Design.objects.create(
            owner=self.user, kind="snippet", name="User", use_code=True,
            html='{{ snippet("Card", data("Figures / Latest"), 1, 1) }}',
            body=clean_body({"sample": {"source": "Figures / Latest"}}),
        )  # fmt: skip
        self.save(snippet, name="Taken")
        self.assertEqual(snippet.name, "Taken 2")
        notebook = Notebook.objects.get()
        sent = {
            "flow": notebook.flow,
            "name": "Numbers",
            "version": notebook.updated_at.isoformat(),
        }
        url = reverse("notebook-save", args=[notebook.pk])
        self.client.post(url, json.dumps(sent), content_type="application/json")
        user.refresh_from_db()
        self.assertEqual(user.html, '{{ snippet("Taken 2", data("Numbers / Latest"), 1, 1) }}')
        self.assertEqual(user.body["sample"]["source"], "Numbers / Latest")

    def test_column_values(self):
        url = reverse("column-values")
        found = self.client.get(url, {"source": "Figures / Latest", "column": "group"}).json()
        self.assertEqual(found["values"], ["Care", "Roads & paths"])
        self.assertEqual(self.client.get(url, {"source": "x"}).json()["values"], [])

    def test_images(self):
        def upload(content):
            file = io.BytesIO(content)
            file.name = "logo.svg"
            return self.client.post(reverse("image-add"), {"file": file, "json": "1"})

        self.assertEqual(upload(b"<html>").status_code, 400)
        pk = upload(b'<svg xmlns="http://www.w3.org/2000/svg"/>').json()["id"]
        answer = self.client.get(reverse("image", args=[pk]))
        self.assertIn("sandbox", answer["Content-Security-Policy"])
        self.assertEqual(answer["X-Content-Type-Options"], "nosniff")

    def test_private_to_their_owner(self):
        self.client.post(reverse("reports"), {"name": "Mine"})
        report, page = Report.objects.get(), Design.objects.get(kind="page")
        done = Export.objects.create(report=report, state="done", pdf=b"%PDF-")
        snippet = Design.objects.create(owner=self.user, kind="snippet", name="S")
        image = Image.objects.create(owner=self.user, name="x", kind="image/png", content=b"x")
        self.assertEqual(self.client.get(reverse("export-file", args=[done.pk])).content, b"%PDF-")
        self.client.force_login(User.objects.create(username="other", is_staff=True))
        self.assertNotContains(self.client.get(reverse("reports")), "Mine")
        for name, pk in (
            ("report", report.pk), ("report-status", report.pk), ("design", page.pk),
            ("export-file", done.pk), ("image", image.pk),
        ):  # fmt: skip
            self.assertEqual(self.client.get(reverse(name, args=[pk])).status_code, 404, name)
        for name, pk in (
            ("report-change", report.pk), ("report-export", report.pk), ("design-save", page.pk),
            ("snippet-delete", snippet.pk), ("image-delete", image.pk),
        ):  # fmt: skip
            self.assertEqual(self.client.post(reverse(name, args=[pk])).status_code, 404, name)

    def test_ready_made_report(self):
        report = starter.create_report(self.user, "Ready", "Angus")
        notebook = Notebook.objects.get(name="Report data")
        self.assertEqual(notebook.runs.count(), 1)
        self.assertEqual(notebook.flow, starter.ready_flow("Angus"))
        starter.create_report(self.user, "Again", "Angus")  # shares the notebook and snippets
        self.assertEqual(Notebook.objects.count(), 2)
        self.assertEqual(Design.objects.filter(kind="snippet").count(), 10)
        starter.create_report(self.user, "Other", "Fife")
        self.assertEqual(Notebook.objects.count(), 3)
        self.assertEqual(Design.objects.filter(kind="snippet").count(), 10)
        base = report.designs.get(kind="base")
        self.assertEqual(self.save(base)["error"], "")

    def test_one_click_council_report(self):
        from silver.models import IndicatorValue

        url = reverse("council-report")
        self.assertEqual(self.client.post(url, {"council": "Angus"}).status_code, 404)
        IndicatorValue.objects.create(
            source_row=1, price_basis="real", code="CHN01", local_authority="Angus",
            year="2024-25", family_group="2", value=1.0,
        )  # fmt: skip
        answer = self.client.post(url, {"council": "Angus"})
        report = Report.objects.get(name="Angus: benchmarking report")
        self.assertRedirects(answer, reverse("report", args=[report.pk]))
        self.assertEqual(report.exports.get().state, "queued")
        self.client.post(url, {"council": "Angus"})  # the same report again, not another
        self.assertEqual(Report.objects.filter(name__startswith="Angus").count(), 1)
        # The PDF waits for the report's data.
        with patch.object(export, "execute") as execute:
            self.assertFalse(export.run_next())
            Notebook.objects.get(name="Report data").runs.update(state="done")
            self.assertTrue(export.run_next())
        execute.assert_called_once()

    def test_ready_made_report_for_stirling(self):
        for council, logos, notes in (("Stirling", 1, 1), ("Na'vi", 0, 0)):
            report = starter.create_report(self.user, council, council)
            cover = report.designs.get(name="Cover")
            pictures = [item.get("picture") for item in cover.body["elements"]]
            self.assertEqual(pictures.count("stirling"), logos)
            sources = [c["source"] for c in starter.cells(council) if c["kind"] == "code"]
            self.assertEqual("globally viral" in sources[1], bool(notes))
            for source in sources:
                compile(source, council, "exec")

    def test_updating_what_an_older_version_made(self):
        old_data, old_card = "old = 1", [["text", 0, 0, 72, 30, "Old"]]
        hashes = {
            "OLD_DATA": {starter.fingerprint(old_data)},
            "OLD_DATA_CARD": starter.fingerprint(json.dumps(old_card)),
        }
        cells = starter.cells("Angus")
        cells[1]["source"] = cells[1]["source"].replace("YEARS = 10", "YEARS = 5")
        cells[3]["source"] = old_data
        notebook = Notebook.objects.create(owner=self.user, name="Report data", cells=cells)
        changed = Notebook.objects.create(owner=self.user, name="Mine", cells=cells[:3])
        text = dict(zip(("type", "x", "y", "w", "h", "text"), old_card[0], strict=True))
        add = {"owner": self.user, "kind": "snippet", "width": 72, "height": 30}
        add["body"] = {"elements": [text]}
        card = Design.objects.create(name="Data card", **add)
        mine = Design.objects.create(name="Data card 2", **add)
        mine.body = {"elements": [text | {"text": "Mine"}]}
        mine.save()
        with patch.multiple(starter, **hashes):
            self.assertNotContains(self.client.get(reverse("reports")), "snippet-council")
            self.client.post(reverse("snippet-ready"))
            self.client.post(reverse("snippet-ready"))  # nothing more to do
        notebook.refresh_from_db()
        settings = notebook.flow["blocks"][0]["settings"]
        self.assertEqual((settings["council"], settings["years"]), ("Angus", 5))  # theirs are kept
        self.assertEqual(notebook.runs.count(), 1)
        changed.refresh_from_db()
        self.assertIsNone(changed.flow)  # changed by hand, so left as it was
        card.refresh_from_db()
        mine.refresh_from_db()
        self.assertEqual((card.version, mine.version), (2, 1))
        self.assertGreater(len(card.body["elements"]), 1)
        self.assertEqual(Design.objects.filter(kind="snippet").count(), 11)

    def test_marks_for_missing_results_in_older_reports(self):
        report = starter.create_report(self.user, "Ready", "Angus")
        pages = report.designs.filter(kind="page")
        wanted = {page.pk: json.loads(json.dumps(page.body)) for page in pages}
        for page in pages:  # as 0.3.0 made them
            elements = [e for e in page.body["elements"] if "'incomplete'" not in e.get("text", "")]
            for item in elements:
                if "text" in item:
                    item["text"] = item["text"].replace(starter.MARK_ROW, "")
                for column in item.get("columns") or [] if item["type"] == "table" else []:
                    column["text"] = re.sub(r"\{\{ row\.\w+_mark \}\}", "", column["text"])
            page.body["elements"] = elements
            page.save()
        self.client.post(reverse("snippet-ready"))
        changed = set()
        for page in report.designs.filter(kind="page"):
            texts = [
                [(e["type"], e.get("text"), e.get("columns")) for e in body["elements"]]
                for body in (page.body, wanted[page.pk])
            ]
            self.assertCountEqual(*texts)
            if page.version > 1:
                changed.add(page.name)
        self.assertEqual(changed, {"Overview", "About this report"})

    def test_condensed_report(self):
        self.client.post(
            reverse("reports"), {"name": "Short", "start": "condensed", "council": "Angus"}
        )
        report = Report.objects.get(name="Short")
        names = list(report.designs.order_by("position").values_list("name", flat=True))
        self.assertEqual(names, [
            "Every page", "Cover", "Contents and introduction", "About this report",
            "Family groups", "Overview", "{{ row.condensed_title }}",
        ])  # fmt: skip
        panel = Design.objects.get(kind="snippet", name="Indicator panel")
        about = report.designs.get(name="About this report")
        self.assertIn(panel.pk, [item.get("snippet") for item in about.body["elements"]])
        themes = report.designs.get(position=6)
        texts = [item.get("text", "") for item in themes.body["elements"]]
        self.assertTrue(any('repeat("Indicator panel"' in text for text in texts))
        for design in report.designs.all():
            self.assertEqual(self.save(design)["error"], "", design.name)
        for column in ("condensed_page", "overview_page", "family_low", "is_cost"):
            self.assertIn(f'"{column}"', starter.DATA)
        compile(starter.DATA, "data", "exec")
        # The standard one is still there and doesn't use the panel
        standard = starter.create_report(self.user, "Long", "Angus")
        self.assertGreater(standard.designs.count(), 7)
        self.assertNotIn("Indicator panel", json.dumps([d.body for d in standard.designs.all()]))

    def test_ready_made_snippets_alone(self):
        self.client.post(reverse("snippet-ready"), {"council": "Fife"})
        notebook = Notebook.objects.get(name="Report data")
        self.assertEqual(notebook.flow["blocks"][0]["settings"]["council"], "Fife")
        self.assertEqual(Design.objects.filter(kind="snippet").count(), 10)
        self.assertContains(self.client.get("/reports/?added=snippets"), "are here")


@skipUnless(os.path.exists("/usr/bin/chromedriver"), "needs Chrome")
class ExportTests(SignedIn, TestCase):
    def run_export(self, html):
        report = Report.objects.create(owner=self.user, name="R", paper="A4")
        for number in (1, 2):
            report.designs.create(
                owner=self.user, kind="page", name=str(number), use_code=True, html=html
            )
        made = export.queue(report)
        with patch.object(export, "logger"):
            self.assertTrue(export.run_next())
        made.refresh_from_db()
        return made

    def test_makes_a_pdf(self):
        made = self.run_export('<div class="item" style="width: 5mm; height: 2mm">Too big</div>')
        self.assertEqual((made.state, made.error), ("done", ""))
        self.assertTrue(made.pdf.startswith(b"%PDF-"))
        self.assertIn(b"/Count 2", made.pdf)
        self.assertEqual(made.warnings, ["Cut off because it doesn't fit its box: page 1, 2"])

    def test_explains_a_failure_and_keeps_the_last_pdf(self):
        made = self.run_export("{{ 1 / 0 }}")
        self.assertEqual(made.state, "failed")
        self.assertIn("division by zero", made.error)

    def test_chrome_cannot_read_other_files(self):
        """Without the page's own policy. The size shows whether the picture got in."""
        noise = os.urandom(60_000)
        image = b"BM" + (54 + len(noise)).to_bytes(4, "little") + bytes(4)
        image += (54).to_bytes(4, "little") + (40).to_bytes(4, "little")
        image += (
            (200).to_bytes(4, "little") + (100).to_bytes(4, "little") + (1).to_bytes(2, "little")
        )
        image += (24).to_bytes(2, "little") + bytes(24) + noise
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "secret.bmp")
            path.write_bytes(image)
            outside, _ = export.print_pdf(f'<img src="file://{path}">')
        inside, _ = export.print_pdf(
            f'<img src="data:image/bmp;base64,{base64.b64encode(image).decode()}">'
        )
        self.assertGreater(len(inside), 50_000)
        self.assertLess(len(outside), 20_000)

    def test_nothing_is_left_running(self):
        with patch.object(export, "TIME_LIMIT", 0.6), self.assertRaises(RenderError):
            export.print_pdf("<p>slow</p>")

        def running():
            for process in Path("/proc").glob("[0-9]*/cmdline"):
                with contextlib.suppress(OSError):
                    if (line := process.read_bytes()).startswith(b"/usr/lib/chrom"):
                        yield line

        for _ in range(30):  # a process that was just killed takes a moment to go
            if not (left := list(running())):
                break
            time.sleep(0.1)
        self.assertEqual(left, [])
