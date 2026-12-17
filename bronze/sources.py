"""The LGBF files on the Improvement Service's Spatial Hub.

Files are found by resource id, which stays the same when a file is replaced
or renamed. The dataset's CPOP files are a different framework, so they're left out.
"""

from dataclasses import dataclass

HOST = "data.spatialhub.scot"
DATASET_ID = "9a3728b4-49ea-40af-ab10-fc0305bace84"
PACKAGE_URL = f"https://{HOST}/api/3/action/package_show?id={DATASET_ID}"


@dataclass(frozen=True)
class Source:
    key: str
    title: str
    resource_id: str
    format: str = "csv"


SOURCES = (
    Source("lgbf_real", "Indicators, real terms", "7ba35197-7ca7-4477-a38b-01fd4180466b"),
    Source("lgbf_cash", "Indicators, cash", "77c2bc92-ad24-401c-8b53-2160cd12e287"),
    Source("lgbf_expenditure", "Expenditure", "84f2448e-94db-423b-937a-14dd6b0c3b38"),
    Source("lgbf_indicator_info", "Indicator information", "00845629-44d0-489e-8c5e-9f49ed6b19ce"),
    Source("lgbf_metadata", "Indicator metadata", "f79e1c75-f777-4a07-a704-1aca858a089f"),
    Source(
        "lgbf_changelog", "Published corrections", "1a49125e-e373-4171-ba2c-62f3bee42a76", "xlsx"
    ),
)
