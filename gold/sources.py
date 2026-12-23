"""The other sources' tables in flows: no source is set apart (user's rule).

Each is read as one long table: the council (or other area), the source's own period with
`period_shown` in words, the LGBF year it's compared with (blank where no rule proves one), the
measure, its value or text, and a column for each of the table's breakdowns. Only the tables a
flow reads are copied for it, as some hold a quarter of a million rows.
"""

import re

from silver.models import SourceTable, SourceValue
from silver.periods import shown
from silver.topics import short

from .blocks import source_name

DIM = re.compile(r"^[a-z][a-z0-9_]{0,40}$")
BASE = {
    "area": "text", "area_type": "text", "area_code": "text", "period": "text",
    "period_shown": "text", "lgbf_year": "text", "measure": "text", "value": "number",
    "text": "text",
}  # fmt: skip


def dim_columns(table: SourceTable) -> dict[str, str]:
    """{breakdown: its column}, named as the breakdown unless that's one of the base columns."""
    return {dim: dim if dim not in BASE else f"{dim}_breakdown"
            for dim in table.dims if DIM.match(dim)}  # fmt: skip


def kinds(table: SourceTable) -> dict[str, str]:
    return {**BASE, **{column: "text" for column in dim_columns(table).values()}}


def catalogue() -> dict[str, dict]:
    """Every source table a flow can read: {key: {"title", "columns"}}."""
    return {
        table.key: {"title": f"{short(table.source)}: {table.title}", "columns": kinds(table)}
        for table in SourceTable.objects.order_by("source", "title")
    }


def read_by(flow: dict | None) -> list[str]:
    return sorted({
        block["settings"].get("source_table", "")
        for block in (flow or {}).get("blocks", [])
        if block["kind"] == "read" and block["settings"].get("table") == "source"
    } - {""})  # fmt: skip


def stamp(keys: list[str]) -> str:
    """Changes when any of these tables is built again, so flows that read them rerun."""
    built = dict(SourceTable.objects.filter(key__in=keys).values_list("key", "built_at"))
    return " ".join(f"{key}@{built[key].isoformat() if built.get(key) else '-'}" for key in keys)


def write(cursor, key: str) -> None:
    """Copy one table into the attached `extract` database."""
    table = SourceTable.objects.filter(key=key).first()
    if table is None:
        return  # gone since the flow was made: the block says so when it's checked
    name = source_name(key)
    dims = dim_columns(table)
    picks = ", ".join(
        ["area", "area_type", "area_code", "period", "'' AS period_shown", "lgbf_year",
         "measure", "value", "text"]
        + [f"json_extract(dims, '$.{dim}') AS \"{column}\"" for dim, column in dims.items()]
    )  # fmt: skip
    cursor.execute(
        f'CREATE TABLE extract."{name}" AS SELECT {picks} '
        f"FROM {SourceValue._meta.db_table} WHERE table_id = %s ORDER BY area, period, id",
        [table.pk],
    )
    cursor.execute(f'SELECT DISTINCT period FROM extract."{name}"')
    for (period,) in cursor.fetchall():
        cursor.execute(
            f'UPDATE extract."{name}" SET period_shown = %s WHERE period = %s',
            [shown(period or "", table.period_kind), period],
        )
