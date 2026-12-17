"""Read and write Jupyter's .ipynb files."""

import json

MAX_CELLS, MAX_LENGTH = 200, 500_000


def check_cells(cells: list[dict]) -> list[dict]:
    """Raise ValueError, with a message to show, if there's too much."""
    if len(cells) > MAX_CELLS:
        raise ValueError(f"A notebook can have up to {MAX_CELLS} cells.")
    if sum(len(cell["source"]) for cell in cells) > MAX_LENGTH:
        raise ValueError("This notebook is too long.")
    return cells


def from_ipynb(content: bytes) -> list[dict]:
    try:
        cells = []
        for cell in json.loads(content)["cells"]:
            source = cell["source"]
            source = source if isinstance(source, str) else "".join(source)
            kind = "code" if cell["cell_type"] == "code" else "text"
            cells.append({"kind": kind, "source": source.replace("\r\n", "\n")})
    except (ValueError, KeyError, TypeError, RecursionError) as error:
        raise ValueError("That isn't a notebook this app can read (.ipynb, version 4).") from error
    return check_cells(cells)


def to_ipynb(cells: list[dict]) -> str:
    converted = []
    for number, cell in enumerate(cells):
        item = {
            "cell_type": "code" if cell["kind"] == "code" else "markdown",
            "id": f"cell-{number}",
            "metadata": {},
            "source": cell["source"].splitlines(True),
        }
        if cell["kind"] == "code":
            item |= {"execution_count": None, "outputs": []}
        converted.append(item)
    kernel = {"display_name": "Python 3", "language": "python", "name": "python3"}
    return json.dumps(
        {
            "cells": converted,
            "metadata": {"kernelspec": kernel},
            "nbformat": 4,
            "nbformat_minor": 5,
        },
        indent=1,
        ensure_ascii=False,
    )
