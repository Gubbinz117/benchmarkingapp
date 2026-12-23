"""Silver layer: the latest source data with uniform names and proper types.

Everything is rebuilt from bronze, except what people decide in the app:
`MappingChoice` and `IndicatorEdit`. `source_row` is the row number in the bronze
snapshot of the build.
"""

from django.conf import settings
from django.db import models


class MappingChoice(models.Model):
    """What someone decided on the mapping page. Takes priority over automatic mapping.

    Source columns are identified by the keys from `automap.column_keys`.
    """

    source = models.CharField(max_length=50, unique=True)
    targets = models.JSONField(default=dict)  # silver column -> source key, "" if unavailable
    extras = models.JSONField(default=dict)  # source key -> name to keep it under
    ignored = models.JSONField(default=list)  # source keys to leave out without a warning
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.source


class Build(models.Model):
    """One attempt to turn a bronze snapshot into silver rows."""

    source = models.CharField(max_length=50)
    snapshot = models.ForeignKey("bronze.Snapshot", on_delete=models.PROTECT)
    mapping_hash = models.CharField(max_length=64)
    saved_up_to = models.PositiveBigIntegerField(default=0)  # the newest id of its versions then
    built_at = models.DateTimeField()
    ok = models.BooleanField()
    error = models.TextField(blank=True)
    row_count = models.PositiveIntegerField(default=0)
    columns = models.JSONField(default=dict)  # silver column -> {"key", "how"}
    new_columns = models.JSONField(default=list)
    guessed_columns = models.JSONField(default=list)
    missing_columns = models.JSONField(default=list)
    unreadable_values = models.JSONField(default=dict)
    duplicates = models.JSONField(default=dict)  # {"dropped", "conflicting", "example"}
    amended_rows = models.PositiveIntegerField(default=0)  # changed by this version
    withdrawn_rows = models.PositiveIntegerField(default=0)  # in the last version, not in this one
    problems = models.JSONField(default=list)  # failed checks that held this version back
    warnings = models.JSONField(default=list)  # checks worth reading that didn't stop it
    accepted_by = models.CharField(max_length=150, blank=True)  # loaded despite its problems

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["source", "-id"], name="silver_build_latest")]

    def __str__(self):
        return f"{self.source} {self.built_at:%Y-%m-%d %H:%M}"

    @property
    def held(self) -> bool:
        return bool(self.problems) and not self.ok

    @property
    def to_review(self) -> bool:
        return bool(
            self.warnings
            or self.guessed_columns
            or self.new_columns
            or self.missing_columns
            or self.unreadable_values
            or self.duplicates.get("conflicting")
        )


class Acceptance(models.Model):
    """An administrator's choice to load one version despite the problems it was held for."""

    source = models.CharField(max_length=50)
    snapshot = models.ForeignKey("bronze.Snapshot", on_delete=models.PROTECT)
    mapping_hash = models.CharField(max_length=64)
    problems = models.JSONField(default=list)
    accepted_by = models.CharField(max_length=150)
    accepted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.source} accepted by {self.accepted_by}"


class SilverRow(models.Model):
    source_row = models.PositiveIntegerField()
    # Source columns kept through the mapping page that have no field of their own.
    extra = models.JSONField(default=dict)

    class Meta:
        abstract = True


class AmendedRow(SilverRow):
    """A row that holds the latest figures, with a history of what they replaced.

    `amendments` is empty (NULL) unless a figure changed after it was first published.
    Otherwise it lists the changes we found ourselves, oldest first. See amendments.py:
    [{"found": "2026-12-17T06:00:00+00:00",
      "changes": {"value": {"from": 3.07, "to": 3.39}}}]
    """

    amendments = models.JSONField(null=True)

    class Meta:
        abstract = True


class CalculatedColumns(models.Model):
    """Added to each figure by enrich.py, using the indicator's properties.

    Ranks start at 1 for the best. Percentiles are rank divided by the number of
    councils. Rank and percentile changes are positive when the position improved.
    `aim_change` is positive when the figure improved: as a share of the earlier
    value, or as a plain difference for percentages. Changes to the numerator and
    denominator are in scaled units.
    """

    # The publisher's own corrections for this row, each with the outcome of our check.
    # NULL if there are none. Not evidence of an amendment by itself.
    reported_corrections = models.JSONField(null=True)
    # The period the figure really covers (periods.py): the LGBF labels calendar years, months
    # and pooled surveys as split years. Its kind, and how that's known (proved or stated).
    period = models.CharField(max_length=40, default="")
    period_kind = models.CharField(max_length=12, default="")
    period_basis = models.CharField(max_length=10, default="")

    scaled_numerator = models.FloatField(null=True)
    scaled_denominator = models.FloatField(null=True)
    is_latest = models.BooleanField(default=False)

    scot_rank = models.PositiveSmallIntegerField(null=True)
    scot_pct = models.FloatField(null=True)
    scot_count = models.PositiveSmallIntegerField(null=True)
    family_rank = models.PositiveSmallIntegerField(null=True)
    family_pct = models.FloatField(null=True)
    family_count = models.PositiveSmallIntegerField(null=True)

    previous_year = models.CharField(max_length=20, default="")
    previous_value = models.FloatField(null=True)
    previous_value_change = models.FloatField(null=True)
    previous_aim_change = models.FloatField(null=True)
    previous_numerator_change = models.FloatField(null=True)
    previous_denominator_change = models.FloatField(null=True)
    previous_scot_rank_change = models.SmallIntegerField(null=True)
    previous_scot_pct_change = models.FloatField(null=True)
    previous_family_rank_change = models.SmallIntegerField(null=True)
    previous_family_pct_change = models.FloatField(null=True)

    # Rank changes amendments caused, to this council's figure or another's:
    # [{"found", "changes": {"scot_rank": {"from", "to"}, ...}, "because": [councils]}]
    rank_amendments = models.JSONField(null=True)
    first_year = models.CharField(max_length=20, default="")
    first_value = models.FloatField(null=True)
    first_value_change = models.FloatField(null=True)
    first_aim_change = models.FloatField(null=True)
    first_numerator_change = models.FloatField(null=True)
    first_denominator_change = models.FloatField(null=True)
    first_scot_rank_change = models.SmallIntegerField(null=True)
    first_scot_pct_change = models.FloatField(null=True)
    first_family_rank_change = models.SmallIntegerField(null=True)
    first_family_pct_change = models.FloatField(null=True)

    class Meta:
        abstract = True


class IndicatorValue(CalculatedColumns, AmendedRow):
    """One council's figure for one indicator and year, in real or cash terms."""

    # Empty for the rows everyone shares. See layer.py.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, null=True, related_name="+")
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
                condition=models.Q(owner=None),
                name="silver_indicatorvalue_shared",
            ),
            models.UniqueConstraint(
                fields=["owner", "price_basis", "code", "local_authority", "year"],
                name="silver_indicatorvalue_own",
            ),
        ]

    def __str__(self):
        return f"{self.code} {self.local_authority} {self.year} {self.price_basis}"


class Expenditure(AmendedRow):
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


class CouncilSpending(models.Model):
    """What one council spent on one line of one service, from its LFR workbook.

    See spending.py. `amount` is as returned, in the money of that year. `comparable_amount`
    is as if the year had used today's form, by the government's own method. `real_` is the
    same in the LGBF's real terms (see prices.py), empty for a year it doesn't cover. Figures from
    `break_year` on can't be compared with those before it. The two flags mark rows that
    add up others, so nothing is counted twice.
    """

    workbook = models.CharField(max_length=30)  # such as lfr_2024-25_05
    local_authority = models.CharField(max_length=50)
    year = models.CharField(max_length=20)
    service_area = models.CharField(max_length=100)
    service_code = models.CharField(max_length=60)
    service = models.CharField(max_length=200)
    measure_code = models.CharField(max_length=60)
    measure = models.CharField(max_length=200)
    unit = models.CharField(max_length=10)
    amount = models.FloatField()
    comparable_amount = models.FloatField()
    real_amount = models.FloatField(null=True)
    real_comparable_amount = models.FloatField(null=True)
    service_is_total = models.BooleanField()
    measure_is_total = models.BooleanField()
    break_year = models.CharField(max_length=20, default="")
    amendments = models.JSONField(null=True)  # as in AmendedRow

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["workbook", "local_authority", "service_code", "measure_code"],
                name="silver_councilspending_unique",
            )
        ]
        # The council pages pick a return, then a service, then a line.
        indexes = [
            models.Index(fields=["service_area", "service_code", "measure_code"],
                         name="silver_spending_pick"),
        ]  # fmt: skip

    def __str__(self):
        return f"{self.service}, {self.measure} {self.local_authority} {self.year}"


class PriceFactor(models.Model):
    """What to multiply a year's cash by for real terms, taken from the LGBF. See prices.py."""

    year = models.CharField(max_length=20, unique=True)
    factor = models.FloatField()
    key = models.CharField(max_length=50)  # the LGBF builds it came from

    def __str__(self):
        return f"{self.year}: {self.factor}"


class CostCheck(models.Model):
    """The LGBF's costs last compared with council spending. One row; see cost_checks.py."""

    key = models.CharField(max_length=100)  # what it compared
    checked_at = models.DateTimeField()
    compared = models.JSONField()  # {cost: {year: how many councils}}
    differences = models.JSONField()
    lost = models.JSONField()  # [cost, year] pairs that could be rebuilt before

    def __str__(self):
        return f"{len(self.differences)} of {self.total} costs differ"

    @property
    def total(self) -> int:
        return sum(sum(years.values()) for years in self.compared.values())


class IndicatorInfo(SilverRow):
    """What each indicator is and how it's ranked."""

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


class IndicatorMetadata(SilverRow):
    """The publisher's notes on each indicator."""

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


class Correction(SilverRow):
    """A figure the publisher says it has corrected."""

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


class IndicatorEdit(models.Model):
    """Properties someone set on the indicator page, in place of the starting values."""

    # Empty only for edits made before accounts existed. The first account takes them over.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, null=True, related_name="+")
    code = models.CharField(max_length=20)
    values = models.JSONField(default=dict)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["owner", "code"], name="silver_indicatoredit_own")
        ]

    def __str__(self):
        return self.code


class Indicator(models.Model):
    """An indicator's properties in use: the starting values, or one person's version.

    Each field is described in properties.py.
    """

    AIMS = {
        "lower": "Lower is better",
        "higher": "Higher is better",
        "target": "Closer to a target is better",
        "none": "Not ranked",
    }

    # Empty for the rows everyone shares. See layer.py.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, null=True, related_name="+")
    code = models.CharField(max_length=20)
    edited = models.JSONField(default=list)  # names of properties the owner changed
    # Whether the changes affect ranks, so the owner has their own figures and averages too.
    own_figures = models.BooleanField(default=False)

    title = models.TextField()
    description = models.TextField()
    service_area = models.TextField()
    category = models.TextField()
    measure_type = models.TextField()
    unit = models.TextField()
    aim = models.CharField(max_length=10, choices=AIMS)
    target = models.FloatField(null=True)
    family_grouping = models.TextField()
    numerator_title = models.TextField()
    numerator_multiplier = models.FloatField(null=True)
    denominator_title = models.TextField()
    denominator_multiplier = models.FloatField(null=True)
    committee = models.TextField()
    council_service = models.TextField()
    report_group = models.TextField()
    report_subgroup = models.TextField()
    sort_code = models.TextField()
    number_format = models.TextField()
    change_format = models.TextField()
    numerator_format = models.TextField()
    denominator_format = models.TextField()
    axis_min = models.FloatField(null=True)
    axis_max = models.FloatField(null=True)
    dashed_years = models.TextField()
    data_source = models.TextField()
    reporting_period = models.TextField()
    reporting_basis = models.TextField()
    publication_frequency = models.TextField()
    base_year = models.TextField()
    most_recent_year = models.TextField()
    source_updated = models.TextField()
    continuity = models.TextField()
    series_break = models.TextField()
    series_break_text = models.TextField()
    notes = models.TextField()
    numerator_link = models.TextField()
    denominator_link = models.TextField()
    family_group_type = models.TextField()

    class Meta:
        ordering = ["sort_code"]
        constraints = [
            models.UniqueConstraint(
                fields=["code"],
                condition=models.Q(owner=None),
                name="silver_indicator_shared",
            ),
            models.UniqueConstraint(fields=["owner", "code"], name="silver_indicator_own"),
        ]

    def __str__(self):
        return self.code

    @property
    def problem(self) -> str:
        if not self.aim:
            return "Choose whether higher or lower is better."
        if self.aim == "target" and self.target is None:
            return "Enter the target value."
        return ""


class IndicatorAverage(models.Model):
    """Averages across all councils (`group` is "Scotland") or one family group."""

    # Empty for the rows everyone shares. See layer.py.
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, null=True, related_name="+")
    price_basis = models.CharField(max_length=4)
    code = models.CharField(max_length=20)
    year = models.CharField(max_length=20)
    group = models.CharField(max_length=50)
    councils = models.PositiveSmallIntegerField()
    published = models.FloatField(null=True)  # the source's own figure for the group
    value_mean = models.FloatField()
    value_median = models.FloatField()
    numerator_mean = models.FloatField(null=True)
    numerator_median = models.FloatField(null=True)
    denominator_mean = models.FloatField(null=True)
    denominator_median = models.FloatField(null=True)
    ratio = models.FloatField(null=True)  # total numerator / total denominator
    period = models.CharField(max_length=40, default="")  # as on IndicatorValue
    period_kind = models.CharField(max_length=12, default="")
    period_basis = models.CharField(max_length=10, default="")

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["code", "price_basis", "year", "group"],
                condition=models.Q(owner=None),
                name="silver_indicatoraverage_shared",
            ),
            models.UniqueConstraint(
                fields=["owner", "code", "price_basis", "year", "group"],
                name="silver_indicatoraverage_own",
            ),
        ]

    def __str__(self):
        return f"{self.code} {self.group} {self.year} {self.price_basis}"


class Enrichment(models.Model):
    """One run of enrich.py. The keys show what it was based on."""

    data_key = models.CharField(max_length=64)
    edits_key = models.CharField(max_length=64)
    built_at = models.DateTimeField()
    row_count = models.PositiveIntegerField()

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"{self.built_at:%Y-%m-%d %H:%M}"


class RulePack(models.Model):
    """One numbered set of rules for reading a source (docs/datasets/rule-packs.md)."""

    class State(models.TextChoices):
        ACTIVE = "active", "In use"
        WAITING = "waiting", "Waiting for an administrator"
        OLD = "old", "Used before"
        REFUSED = "refused", "Refused"

    source = models.CharField(max_length=50)
    number = models.PositiveIntegerField()
    content = models.JSONField()
    sha256 = models.CharField(max_length=64)
    origin = models.CharField(max_length=20)  # "built in" or "downloaded"
    state = models.CharField(max_length=10, choices=State.choices)
    reason = models.TextField(blank=True)  # why it's waiting or was refused
    added_at = models.DateTimeField(auto_now_add=True)
    decided_by = models.CharField(max_length=150, blank=True)

    class Meta:
        ordering = ["source", "-number"]
        constraints = [
            models.UniqueConstraint(fields=["source", "number"], name="silver_rulepack_once"),
            models.UniqueConstraint(
                fields=["source"],
                condition=models.Q(state="active"),
                name="silver_rulepack_one_active",
            ),
        ]

    def __str__(self):
        return f"{self.source} rules no. {self.number}"


class NameChoice(models.Model):
    """What someone said a name the rules don't know is. See review.py and docs/NAMES.md."""

    family = models.CharField(max_length=10)  # "lfr" or "lgbf"
    code = models.CharField(max_length=50)  # the return, or the LGBF's file
    kind = models.CharField(max_length=10)  # "services", "lines", "column" or "council"
    name = models.CharField(max_length=500)
    action = models.CharField(max_length=10)  # "same", "new" or "ignore"
    target = models.CharField(max_length=200, blank=True)  # what it is, or a new item's id
    title = models.CharField(max_length=200, blank=True)  # for something new
    totals = models.JSONField(default=list)  # the totals something new counts in
    settled = models.BooleanField(default=False)  # completed from the files, so it's used
    error = models.CharField(max_length=500, blank=True)
    decided_by = models.CharField(max_length=150, blank=True)
    decided_at = models.DateTimeField(auto_now=True)
    # The collector settled it, because the publisher's guidance says so in these words.
    evidence = models.CharField(max_length=1000, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["family", "code", "kind", "name"], name="silver_namechoice_once"
            )
        ]

    def __str__(self):
        return f"{self.name}: {self.action} {self.target}"


class NotFromGuidance(models.Model):
    """A name someone took back after the guidance settled it, so a person decides it now."""

    code = models.CharField(max_length=50)
    kind = models.CharField(max_length=10)
    name = models.CharField(max_length=500)

    def __str__(self):
        return self.name


class PdfText(models.Model):
    """The text of a saved PDF, by page. Kept because reading one takes seconds."""

    sha256 = models.CharField(max_length=64, unique=True)
    pages = models.JSONField()

    def __str__(self):
        return f"{self.sha256[:12]}: {len(self.pages)} pages"


class NameReview(models.Model):
    """The names one council spending workbook raises, with what they might be."""

    source = models.CharField(max_length=50, unique=True)
    questions = models.JSONField()
    made_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.source


class RuleDraft(models.Model):
    """Only in the collector: rules it has drafted, waiting for a person. See drafts.py."""

    class State(models.TextChoices):
        WAITING = "waiting"
        ASKED = "asked"  # to make them
        HANDED = "handed"  # to open a pull request as they are, for Claude to finish
        FAILED = "failed"  # made, but the tests found problems
        OFFERED = "offered"  # a pull request is open
        CHANGED = "changed"  # a choice was undone, so look again

    family = models.CharField(max_length=10, unique=True)
    number = models.PositiveIntegerField()
    signature = models.CharField(max_length=64)
    state = models.CharField(max_length=10, choices=State.choices, default=State.WAITING)
    findings = models.JSONField(default=list)
    questions = models.JSONField(default=list)  # the LGBF's. Council spending's are NameReviews
    problems = models.JSONField(default=list)
    url = models.URLField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.family} no. {self.number}: {self.state}"


class SourceTable(models.Model):
    """One table of a source read whole by its pack (`tidy.py`, `datasets.py`): what it holds.

    The catalogue behind the data map: each table's breakdowns, measures and periods.
    """

    source = models.CharField(max_length=30)  # such as phs
    key = models.CharField(max_length=80, unique=True)  # such as phs.child_development
    title = models.CharField(max_length=200)
    about = models.TextField(blank=True)
    dims = models.JSONField(default=dict)  # {id: {title, values, totals}}
    measures = models.JSONField(default=dict)  # {id: {title, unit}}
    period_kind = models.CharField(max_length=20, blank=True)  # financial, month, calendar...
    lgbf_year = models.CharField(max_length=20, blank=True)  # the rule linking it to LGBF years
    pack_number = models.PositiveIntegerField(default=0)
    row_count = models.PositiveIntegerField(default=0)
    built_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.key


class SourceValue(models.Model):
    """One figure, or text, from a source table: an area, a period, a measure and breakdowns.

    `period` is the source's own (2024, 2024-25, 2026-10). `lgbf_year` is the LGBF year it's
    compared with, by the table's proved rule, or blank: never show it as the source's period.
    """

    table = models.ForeignKey(SourceTable, on_delete=models.CASCADE, related_name="values")
    area = models.CharField(max_length=120)  # the LGBF's name for a council
    area_type = models.CharField(max_length=20)
    area_code = models.CharField(max_length=12, blank=True)
    period = models.CharField(max_length=10)
    lgbf_year = models.CharField(max_length=7, blank=True)
    measure = models.CharField(max_length=60)
    dims = models.JSONField(default=dict)
    value = models.FloatField(null=True)
    text = models.TextField(blank=True)
    flag = models.CharField(max_length=10, blank=True)  # a no-figure symbol, such as z or [c]

    class Meta:
        indexes = [
            models.Index(fields=["table", "measure", "area"], name="silver_value_measure"),
            models.Index(fields=["area", "lgbf_year"], name="silver_value_area"),
        ]

    def __str__(self):
        return f"{self.table_id} {self.area} {self.period} {self.measure}"


class SourceRevision(models.Model):
    """A figure a newer version of a source's file changed (user's pick: revisions for every
    source). Found when the table is rebuilt from the new version (datasets.py); differences of
    rounding alone aren't revisions, nor is a figure that appears where there was none."""

    table = models.ForeignKey(SourceTable, on_delete=models.CASCADE, related_name="revisions")
    area = models.CharField(max_length=120)
    period = models.CharField(max_length=10)
    measure = models.CharField(max_length=60)
    dims = models.JSONField(default=dict)
    before = models.FloatField()
    after = models.FloatField(null=True)  # none: the figure was taken away
    found_at = models.DateTimeField()
    snapshot = models.ForeignKey("bronze.Snapshot", on_delete=models.PROTECT, null=True)

    class Meta:
        ordering = ["-found_at", "area", "period", "measure"]
        indexes = [models.Index(fields=["table", "area"], name="silver_revision_area")]

    def __str__(self):
        return f"{self.table_id} {self.area} {self.period} {self.measure}"


class SourceCheck(models.Model):
    """A source's figures last used to rebuild LGBF indicators, and where they differ."""

    source = models.CharField(max_length=30, unique=True)
    checked_at = models.DateTimeField()
    compared = models.JSONField(default=dict)  # {indicator: {year: councils compared}}
    differences = models.JSONField(default=list)  # [{indicator, year, council, source, lgbf}]

    def __str__(self):
        return f"{self.source}: {len(self.differences)} differences"
