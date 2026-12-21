# Shared lookups

Added to as each source shows what it needs.

## Councils
- The LGBF uses names without codes. PHS publishes the codes, with dates, the partnership (HSCP) and
  the health board: [Council Area 2011 - 2019](https://www.opendata.nhs.scot/dataset/geography-codes-and-labels/resource/967937c4-8d67-4f39-974f-fd58c4acfda5)
  (44 rows) and [HSCP 2016 - 2019](https://www.opendata.nhs.scot/dataset/geography-codes-and-labels/resource/944765d7-d0d9-46a0-b377-abb3de51d08e).
  One small file gives most of this lookup, so load it as a source of its own.
- 36 codes for 32 councils: four councils changed code in 2018-19 boundary changes (Fife, Perth and
  Kinross, Glasgow, North Lanarkshire). Map **every** code to one council and ignore the dates.
- Five names differ from the official ones. LGBF: `Argyll & Bute`, `Dumfries & Galloway`,
  `Perth & Kinross`, `Edinburgh City`, `Eilean Siar`. PHS: `Argyll and Bute`, `Dumfries and Galloway`,
  `Perth and Kinross`, `City of Edinburgh`, `Na h-Eileanan Siar`.
- LFR sheet names: `City of Edinburgh`, `Na h-Eileanan Siar`, the rest as in the LGBF, with `&`.
- Care Inspectorate also has `outside Scotland` (54 rows): leave it out of council figures.
- Housing Regulator: `Stirling Council`, `Comhairle nan Eilean Siar`; years as `2025/2026`. Six councils own no homes.
- School workbooks use old Scottish Government council codes (Stirling `390`), and `Edinburgh City`, `Grant Aided`.
- **Clackmannanshire and Stirling share one health and social care partnership.** PHS integration figures are joint.
- `Orkney` alone in the Welfare Fund tables.
- Footnote letters in council names (`Angus (c-n)`, `Orkney Islands (c-n) *`): strip anything in brackets.
- Planning includes two national park authorities, which aren't councils.
- **Health boards share names with councils** (Highland, Fife) in NRS files. Match on the `S12` code or area type.
- HSCP is many-to-one: Clackmannanshire and Stirling share one. Never split its figures.

## Periods
| Source | Writes | LGBF year |
|---|---|---|
| PHS reviews | `2024/25` | `2024-25` |
| PHS delayed discharges | month `202610` | financial year, April to March |
| LFR | `2024-25` | same |
| SEPA waste | calendar year `2024` | `2024-25` |
| Claimants (Nomis) | month `2025-03` | March is the year's end: `2024-25` |
| DESNZ emissions | calendar year `2024` | `2024-25` |
| Ofcom broadband | data month `202607` | `2025-26` (the LGBF's choice varies; see 09) |
| School statistics | school or leaver year `2024-25`, or `2024/25` | the same year |
| ASHE low pay | survey year `2025` (April) | `2024-25` |
| NRS population | mid-year `2025` | `2025-26`, using the latest revision |

## Codes that aren't councils
- `S92000003`: Scotland.
- `RA2704`: no council recorded (PHS).
- blank with flag `:`: council not known or outside Scotland (PHS).
