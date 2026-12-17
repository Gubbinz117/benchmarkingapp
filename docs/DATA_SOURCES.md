# Public data behind the LGBF indicators

Where to go for more detail than the single LGBF figure: the breakdowns, the lower-level
geographies and the related measures behind each indicator. The sources are the ones named in
the publisher's metadata (`IndicatorMetadata.data_source`), checked by web search in December
2026. The links come from those searches. Nothing here has been downloaded or loaded into the app.

**Access:** API = can be queried directly. Bulk = CSV or Excel files with every council.
Tables = a yearly publication with Excel tables. Dashboard = view only. None = not public.

## The best ones to query

| Source | Access | Indicators | What it adds |
|---|---|---|---|
| Local Financial Returns (LFR), Scottish Local Government Finance Statistics | Bulk (Excel, yearly) | 22 cost indicators (below) | Every service's spending line by council: gross, income, net, staff costs, by sub-service |
| SEPA household waste | Bulk + interactive tables | ENV06 (and context for ENV01a, ENV02a) | Tonnes generated, recycled, composted, burned and landfilled, per person, carbon, by material, by council |
| Care Inspectorate datastore | Bulk (monthly CSV) | CHN18, SW07 | Every registered care service: council, type, sector, size and each graded theme (1 to 6) |
| Scottish Housing Regulator charter data | Bulk (all landlords, all years) | HSN01b, HSN02, HSN03, HSN04b, HSN05a | Every Annual Return on the Charter indicator, for councils and housing associations in the same area |
| Public Health Scotland open data (CKAN) | API | CHN17, SW08 | Child development by council and SIMD; delayed discharge bed days by council, month and reason |
| statistics.gov.scot | API (SPARQL) | Context for many | Population, SIMD, pupil numbers, council tax bands, housing and more, down to data zone |
| data.gov.scot (CKAN) | API | Several | Scottish Government and SEPA datasets, e.g. SHS council services, school leavers by data zone |
| Nomis (ONS) | API | ECON12a, ECON12b, ECON07 context | Claimant count by age, sex and ward; Annual Population Survey; business counts |
| DESNZ local authority greenhouse gas emissions | Bulk (CSV) | CLIM01, CLIM02 | Emissions by sector and sub-sector (industry, commercial, domestic, transport, land use) per council, 2005 on |
| Ofcom Connected Nations | Bulk (CSV) | ECON08 | Broadband coverage and speeds by council and by postcode |
| DWP Stat-Xplore | API (free key) | CHN24 | Children in low income families by council and ward, age and family type |

## By source

### Council finance: Local Financial Returns (LFR)
- **Indicators:** C&L01-04, CHN01-03, CHN08a, CHN08b, CORP01, ECON02, ECON06, ENV01a, ENV02a,
  ENV03a, ENV04a, ENV05, ENV05a, ENV05b, SW01, SW02, SW05. FINSUS06 uses them for its denominator.
- **Deeper data:** the full LFR workbooks are published by council with each edition of
  Scottish Local Government Finance Statistics (SLGFS). They give every service line: for example,
  education split into primary, secondary and early years; social work by client group and
  service; roads; and waste collection and disposal. Each line has employee costs, other costs,
  income and net, plus capital spending. That shows why a cost per unit is high: staff, contracts
  or lower income.
- **Links:** [LFR](https://www.gov.scot/publications/local-financial-return/),
  [SLGFS 2024-25](https://www.gov.scot/publications/scottish-local-government-finance-statistics-2024-25/pages/7--data-sources/),
  [finance statistics collection](https://www.gov.scot/collections/local-government-finance-statistics/).
- **Related:** [Council Tax collection statistics](https://www.gov.scot/publications/council-tax-collection-statistics-2025-26/pages/4/)
  (CORP07, from the Council Tax Receipts Return), with Excel tables by council.

### Waste: SEPA
- **Indicators:** ENV06. It also gives context for the waste costs ENV01a and ENV02a.
- **Deeper data:** household waste generated and managed by council, by year back to 2011:
  tonnes recycled, composted, burned and landfilled, per person, the carbon impact, and the
  material. The figures come from councils' WasteDataFlow returns.
- **Links:** [Household waste 2024 tables](https://shiny.data.gov.scot/sepa/waste/household.html),
  [quality report](https://shiny.data.gov.scot/sepa/waste/household-qr-2024.html),
  [data.gov.scot dataset](https://data.gov.scot/dataset/generation_and_management_of_household_waste),
  [SEPA household waste page](https://www.sepa.org.uk/environment/waste/waste-data/waste-data-reporting/household-waste-data/).

### Schools and young people: Scottish Government and SDS
- **School leavers** (CHN04-07, CHN11, CHN12a-f): the attainment and initial destinations
  supplementary tables break the figures down by council, SIMD, sex and more. School leavers by
  data zone is on data.gov.scot with an API.
  [Summary statistics](https://www.gov.scot/publications/summary-statistics-for-attainment-and-initial-leaver-destinations-no-8-2026-edition/pages/access-to-data-and-further-information/),
  [Educational attainment of school leavers](https://data.gov.scot/dataset/educational_attainment_of_school_leavers).
- **CfE levels** (CHN13a, CHN13b, CHN14a, CHN14b): supplementary tables, with Table 10 by
  council and SIMD back to 2016-17, and stage, sex, ASN, EAL and urban/rural nationally.
  [ACEL 2024-25](https://www.gov.scot/publications/achievement-of-curriculum-for-excellence-cfe-levels-2024-25/documents/).
- **Attendance and exclusions** (CHN19a, CHN20a): Scottish Government attendance, absence and
  exclusion statistics, by council.
  [Attendance](https://www.gov.scot/publications/school-attendance-and-absence-statistics/),
  [Exclusions](https://www.gov.scot/publications/school-exclusion-statistics/).
- **Looked-after pupils** (CHN19b, CHN20b): Education Outcomes for Looked After Children, with
  attendance, exclusions, attainment and destinations.
  [2024/25](https://www.gov.scot/publications/education-outcomes-for-looked-after-children-2024-25/pages/background/).
- **Participation 16-19** (CHN21): SDS Annual Participation Measure supplementary tables by
  council, age, sex, SIMD and ethnicity, and below council level, plus a Power BI report.
  [SDS APM](https://www.skillsdevelopmentscotland.co.uk/publications-statistics/statistics/annual-participation-measure).

### Children's social work and poverty
- **Looked after children and child protection** (CHN09, CHN22, CHN23): Children's Social Work
  Statistics, with tables by council in the supporting documents.
  [Collection](https://www.gov.scot/collections/childrens-social-work/),
  [Child protection 2024-25](https://www.gov.scot/publications/childrens-social-work-statistics-child-protection-2024-25/pages/key-points/).
- **Child poverty** (CHN24): DWP Children in Low Income Families on Stat-Xplore, by council and
  ward, with an API that needs a free key.
  [Stat-Xplore](https://stat-xplore.dwp.gov.uk/).
- **Early child development** (CHN17): PHS 27-30 month review by council, with SIMD and other
  breakdowns, as CSV and through the CKAN API.
  [Dataset](https://www.opendata.nhs.scot/dataset/27-30-month-review-statistics).
- **Early years quality** (CHN18): see the Care Inspectorate datastore below.

### Adult social care and health
- **Care Inspectorate datastore** (CHN18, SW07): a monthly CSV of every registered service,
  with council, type, sector, places and grades. Archives go back to 2017.
  [Datastore](https://www.careinspectorate.scot/resources-data/data-and-statistics/datastore).
- **Delayed discharges** (SW08): PHS bed days and census delays by council of residence, each
  month, with reason codes, as CSV and API. Also on data.gov.scot.
  [Dataset](https://www.opendata.nhs.scot/dataset/delayed-discharges-in-nhsscotland),
  [bed days by council](https://www.opendata.nhs.scot/dataset/delayed-discharges-in-nhsscotland/resource/513d2d71-cf73-458e-8b44-4fa9bccbf50a).
- **Readmissions and the other integration indicators** (SW06): PHS Core Suite of Integration
  Indicators, by partnership, as Excel. I found no open-data API for these.
  [Core suite](https://publichealthscotland.scot/publications/core-suite-of-integration-indicators).
- **Personal care** (SW03a, and the denominators of SW01 and SW05): Free Personal and Nursing
  Care statistics, with tables by council for care homes and care at home.
  [FPNC 2024-25](https://www.gov.scot/publications/free-personal-and-nursing-care-scotland-2024-25/documents).
- **Experience survey** (SW04b-e): Health and Care Experience Survey results by partnership.
  The LGBF uses a subset supplied directly.
  [HACE](https://www.gov.scot/collections/health-and-care-experience-survey/).

### Housing: Scottish Housing Regulator
- **Indicators:** HSN01b, HSN02, HSN03, HSN04b, HSN05a.
- **Deeper data:** the complete Annual Return on the Charter for every landlord, every year:
  repairs, gas safety, complaints, lets to homeless households, tenant satisfaction, rent levels
  and more. Housing associations in the same area make a natural comparison.
  [Statistical information](https://www.housingregulator.gov.scot/landlord-performance/statistical-information/),
  [comparison tool](https://housingregulator.gov.scot/comparison-tool).

### Satisfaction: Scottish Household Survey
- **Indicators:** C&L05a-d, CHN10, ENV07a, ENV07b.
- **Deeper data:** the SHS Data Explorer has local authority tables, and data.gov.scot has a
  "Local Authority Services and Performance" dataset with an API. Council samples are small, so
  the LGBF pools three years. The full survey data is available through the UK Data Service
  with registration.
  [How to get results](https://gov.scot/publications/scottish-household-survey-how-to-get-results/pages/data-sources-and-suitability),
  [dataset](https://data.gov.scot/dataset/local_authority_services_and_performance___scottish_household_survey/resource/189c7042-091d-4300-b959-323d6b964cd6).

### Economy
- **Claimants** (ECON12a, ECON12b): Nomis API, by age, sex and ward, monthly. Since January
  2026 it uses the April 2023 council boundaries.
  [Nomis note](https://nmweb.dur.ac.uk/articles/1462.aspx).
- **Low pay** (ECON07): ONS Annual Survey of Hours and Earnings, also on Nomis.
- **GVA** (ECON11): ONS regional GVA by local authority, with industry breakdowns.
- **Broadband** (ECON08): Ofcom Connected Nations, by council and postcode.
  [Data downloads 2026](https://www.ofcom.org.uk/phones-and-broadband/coverage-and-speeds/connected-nations-2026/data-downloads-2026).
- **Planning** (ECON03, and the denominator of ECON02): Planning Application Statistics, as
  Excel by authority and application type, quarterly and yearly.
  [Planning statistics](https://www.gov.scot/collections/planning-statistics/).
- **Not public as data:** ECON01, ECON05, ECON09 and ECON10 come from SLAED and COSLA. ECON04
  comes from the Procurement Hub, which needs a login.

### Climate
- **Area-wide emissions** (CLIM01, CLIM02): DESNZ local authority emissions, a CSV by sector and
  sub-sector from 2005. The NAEI has maps.
  [2005 to 2024](https://www.gov.uk/government/statistics/uk-local-authority-and-regional-greenhouse-gas-emissions-statistics-2005-to-2024),
  [NAEI maps](https://naei.energysecurity.gov.uk/data/maps/local-authorities).
- **The council's own emissions** (CLIM03-05): each council's Public Bodies Climate Change
  Duties report as a spreadsheet, with scope 1, 2 and 3, buildings, fleet and waste, from SSN.
  There is no single file for all councils.
  [SSN reporting](https://sustainablescotlandnetwork.org/resource/climate-change-reporting/).

### Benefits and welfare funds
- **Indicators:** CORP09-12.
- **Deeper data:** Scottish Welfare Fund statistics, with quarterly and yearly tables by council:
  applications, awards, amounts and reasons. There are also Discretionary Housing Payment
  statistics. Both are tables, not APIs.
  [SWF to March 2026](https://www.gov.scot/publications/scottish-welfare-fund-statistics-update-to-31-march-2026/pages/data-and-methodology/).

### Limited or not public
- **Roads condition** (ENV04b-e): the Scottish Road Maintenance Condition Survey comes from SCOTS.
  I found no public file for all councils; councils publish their own results in committee papers.
- **Street cleanliness** (ENV03c): Keep Scotland Beautiful's LEAMS has an interactive dashboard
  but no download.
  [LEAMS](https://keepscotlandbeautiful.org/environmental-services/leams).
- **Collected by the Improvement Service from councils:** CORP-ASSET01, CORP-ASSET02, CORP04,
  CORP06a, CORP06b, CORP08, FINSUS01-05. Partly public elsewhere:
  - Each council's audited annual accounts cover reserves and financing costs.
  - Councils publish their own gender pay gap reports (CORP03b, CORP03c).
- **The LGBF's own small-area profiles:** the Community Planning Outcomes Profile (CPOP) is in
  the Spatial Hub files the app already reads, but it is left out at the moment.

## Cross-cutting
- **Population:** NRS mid-year estimates, also on statistics.gov.scot.
- **Deprivation:** SIMD on statistics.gov.scot, by data zone.
- **statistics.gov.scot SPARQL endpoint:** `https://statistics.gov.scot/sparql` (Open Government
  Licence, no registration). Council areas are `S12` codes.
  [Querying with SPARQL](https://guides.statistics.gov.scot/article/22-querying-data-with-sparql).
- **CKAN APIs:** `https://api.data.gov.scot/api/3/action/...` and `https://www.opendata.nhs.scot`.
