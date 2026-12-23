"""Which topic each source's tables belong to, and each source's short name for its label.

Topics are the LGBF's service areas, plus Population, with every source's tables in them: the LGBF
is one dataset among the others (user's request, 2026-12-22). A table is placed by the first rule
its key starts with. A new source needs its rules here; `test_every_shipped_table_has_a_topic`
says so.
"""

POPULATION = "Population"
RULES = (
    ("phs.child_development", "Children's Services"),
    ("phs.delayed_discharge", "Adult Social Care Services"),
    ("phs.integration", "Adult Social Care Services"),
    ("shr.", "Housing Services"),
    ("sepa.carbon", "Tackling Climate Change"),
    ("sepa.scotland_carbon", "Tackling Climate Change"),
    ("sepa.", "Environmental Services"),
    ("nrs.", POPULATION),
    ("nomis.", "Economic Development"),
    ("ashe.", "Economic Development"),
    ("desnz.", "Tackling Climate Change"),
    ("ccr.", "Tackling Climate Change"),
    ("ofcom.", "Economic Development"),
    ("dwp.", "Children's Services"),
    ("sds.", "Children's Services"),
    ("csw.", "Children's Services"),
    ("sch.", "Children's Services"),
    ("fpnc.", "Adult Social Care Services"),
    ("swf.", "Corporate Services"),  # beside CORP09 to CORP12
    ("pas.", "Economic Development"),  # beside ECON02 and ECON03
    ("ctx.", "Corporate Services"),  # beside CORP07
    ("shs.culture_", "Culture & Leisure Services"),  # beside C&L05a and C&L05c
    ("shs.engagement_", "Culture & Leisure Services"),
    ("shs.leisure_", "Culture & Leisure Services"),  # beside C&L05d
    ("shs.schools_", "Children's Services"),  # beside CHN10
    ("shs.health_", "Adult Social Care Services"),
    ("shs.councils_", "Corporate Services"),
    ("ci.", "Adult Social Care Services"),  # beside SW07; also children's day care and childminders
    ("hl.", "Housing Services"),
    ("pse.", "Corporate Services"),
    ("ndr.", "Economic Development"),  # business rates and their reliefs
)
SHORT = {
    "lgbf": "LGBF",
    "lfr": "Council spending returns",
    "phs": "Public Health Scotland",
    "shr": "Housing Regulator",
    "sepa": "SEPA",
    "nrs": "NRS",
    "nomis": "Nomis",
    "ashe": "Earnings survey",
    "desnz": "DESNZ",
    "ofcom": "Ofcom",
    "dwp": "DWP",
    "sds": "SDS",
    "csw": "Children's social work",
    "sch": "School statistics",
    "fpnc": "Free personal care",
    "swf": "Welfare Fund and housing payments",
    "pas": "Planning statistics",
    "ctx": "Council Tax collection",
    "shs": "Household survey",
    "ccr": "Climate reports",
    "hl": "Homelessness statistics",
    "pse": "Public sector employment",
    "ndr": "Non-domestic rates",
    "ci": "Care Inspectorate",
}


def topic_of(table_key: str) -> str:
    """The topic a table belongs to, or "" if no rule places it."""
    return next((topic for start, topic in RULES if table_key.startswith(start)), "")


def short(source: str) -> str:
    return SHORT.get(source, source.upper())
