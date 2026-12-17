"""Make the bronze tables append-only in the database itself.

SQLite drops a table's triggers when Django rebuilds the table, so any later
migration that alters a bronze table must create that table's triggers again.
"""

from django.db import migrations

TABLES = ("bronze_snapshot", "bronze_originalfile", "bronze_row", "bronze_check")


def trigger(table, action):
    name = f"{table}_no_{action.lower()}"
    return migrations.RunSQL(
        f"CREATE TRIGGER {name} BEFORE {action} ON {table} "
        f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END",
        f"DROP TRIGGER {name}",
    )


class Migration(migrations.Migration):
    dependencies = [("bronze", "0001_initial")]
    operations = [trigger(table, action) for table in TABLES for action in ("UPDATE", "DELETE")]
