"""Silver layer: the latest source data with uniform names and proper types.

These tables are rebuilt from bronze, so they can be emptied and recreated at
any time. `source_row` is the row number in the bronze snapshot of the build.
"""

from django.db import models


class Build(models.Model):
    """One attempt to turn a bronze snapshot into silver rows."""

    source = models.CharField(max_length=50)
    snapshot = models.ForeignKey("bronze.Snapshot", on_delete=models.PROTECT)
    mapping_hash = models.CharField(max_length=64)
    built_at = models.DateTimeField()
    ok = models.BooleanField()
    error = models.TextField(blank=True)
    row_count = models.PositiveIntegerField(default=0)
    new_columns = models.JSONField(default=list)
    missing_columns = models.JSONField(default=list)
    unreadable_values = models.JSONField(default=dict)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["source", "-id"], name="silver_build_latest")]

    def __str__(self):
        return f"{self.source} {self.built_at:%Y-%m-%d %H:%M}"


class IndicatorValue(models.Model):
    """One council's figure for one indicator and year, in real or cash terms."""

    source_row = models.PositiveIntegerField()
    price_basis = models.CharField(max_length=4)
    code = models.CharField(max_length=20)
    local_authority = models.CharField(max_length=50)
    year = models.CharField(max_length=20)
    family_group = models.CharField(max_length=50)
    value = models.FloatField(null=True)
    numerator = models.FloatField(null=True)
    denominator = models.FloatField(null=True)
    scotland_value = models.FloatField(null=True)
    scotland_numerator = models.FloatField(null=True)
    scotland_denominator = models.FloatField(null=True)
    family_value = models.FloatField(null=True)
    family_numerator = models.FloatField(null=True)
    family_denominator = models.FloatField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["price_basis", "code", "local_authority", "year"],
                name="silver_indicatorvalue_unique",
            )
        ]

    def __str__(self):
        return f"{self.code} {self.local_authority} {self.year} {self.price_basis}"


class Expenditure(models.Model):
    source_row = models.PositiveIntegerField()
    local_authority = models.CharField(max_length=50)
    year = models.CharField(max_length=20)
    service_area = models.CharField(max_length=100)
    service = models.CharField(max_length=200)
    cash = models.FloatField(null=True)
    real = models.FloatField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["local_authority", "year", "service_area", "service"],
                name="silver_expenditure_unique",
            )
        ]

    def __str__(self):
        return f"{self.service} {self.local_authority} {self.year}"


class IndicatorInfo(models.Model):
    """What each indicator is and how it's ranked."""

    source_row = models.PositiveIntegerField()
    code = models.CharField(max_length=20, unique=True)
    title = models.TextField()
    service_area = models.TextField()
    family_grouping = models.TextField()
    category = models.TextField()
    measure_type = models.TextField()
    unit = models.TextField()
    ranking_type = models.TextField()
    series_break = models.TextField()
    series_break_text = models.TextField()
    number_format = models.TextField()
    change_format = models.TextField()
    numerator_title = models.TextField()
    numerator_format = models.TextField()
    denominator_title = models.TextField()
    denominator_format = models.TextField()
    reporting_period = models.TextField()
    publication_frequency = models.TextField()

    def __str__(self):
        return self.code


class IndicatorMetadata(models.Model):
    """The publisher's notes on each indicator."""

    source_row = models.PositiveIntegerField()
    code = models.CharField(max_length=20, unique=True)
    title = models.TextField()
    data_source = models.TextField()
    indicator_type = models.TextField()
    unit = models.TextField()
    reporting_period = models.TextField()
    frequency = models.TextField()
    base_year = models.TextField()
    most_recent_year = models.TextField()
    ranking_type = models.TextField()
    description = models.TextField()
    continuity = models.TextField()
    notes = models.TextField()
    numerator_link = models.TextField()
    denominator_link = models.TextField()
    last_updated = models.TextField()
    family_group_type = models.TextField()

    def __str__(self):
        return self.code


class Correction(models.Model):
    """A figure the publisher says it has corrected."""

    source_row = models.PositiveIntegerField()
    code = models.CharField(max_length=20)
    local_authority = models.CharField(max_length=50)
    year = models.CharField(max_length=20)
    new_value = models.FloatField(null=True)
    old_value = models.FloatField(null=True)
    new_numerator = models.FloatField(null=True)
    old_numerator = models.FloatField(null=True)
    new_denominator = models.FloatField(null=True)
    old_denominator = models.FloatField(null=True)

    def __str__(self):
        return f"{self.code} {self.local_authority} {self.year}"
