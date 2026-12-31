"""Fill a report's templates with data. Started by render.py as a locked-down process.

Usage: python -I render_kernel.py <folder with job.json and datasets> <memory MB> <CPU seconds>

Templates are people's own code, so this uses the same sandbox as notebooks, and Jinja's
sandboxed environment inside it. The result, as JSON, goes to standard output.
"""

import base64
import contextlib
import csv
import json
import math
import os
import sys
import sysconfig

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "..", "gold"), os.path.join(HERE, "..", "silver")]
import charts  # noqa: E402
from charts import across_svg, chart_svg, pie_svg, rank_svg, share_svg, small_svg  # noqa: E402
from formats import format_number, format_ticks  # noqa: E402
from pictures import badge_svg, picture_svg, theme_icon_svg, trend_svg  # noqa: E402
from sandbox import SandboxError, lock_down  # noqa: E402

MAX_PAGES, MAX_REPEATS, MAX_DEPTH = 300, 100, 3


class Problem(Exception):
    """Shown to the report's owner."""


class Row:
    """One row of a dataset: row.column or row["Any column"]."""

    __slots__ = ("_names", "_values", "_missing", "_place")

    def __init__(self, names, values, missing, place=0):
        self._names, self._values, self._missing, self._place = names, values, missing, place

    def __getitem__(self, name):
        position = self._names.get(name)
        if position is None:
            if isinstance(name, str):
                self._missing(name)
            return ""
        value = self._values[position]
        return "" if value is None else value


def number(text: str):
    """Whole numbers stay whole, so a rank of 5.0 shows as 5."""
    if not text:
        return None
    try:
        value = float(text)
    except ValueError:
        return text
    if not math.isfinite(value):
        return None
    return int(value) if value.is_integer() else value


def as_number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def numeric(value):
    """A number, also from text such as "12.5", or None."""
    if (found := as_number(value)) is not None:
        return found
    if isinstance(value, str):
        found = number(value.strip().replace(",", ""))
        return found if isinstance(found, (int, float)) else None
    return None


def blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def test(left, op, right=None) -> bool:
    """A condition from the designer. Numbers compare as numbers, anything else as text."""
    if op == "blank":
        return blank(left)
    if op == "filled":
        return not blank(left)
    if op in ("is", "is not"):
        wanted = right if isinstance(right, (list, tuple)) else [right]
        same = any(
            numeric(left) == numeric(item) if None not in (numeric(left), numeric(item))
            else str(left) == str(item)
            for item in wanted
        )  # fmt: skip
        return same if op == "is" else not same
    if op == "contains":
        return str(right).lower() in str(left).lower()
    if op == "starts":
        return str(left).lower().startswith(str(right).lower())
    if blank(left) or blank(right):
        return False
    a, b = numeric(left), numeric(right)
    if a is None or b is None:
        a, b = str(left), str(right)
    return {">": a > b, ">=": a >= b, "<": a < b, "<=": a <= b}.get(op, False)


def calc(left, op, right):
    """Arithmetic that gives a blank, not an error, when a value is missing."""
    a, b = numeric(left), numeric(right)
    if a is None or b is None:
        return ""
    if op == "/":
        return a / b if b else ""
    if op == "% of":
        return a / b if b else ""
    if op == "% change":
        return (a - b) / abs(b) if b else ""
    return {"+": a + b, "-": a - b, "*": a * b}.get(op, "")


SUMMARIES = ("count", "sum", "mean", "median", "min", "max", "first", "last", "distinct")


def summary(rows, column, how="mean"):
    """One figure from a column of several rows: count, sum, mean, median, min, max, first..."""
    rows = list(rows)
    if how == "count":
        return sum(not blank(row[column]) for row in rows)
    if how == "distinct":
        return len({str(row[column]) for row in rows if not blank(row[column])})
    if how in ("first", "last"):
        filled = [row[column] for row in rows if not blank(row[column])]
        return (filled[0] if how == "first" else filled[-1]) if filled else ""
    found = sorted(value for row in rows if (value := numeric(row[column])) is not None)
    if not found:
        return ""
    if how == "sum":
        return sum(found)
    if how == "min":
        return found[0]
    if how == "max":
        return found[-1]
    if how == "median":
        middle = len(found) // 2
        return found[middle] if len(found) % 2 else (found[middle - 1] + found[middle]) / 2
    return sum(found) / len(found)


class Renderer:
    def __init__(self, folder: str, job: dict):
        from jinja2 import ChainableUndefined
        from jinja2.sandbox import ImmutableSandboxedEnvironment
        from markupsafe import Markup, escape

        self.folder, self.job, self.Markup, self.escape = folder, job, Markup, escape
        self.warnings, self.tables, self.indexes = {}, {}, {}
        self.where, self.depth, self.choices = "", 0, []
        renderer = self

        class Missing(ChainableUndefined):
            def __str__(self):
                if self._undefined_name:
                    renderer.warn(f"There is nothing called “{self._undefined_name}”.")
                return ""

        class Environment(ImmutableSandboxedEnvironment):
            def getattr(self, item, name):
                return item[name] if isinstance(item, Row) else super().getattr(item, name)

        self.environment = Environment(autoescape=True, undefined=Missing)
        self.environment.filters |= {
            "number": self.show,
            "blank": lambda value, instead="": instead if blank(value) else value,
            "groups": self.groups,
            "first_row": lambda rows: rows[0] if rows else self.no_row,
            "last_row": lambda rows: rows[-1] if rows else self.no_row,
        }
        self.environment.globals |= {
            "data": self.data,
            "snippet": self.snippet,
            "repeat": self.repeat,
            "chart": self.chart,
            "trend": self.trend,
            "spark": self.spark,
            "image": self.image,
            "picture": self.picture,
            "badge": self.badge,
            "icon": self.icon,
            "test": test,
            "calc": calc,
            "summary": summary,
            "vars": job["values"],
            "report": {"name": job["name"]},
        }
        self.no_row = Row({}, [], lambda name: None)
        self.templates = {}

    def warn(self, message: str) -> None:
        if len(self.warnings) < 50:
            self.warnings[f"{self.where}: {message}"] = True

    # What templates can use

    def table(self, name: str) -> list[Row]:
        if name not in self.tables:
            source = self.job["datasets"].get(name)
            if source is None:
                self.warn(f"There is no dataset called “{name}”.")
                self.tables[name] = []
                return []
            names = {column["name"]: n for n, column in enumerate(source["columns"])}
            kinds = [number if column["number"] else str for column in source["columns"]]

            def missing(column):
                self.warn(f"“{name}” has no column called “{column}”.")

            path = f"{self.folder}/{int(source['file'])}.csv"
            with open(path, encoding="utf-8", newline="") as file:
                reader = csv.reader(file)
                next(reader)
                self.tables[name] = [
                    Row(names, [k(v) for k, v in zip(kinds, row, strict=False)], missing, place)
                    for place, row in enumerate(reader)
                ]
        return self.tables[name]

    def index(self, name: str, column: str) -> dict[str, list[Row]]:
        if (name, column) not in self.indexes:
            found = {}
            for row in self.table(name):
                found.setdefault(str(row[column]), []).append(row)
            self.indexes[name, column] = found
        return self.indexes[name, column]

    def data(
        self, name, where=None, where_not=None, sort="", descending=False, limit=0, tests=()
    ):  # fmt: skip
        rows = None
        for column, wanted in (where or {}).items():
            wanted = wanted if isinstance(wanted, (list, tuple)) else [wanted]
            wanted = {str(value) for value in wanted}
            if rows is None:
                index = self.index(name, column)
                rows = [row for value in index if value in wanted for row in index[value]]
            else:
                rows = [row for row in rows if str(row[column]) in wanted]
        rows = list(self.table(name)) if rows is None else rows
        for column, unwanted in (where_not or {}).items():
            unwanted = unwanted if isinstance(unwanted, (list, tuple)) else [unwanted]
            unwanted = {str(value) for value in unwanted}
            rows = [row for row in rows if str(row[column]) not in unwanted]
        for column, op, *right in tests or ():
            rows = [row for row in rows if test(row[column], op, *right[:1])]
        if sort:
            # Numbers first, then text, then blanks, whichever way round.
            filled = [row for row in rows if row[sort] != ""]
            blank = [row for row in rows if row[sort] == ""]
            filled.sort(
                key=lambda row: (isinstance(row[sort], str), row[sort]), reverse=bool(descending)
            )
            rows = filled + blank
        return rows[: int(limit)] if limit else rows

    def groups(self, rows, column) -> list[list[Row]]:
        found = {}
        for row in rows:
            found.setdefault(row[column], []).append(row)
        return list(found.values())

    def show(self, value, pattern="") -> str:
        value = as_number(value)
        return "" if value is None else format_number(value, str(pattern or "#,##0.##"))

    def trend(self, change, better=None, caption=True):
        change, better = as_number(change), as_number(better)
        if change is None:
            return ""
        words = ""
        if caption:
            way = "Increasing" if change > 0 else "Decreasing" if change < 0 else "No change"
            gain = ("Improving" if better > 0 else "Deteriorating") if better else ""
            words = f"<small>{f'{gain} &amp; {way.lower()}' if gain else way}</small>"
        return self.Markup(f'<span class="trend-mark">{trend_svg(change, better)}{words}</span>')

    def chart(
        self, rows, series, x, width, height, kind="area", low=None, high=None, format="",
        dashed="", legend=True, ends=False, mark="", mark_color="#5d2381", line="", rank="",
        signs=False, count="", band="", look=None,
    ):  # fmt: skip
        rows, series = list(rows), [tuple(item) for item in series]
        pattern = str(format or "#,##0.##")
        width, height = float(width), float(height)
        look = dict(look) if isinstance(look, dict) else None
        if kind in ("pie", "donut"):
            if not series:
                return ""
            column, _, color, *_ = series[0]
            # One slice a row, named by the column along the bottom, in the series' colours.
            palette = charts.clean_look(look)["colors"] or [
                str(self.escape(color)),
                *charts.PALETTE[1:],
            ]
            return self.Markup(
                pie_svg(
                    [str(row[x]) if x else "" for row in rows],
                    [as_number(row[column]) for row in rows],
                    palette,
                    width, height, donut=kind == "donut",
                    say=lambda value: format_number(value, pattern), look=look,
                )
            )  # fmt: skip
        if kind in ("small", "rank", "across", "share"):
            return self.Markup(
                self.other_chart(
                    rows, series, x, width, height, kind, as_number(low), as_number(high),
                    pattern, str(mark), str(self.escape(mark_color)), line, rank, signs, count,
                )
            )  # fmt: skip
        return self.Markup(
            chart_svg(
                [str(row[x]) for row in rows],
                [
                    (
                        [as_number(row[item[0]]) for row in rows],
                        str(item[1]),
                        str(self.escape(item[2])),
                        item[3] if len(item) > 3 else {},
                    )
                    for item in series
                ],
                width,
                height,
                kind=kind,
                low=as_number(low),
                high=as_number(high),
                show=lambda marks: format_ticks(marks, pattern),
                dashed=set(str(dashed or "").replace(" ", "").split(";")),
                legend=legend,
                ends=(lambda value: format_number(value, pattern)) if ends else None,
                band=[
                    tuple(as_number(row[name]) for name in str(band).split(";")[:2]) for row in rows
                ]
                if str(band).count(";") == 1
                else None,
                look=look,
                say=lambda value: format_number(value, pattern),
            )
        )

    def other_chart(
        self, rows, series, x, width, height, kind, low, high, pattern, mark, mark_color, line,
        rank, signs, count,
    ) -> str:  # fmt: skip
        """The kinds that draw one thing, so they use only the first series."""
        if kind == "share":
            # Each series is one of the values in a column.
            counts = [
                (str(name), sum(str(row[column]) == str(name) for row in rows),
                 str(self.escape(color)))
                for column, name, color, *_ in series
            ]  # fmt: skip
            return share_svg(counts, width, height)
        if not rows or not series:
            return ""
        column, label, color = series[0][:3]
        color = str(self.escape(color))
        values = [as_number(row[column]) for row in rows]
        labels = [str(row[x]) if x else "" for row in rows]
        if kind == "small":
            return small_svg(labels, values, color, width, height, low, high)
        if kind == "rank":
            counts = [as_number(row[count]) if count else high for row in rows]
            return rank_svg(labels, values, color, width, height, counts)
        ranks = [as_number(row[rank]) if rank else None for row in rows]
        items = list(zip(labels, values, ranks, strict=True))
        if signs:
            items.sort(key=lambda item: (item[1] is None, -(item[1] or 0)))
        return across_svg(
            items, width, height, color, lambda value: format_number(value, pattern), mark,
            mark_color, as_number(rows[0][line]) if line else None, "Median", signs,
        )  # fmt: skip

    def spark(self, history, color="#5d2381", width=28, height=7):
        """A small line in a table, from numbers separated by semicolons."""
        values = [as_number(number(part.strip())) for part in str(history or "").split(";")]
        color = str(self.escape(color))
        return self.Markup(
            small_svg([], values, color, float(width), float(height), line="#9a9a9a")
        )

    def image(self, number_):
        kind = self.job["images"].get(str(number_))
        if kind is None:
            self.warn("An image is missing.")
            return ""
        with open(f"{self.folder}/image-{int(number_)}", "rb") as file:
            content = base64.b64encode(file.read()).decode()
        return self.Markup(f'<img alt="" src="data:{kind};base64,{content}">')

    def picture(self, name, color="", highlight="", highlight_color=""):
        svg = picture_svg(str(name), str(color), str(highlight), str(highlight_color))
        if not svg:
            self.warn(f"There is no picture called “{name}”.")
        return self.Markup(svg)

    def icon(self, name, color=""):
        """The icon for a group of indicators, such as Education."""
        return self.Markup(theme_icon_svg(str(name), str(color)))

    def badge(self, rank, color=""):
        text = self.show(rank, "0") if as_number(rank) is not None else str(rank or "")
        return self.Markup(badge_svg(f"#{text}", str(color))) if text else ""

    def snippet(self, name, rows, width, height):
        design = self.job["snippets"].get(name)
        if design is None:
            self.warn(f"There is no snippet called “{name}”.")
            return ""
        if self.depth >= MAX_DEPTH:
            raise Problem(f"“{name}” is nested too deeply. Is it inside itself?")
        rows = list(rows)
        self.depth += 1
        html = self.fill(design, rows=rows, box={"width": width, "height": height})
        self.depth -= 1
        return self.Markup(f'<div class="snippet snippet-{design["id"]}">{html}</div>')

    def repeat(self, name, rows, by, width, height, columns="auto", gap=5, lines=0):
        groups = self.groups(rows, by)
        if len(groups) > MAX_REPEATS:
            raise Problem(
                f"“{name}” would repeat {len(groups)} times. "
                f"Filter the data to {MAX_REPEATS} or fewer."
            )
        if not groups:
            return ""
        widest = width
        if columns == "one row":
            # Like cards on a table: never wider than the snippet was designed.
            columns = len(groups)
            widest = self.job["snippets"].get(name, {}).get("size", [width])[0]
        elif columns == "auto":
            columns = math.ceil(math.sqrt(len(groups)))
        columns = max(1, int(columns))
        lines = max(math.ceil(len(groups) / columns), int(lines))
        cell = (
            min(widest, max(1, (width - gap * (columns - 1)) / columns)),
            max(1, (height - gap * (lines - 1)) / lines),
        )
        cells = "".join(f"<div>{self.snippet(name, group, *cell)}</div>" for group in groups)
        return self.Markup(
            f'<div class="repeat" style="gap: {gap}mm; '
            f"grid-template-columns: repeat({columns}, {cell[0]:.3f}mm); "
            f'grid-auto-rows: {cell[1]:.3f}mm">{cells}</div>'
        )

    # Putting pages together

    def fill(self, design: dict, rows=(), **context) -> str:
        from jinja2 import TemplateError, TemplateSyntaxError

        before, self.where = self.where, design["name"]
        key = design["id"]
        try:
            if key not in self.templates:
                self.templates[key] = self.environment.from_string(design["html"])
            rows = list(rows)
            context = {**self.context, **context, "rows": rows}
            context["row"] = rows[0] if rows else self.no_row
            context["last"] = rows[-1] if rows else self.no_row
            return self.templates[key].render(context)
        except Problem:
            raise
        except TemplateSyntaxError as error:
            raise Problem(f"{design['name']}, line {error.lineno}: {error.message}") from error
        except (TemplateError, ArithmeticError, LookupError, TypeError, ValueError) as error:
            line = line_in_template(error)
            place = f"{design['name']}, line {line}" if line else design["name"]
            raise Problem(f"{place}: {error}") from error
        finally:
            self.where = before

    def text(self, template: str, **context) -> str:
        return self.environment.from_string(template).render({**self.context, **context})

    def pages_of(self, design: dict) -> list[dict]:
        """The pages a design makes, with their names but not yet their contents."""
        from jinja2 import TemplateError

        self.where, found = design["name"], {"": []}
        drawn = design.get("drawn", True)
        if repeat := design.get("repeat"):
            rows = self.environment.compile_expression(repeat["data"])(**self.context)
            found = {}
            for row in rows or []:
                found.setdefault(row[repeat["column"]], []).append(row)
            found.pop("", None)
            if drawn and "show" in self.job:  # the designer shows one of them
                self.choices = [str(value) for value in list(found)[:MAX_PAGES]]
                found = found or {"": []}
            elif drawn and not found:
                self.warn("There is nothing to repeat this page for, so it was left out.")
        shown = None
        if drawn and "show" in self.job:
            shown = next((v for v in found if str(v) == self.job["show"]), next(iter(found)))
        pages = []
        for value, rows in found.items():
            context = {"each": value, "row": rows[0] if rows else self.no_row}
            page = {"design": design, "each": value, "rows": rows}
            page["place"] = min((row._place for row in rows), default=0)
            page["drawn"] = drawn and (shown is None or value == shown)
            for key in ("name", "title", "heading"):
                try:
                    words = self.text(design.get(key) or "", **context)
                    page[key] = str(self.Markup(words).unescape())
                except TemplateError as error:
                    if drawn:
                        raise Problem(f"The {key} of page “{design['name']}”: {error}") from error
                    page[key] = design.get(key) or ""
            page["title"] = page["title"] or page["name"]
            pages.append(page)
        return pages

    def contents(self, pages: list[dict], after: int) -> list[dict]:
        """Later pages under their headings. Pages with the same name share a line."""
        parts = []
        for number_, page in enumerate(pages[after:], after + 1):
            if not parts or parts[-1]["heading"] != page["heading"]:
                parts.append({"heading": page["heading"], "pages": []})
            listed = parts[-1]["pages"]
            if listed and listed[-1]["name"] == page["name"]:
                listed[-1]["numbers"] = f"{listed[-1]['number']}–{number_}"
            else:
                listed.append({"name": page["name"], "number": number_, "numbers": str(number_)})
        return parts

    def render(self) -> dict:
        self.context = {"each": "", "page_number": 1, "page_count": 1, "contents": []}
        runs = []
        for design in self.job["pages"]:
            found = self.pages_of(design)
            if runs and (design.get("repeat") or {}).get("mix"):
                runs[-1] = sorted(runs[-1] + found, key=lambda page: page["place"])
            else:
                runs.append(found)
        pages = [page for run in runs for page in run]
        if len(pages) > MAX_PAGES:
            raise Problem(f"This would make {len(pages)} pages. The limit is {MAX_PAGES}.")
        html = []
        for number_, page in enumerate(pages, 1):
            if not page["drawn"]:
                continue
            design = page["design"]
            self.context = {
                "each": page["each"],
                "page_number": number_,
                "page_count": len(pages),
                "page_name": page["name"],
                "page_title": page["title"],
                "contents": self.contents(pages, number_),
            }
            rows = page["rows"]
            if design.get("sample"):
                rows = self.environment.compile_expression(design["sample"])(**self.context) or []
            width, height = design["size"]
            box = {"width": width, "height": height}
            base = self.job.get("base")
            under = self.fill(base, rows=rows, box=box) if base and not design.get("plain") else ""
            content = self.fill(design, rows=rows, box=box)
            classes = f"page design-{design['id']}"
            style = f"width: {width}mm; height: {height}mm"
            html.append(
                f'<section class="{classes}" style="{style}">'
                f'<div class="base">{under}</div>{content}</section>'
            )
        return {
            "html": "\n".join(html),
            "pages": len(html),
            "warnings": list(self.warnings),
            "choices": self.choices,
        }


def line_in_template(error: BaseException) -> int:
    line, trace = 0, error.__traceback__
    while trace:
        if trace.tb_frame.f_code.co_filename == "<template>":
            line = trace.tb_lineno
        trace = trace.tb_next
    return line


def main():
    folder, memory, seconds = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    out = os.fdopen(os.dup(1), "w", encoding="utf-8")
    os.dup2(2, 1)
    with contextlib.suppress(OSError), open("/proc/self/oom_score_adj", "w") as file:
        file.write("1000")  # if the container runs out of memory, stop this first
    libraries = {sysconfig.get_path(name) for name in ("stdlib", "platstdlib", "purelib")}
    try:
        system = ["/usr/lib", "/lib", "/lib64", "/dev/null", "/dev/urandom", "/etc/ld.so.cache"]
        lock_down([*libraries, *system, folder], memory, seconds)
        with open(f"{folder}/job.json", encoding="utf-8") as file:
            job = json.load(file)
        result = Renderer(folder, job).render()
    except SandboxError as error:
        result = {"refused": str(error)}
    except Problem as error:
        result = {"error": str(error)}
    except MemoryError, RecursionError:
        result = {"error": "This needs too much memory. Filter the data to fewer rows."}
    json.dump(result, out, ensure_ascii=False)
    out.flush()


if __name__ == "__main__":
    main()
