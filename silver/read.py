"""Read one saved version of a source file as silver rows."""

from bronze.models import Snapshot

from . import packs
from .automap import Resolution, to_number
from .mappings import FAIL, Mapping


class MappingError(Exception):
    """The snapshot can't be turned into silver rows without a mapping change."""


def read_rows(mapping: Mapping, resolution: Resolution, snapshot: Snapshot):
    """Return ({key: row}, unreadable values, duplicates) for one version of a file.

    Rows with nothing in any mapped column are skipped. If a key is repeated, the
    last row wins. Mappings without a key keep every row.
    """
    positions, width = resolution.positions, len(snapshot.columns)
    items, unreadable, duplicates = {}, {}, {}
    for source_row, values in snapshot.cells():
        if values and len(values) != width:
            raise MappingError(
                f"Row {source_row} has {len(values)} cells, expected {width}. "
                "The file may have been cut short."
            )
        if not any(values[position].strip() for position in positions.values() if values):
            continue
        fields = {}
        for column in mapping.columns:
            position = positions.get(column.target)
            value = "" if position is None else values[position].strip()
            if column.type == "number":
                try:
                    value = to_number(value)
                except ValueError:
                    problem = unreadable.setdefault(column.target, {"count": 0, "example": value})
                    problem["count"] += 1
                    value = None
            elif not value and column.if_missing == FAIL:
                raise MappingError(f"Row {source_row} has no {column.target}")
            elif column.target == "local_authority":
                value = packs.council_name(resolution.pack, value)
            fields[column.target] = value
        extra = {name: values[position].strip() for name, position in resolution.extras.items()}
        key = tuple(fields[name] for name in mapping.unique) or source_row
        if earlier := items.pop(key, None):
            if not duplicates:
                duplicates = {"dropped": 0, "conflicting": 0, "example": ""}
            duplicates["dropped"] += 1
            if any(getattr(earlier, name) != value for name, value in fields.items()):
                duplicates["conflicting"] += 1
                duplicates["example"] = duplicates["example"] or " / ".join(key)
        items[key] = mapping.model(
            source_row=source_row, extra=extra, **mapping.constants, **fields
        )
    if not items:
        raise MappingError("The file has no data rows")
    return items, unreadable, duplicates
