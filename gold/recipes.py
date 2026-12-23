"""Ready-made flows to start from (user's pick: flow templates). Each is an ordinary flow of
building blocks, so people can open it and change any block. No Django."""

from .flow import blank


def _flow(name: str, steps: list[tuple[str, dict]]) -> dict:
    """Blocks one after another, left to right, ending with a Save block."""
    blocks, lines = [], []
    for n, (kind, settings) in enumerate([*steps, ("save", {"name": name, "descriptions": {}})]):
        block = blank(kind, f"b{n + 1}", 40 + 220 * n, 60)
        block["settings"].update(settings)
        blocks.append(block)
        if n:
            lines.append({"from": f"b{n}", "port": "out", "to": f"b{n + 1}", "input": 0})
    return {"version": 1, "blocks": blocks, "lines": lines}


def _council(council: str) -> tuple[str, dict]:
    return (
        "filter",
        {
            "match": "all",
            "conditions": [{"column": "local_authority", "test": "=", "value": council}],
        },
    )


READ = ("read", {"table": "indicator_values", "price_basis": "real"})
LATEST = (
    "filter",
    {"match": "all", "conditions": [{"column": "is_latest", "test": "true", "value": ""}]},
)


def recipes(council: str) -> dict[str, tuple[str, str, dict]]:
    """{key: (label, what it does, flow)} for a council (the person's own, by default)."""
    return {
        "over_time": (
            f"{council}'s figures over time",
            "Every LGBF figure for the council, year by year, in real terms.",
            _flow("Figures over time", [
                READ, _council(council),
                ("sort", {"sorts": [{"column": "code", "descending": False},
                                    {"column": "year", "descending": False}]}),
            ]),
        ),
        "years_across": (
            f"{council}'s figures with a column for each year",
            "One row for each indicator and a column for each year, ready for a spreadsheet.",
            _flow("Years across", [
                READ, _council(council),
                ("pivot", {"rows": ["code"], "names": "year", "values": "value", "how": "first"}),
            ]),
        ),
        "family_gap": (
            f"{council} against its family group's median",
            "Each latest figure beside its family group's median (worked out here) and the gap.",
            _flow("Gap to family median", [
                READ, LATEST,
                ("group_figure", {"how": "median", "column": "value",
                                  "within": ["code", "family_group"], "name": "family_median"}),
                _council(council),
                ("calculate", {"name": "gap", "formula": "value - family_median"}),
            ]),
        ),
        "ranked": (
            "Every council ranked on each indicator",
            "The latest year, 1 for the highest: change the Rank block where lower is better.",
            _flow("Ranked", [
                READ, LATEST,
                ("rank", {"column": "value", "best": "highest", "within": ["code"],
                          "name": "rank"}),
                ("sort", {"sorts": [{"column": "code", "descending": False},
                                    {"column": "rank", "descending": False}]}),
            ]),
        ),
        "change": (
            "Change since the year before, for every council",
            "Each figure's change since the year before, as a share of the earlier one.",
            _flow("Change since the year before", [
                READ,
                ("change", {"column": "value", "order": "year",
                            "within": ["code", "local_authority"], "since": "previous",
                            "how": "percent", "name": "change"}),
            ]),
        ),
    }  # fmt: skip
