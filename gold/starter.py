"""What a new notebook contains."""

CELLS = [
    {
        "kind": "text",
        "source": "This starts from your own clean data, including your indicator properties.\n"
        "Change anything you like, then run it. Whatever you save() becomes a dataset.",
    },
    {
        "kind": "code",
        "source": 'values = load("indicator_values", price_basis="real")\n'
        'indicators = load("indicators")\n'
        "values.head()",
    },
    {
        "kind": "code",
        "source": 'latest = values[values["is_latest"]]\n'
        'latest = latest[["code", "local_authority", "year", "value", "scot_rank"]]\n'
        "result = latest.merge(\n"
        '    indicators[["code", "title", "service_area", "committee"]], on="code"\n'
        ")\n"
        'save(result, "Latest results")\n'
        "result.head()",
    },
]
