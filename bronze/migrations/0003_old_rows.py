"""Let the parsed rows of replaced versions go, and nothing else.

The database still refuses to delete the rows of a source's latest version, or of any
version whose original file isn't saved.
"""

from django.db import migrations

NAME = "bronze_row_no_delete"
START = f"CREATE TRIGGER {NAME} BEFORE DELETE ON bronze_row "
REFUSE = "BEGIN SELECT RAISE(ABORT, 'bronze_row is append-only'); END"
UNLESS_REPLACED = """WHEN NOT EXISTS (
    SELECT 1 FROM bronze_snapshot mine
    JOIN bronze_snapshot newer ON newer.source = mine.source AND newer.id > mine.id
    JOIN bronze_originalfile original ON original.snapshot_id = mine.id
    WHERE mine.id = OLD.snapshot_id
) """


class Migration(migrations.Migration):
    dependencies = [("bronze", "0002_append_only")]
    operations = [
        migrations.RunSQL(
            [f"DROP TRIGGER {NAME}", START + UNLESS_REPLACED + REFUSE],
            [f"DROP TRIGGER {NAME}", START + REFUSE],
        )
    ]
