"""What someone can read through the API: their clean data and their own datasets.

Every table ends up as a Django queryset, so queries are handled in one way (see query.py).
A dataset is a compressed CSV, so its rows are put in a temporary SQLite table first.
"""

import json
import re
import unicodedata
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from functools import cached_property
from itertools import batched

from django.apps.registry import Apps
from django.db import DatabaseError, connection, models

from gold.models import Dataset
from gold.runner import table_columns
from silver import layer
from silver.models import CouncilSpending, Expenditure, SourceTable, SourceValue

TYPES = {
    models.BooleanField: "Edm.Boolean",
    models.FloatField: "Edm.Double",
    models.IntegerField: "Edm.Int32",
}


@dataclass(frozen=True)
class Column:
    name: str  # in the API
    field: str  # in the queryset
    type: str
    json: bool = False  # a list or object, given as JSON text

    def read(self, value):
        return json.dumps(value) if self.json and value is not None else value


@dataclass(frozen=True)
class Table:
    name: str
    title: str
    key: list[str]
    columns: list[Column] = field(repr=False)
    source: object = field(repr=False)  # a queryset, or the pk of a dataset

    @cached_property
    def by_name(self) -> dict[str, Column]:
        return {column.name: column for column in self.columns}

    @contextmanager
    def open(self):
        """The rows as a queryset, for as long as they're needed."""
        if isinstance(self.source, models.QuerySet):
            yield self.source.order_by()
            return
        with temporary_table(Dataset.objects.get(pk=self.source), self.columns) as rows:
            yield rows


def identifier(text: str, taken: set[str], otherwise: str) -> str:
    """A name that OData allows: letters, digits and underscores. Not already taken."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    name = re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:120] or otherwise
    if name[0].isdigit():
        name = f"_{name}"
    wanted, number = name, 1
    while name in taken:
        number += 1
        name = f"{wanted}_{number}"
    taken.add(name)
    return name


def edm_type(model_field) -> str:
    return next(
        (name for kind, name in TYPES.items() if isinstance(model_field, kind)), "Edm.String"
    )


def silver_table(name: str, title: str, rows, key: list[str]) -> Table:
    columns = []
    for column in table_columns(rows.model):
        model_field = rows.model._meta.get_field(column)
        is_json = isinstance(model_field, models.JSONField)
        columns.append(Column(column, column, edm_type(model_field), is_json))
    return Table(name, title, key, columns, rows)


SOURCE_COLUMNS = ("area", "area_type", "area_code", "period", "lgbf_year", "measure", "dims",
                  "value", "text", "flag")  # fmt: skip


def source_table(table: SourceTable, taken: set[str]) -> Table:
    """One table of a source read whole. Only its own columns: never the link to its table."""
    model = SourceValue._meta
    columns = [
        Column(name, name, edm_type(model.get_field(name)), name == "dims")
        for name in SOURCE_COLUMNS
    ]
    rows = SourceValue.objects.filter(table=table)
    name = identifier(table.key.replace(".", "_"), taken, "Source")
    return Table(name, table.title, ["area", "period", "measure", "dims"], columns, rows)


def dataset_table(dataset: Dataset, taken: set[str]) -> Table:
    title = f"{dataset.notebook.name} / {dataset.name}"
    names = set()
    columns = [
        Column(
            identifier(column["name"], names, "column"),
            f"c{number}",
            "Edm.Double" if column["number"] else "Edm.String",
        )
        for number, column in enumerate(dataset.columns)
    ]
    key = Column(identifier("row_number", names, ""), "id", "Edm.Int32")
    return Table(
        identifier(title, taken, "Dataset"), title, [key.name], [key, *columns], dataset.pk
    )


def tables(user) -> dict[str, Table]:
    """Everything this person can read, by its name in the API."""
    found = [
        silver_table("Indicators", "Indicators", layer.indicators(user), ["code"]),
        silver_table(
            "IndicatorValues",
            "Figures for each council",
            layer.values(user),
            ["price_basis", "code", "local_authority", "year"],
        ),
        silver_table(
            "IndicatorAverages",
            "Scotland and family group averages",
            layer.averages(user),
            ["price_basis", "code", "year", "group"],
        ),
        silver_table(
            "Expenditure",
            "Expenditure",
            Expenditure.objects.all(),
            ["local_authority", "year", "service_area", "service"],
        ),
        silver_table(
            "CouncilSpending",
            "Council spending in detail (LFR)",
            CouncilSpending.objects.all(),
            ["workbook", "local_authority", "service_code", "measure_code"],
        ),
    ]
    taken = {table.name for table in found}
    for table in SourceTable.objects.order_by("key"):
        found.append(source_table(table, taken))
    datasets = Dataset.objects.filter(notebook__owner=user).select_related("notebook")
    for dataset in datasets.defer("content", "notebook__cells").order_by("pk"):
        found.append(dataset_table(dataset, taken))
    return {table.name: table for table in found}


@contextmanager
def temporary_table(dataset: Dataset, columns: list[Column]):
    """A dataset's rows in a table that only this connection sees."""
    name = f"api_dataset_{dataset.pk}"
    fields = {"id": models.IntegerField(primary_key=True)}
    for column in columns[1:]:
        kind = models.FloatField if column.type == "Edm.Double" else models.TextField
        fields[column.field] = kind(null=True)
    # Its own registry, so models made for one request aren't remembered.
    meta = type("Meta", (), {"app_label": "api", "apps": Apps(), "db_table": name})
    model = type("Row", (models.Model,), {"__module__": __name__, "Meta": meta, **fields})

    numbers = [column.type == "Edm.Double" for column in columns[1:]]
    rows = (
        (position, *(read_cell(text, number) for text, number in zip(row, numbers, strict=True)))
        for position, row in enumerate(dataset.rows(), 1)
    )
    definitions = ["id INTEGER PRIMARY KEY"]
    definitions += [f"c{i} {'REAL' if number else 'TEXT'}" for i, number in enumerate(numbers)]
    insert = f"INSERT INTO temp.{name} VALUES ({', '.join(['%s'] * len(columns))})"
    with connection.cursor() as cursor:
        cursor.execute(f"DROP TABLE IF EXISTS temp.{name}")
        cursor.execute(f"CREATE TEMP TABLE {name} ({', '.join(definitions)})")
        try:
            for some in batched(rows, 5000, strict=False):
                cursor.executemany(insert, some)
            yield model.objects.all()
        finally:
            # It can still be in use if a download was cut short. It goes with the connection.
            with suppress(DatabaseError):
                cursor.execute(f"DROP TABLE IF EXISTS temp.{name}")


def read_cell(text: str, number: bool):
    if text == "":
        return None
    return float(text) if number else text
