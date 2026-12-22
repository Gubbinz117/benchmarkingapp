# 3. Care Inspectorate: every care service and its grades

Studied 2026-12-18. **Verdict: worth having as a dataset of its own, not as a rebuild of the LGBF.**
It doesn't reproduce CHN18 or SW07, but it says which services are behind a council's quality.

## Where
[Datastore](https://www.careinspectorate.scot/resources-data/data-and-statistics/datastore): one CSV (and the
same as Excel) of every registered service, about 10,500 rows and 117 columns. Now monthly, with a
31 March file listed for each year from 2015 except 2021 (22 March instead).

- Each release has its own page (`.../library/datastore-30-nov-2026`) linking to the file. **Page names aren't
  regular** (`30nov2025`, `31-august-2026`, `31-03-2025`) and one file sits in another folder, so follow
  the links from the Datastore page.
- Files are `YYMMDDdatastoreexternal.csv`, in Windows encoding (`cp1252`), not UTF-8.
- No licence is stated on the Datastore page. Name the Care Inspectorate as the source wherever it's shown.

## Proof: compared with the LGBF
The LGBF says it gets both figures "directly from the Care Inspectorate". Tested on the March files
for 2015, 2019, 2023, 2025 and 2026, against all 32 councils:

| Indicator | Closest rule | Exact | Average gap |
|---|---|---|---|
| SW07 adult care graded good or better | Adult services whose lowest grade is 4 or more, of those graded | 0 or 1 of 32 | 1.6 to 2.9 points |
| CHN18 funded early years graded good or better | The same for day care of children | 0 or 1 of 32 | 2.4 to 3.9 points |

- Counting individual grades, or only services inspected that year, is no better for SW07.
- CHN18 is about **funded** providers, and the file doesn't say which are funded.
- So **never show our figure as the LGBF's.** Call it "Services graded good or better (Care Inspectorate)".

## What it adds
- The services behind the score: type, provider, places, staff, size, lowest and highest grade.
- Grades by theme: wellbeing, care planning, setting, staff, leadership, and play and learning.
- Complaints upheld, enforcement and requirements for the last three years; date of last inspection.
- Council, private or voluntary; deprivation and data zone; health board and integration authority.
- **More recent than the LGBF:** monthly, against once a year.

## Watch out for
- **It holds personal details.** Manager names and email addresses for nearly every service, including
  2,653 childminders, who are named individuals working at home. See Bronze.
- Addresses are blank for every childminder and for 398 care homes. Don't try to fill them in.
- **Columns roll forward each year:** `Complaints_upheld_2627`, `first_date_2627`. Of 117 columns, 56 carry
  a year in their name. Grade columns also changed: `Quality_of_...` until some time after March 2019, then `KQ_...`;
  the March 2019 file has both.
- A blank grade means not graded yet, not a bad grade. 1,030 services have none.
- 1,541 services are registered as combined with another, so one inspection may count twice (not checked).
- Council is `outside Scotland` for 54 rows. Inspections text holds line breaks inside cells.

## Bronze
- Store the file exactly as published, including names, emails and phone numbers. **Decided by the user
  on 2026-12-18**, because the data is already public.
- Keep each 31 March file, plus the latest month.

## Silver
- `CareService`: one row per service and snapshot: number, name, manager, contact details, type, subtype, provider type, council, client group,
  places, staff, lowest grade, last inspection, status.
- `CareGrade`: service, snapshot, theme, grade (1 to 6). Keep the old and new themes apart.
- `CareEvent`: service, year, complaints, enforcements, requirements. Turns the year columns into rows.
- Leave out the recommendation and requirement text at first: long, and not needed for benchmarking.

## What people could make
- Which services pull a council's score down, and how long since they were inspected.
- Share graded good or better by provider type, against the family group.
- Registered places by type, and how they've changed since 2015.

## Size and effort
5 to 14 MB a file, 1 to 2.5 MB compressed. 13 files is about 25 MB. Effort: medium, mostly finding
files and turning year columns into rows.

## Removing someone's details
Asked for by the user on 2026-12-18. **Build it with this source, before the first file is loaded.**

1. An administrator finds the service by name or registration number, sees what's held, and confirms.
2. The app blanks that service's manager, email, phone and address, and its name if chosen, in **every** stored
   version: the bronze rows, the compressed originals and silver. Grades, type, places and council stay, so
   figures don't change.
3. The registration number goes on a **removal list**, applied to each new file before it's stored.
   Otherwise the next monthly file would bring the details back.
4. A log records who did it, when, and the registration number, never the details removed.

- This is the only exception to bronze being append-only. The database triggers must allow only this process,
  and only blanking. Test that every other edit is still refused.
- Keep the checksum of the file as downloaded, so a blanked original isn't mistaken for a new version.
- **Copies elsewhere:** saved datasets, notebook output, reports and PDFs may hold the details. List the ones that
  mention the service so their owners can rerun or delete them. Backups keep them until they're
  replaced (`BACKUP_KEEP`), and restoring one must apply the removal list again. Say so on the page.

## Decided by the user
- Keep names and contact details, as they're already public.
- Reuse terms aren't a concern, as a regulator publishes this through its data portal.

## As built (2026-12-22, not released)
- **Files:** `ci_datastore_<YYYYMM>`, found by `public.Monthly` from the Datastore page: every release whose link says
  "Datastore as at 30 November 2026" or "As at March 2018". 24 files: each March from 2015 (22 March in 2021), and every
  month since November 2025. Each CSV comes from the Care Inspectorate's own file store (`public.CI_FILES`).
- **Pack 1 (engine 12)**, registration numbers only, never names, managers or contacts:
  - `ci.services`: the newest month, a line per service: kind, subtype, provided by, client group, status; places,
    staff (whole-time equivalent), beds, lowest and highest grade, the six key questions' grades, SIMD decile and the
    last inspection. 96,745 values.
  - `ci.march_early` (2015 to 2020) and `ci.march` (since 2021): each service's places and lowest grade each March,
    split in two to stay small. 152,415 and 125,642 values. The old `Quality_of_...` grades aren't read yet.
  - 54 services `outside Scotland` stay apart (area type other). Columns renamed each year are ignored by `{year}`
    patterns; the complaints, enforcement and inspection columns aren't read yet.
- They're lists, so they sit in the data map, people's datasets and the API, not as charts on the council page.
  **Still to do:** a council summary (share graded good or better, by kind, as calculated medians), the complaints and
  requirements by year, and the old themes' grades.
- **Removing someone's details: built** (`bronze/removal.py`, Data → Removing someone's details), as designed above.
  The page shows what the newest file holds and asks whether the name and provider go too. The scheduler blanks every
  saved version within a minute (one line changes; the checksum stays the download's) and tells a linked collector.
  The database lets an original change only while `Blanking` holds a permit, only for `ci_` files, and only its
  content (bronze 0006). The clean tables never hold the details, so people's datasets, reports and PDFs don't either.
  If an older backup is restored, the page says to remove the service again.
- Never shared on GitHub (`share.NEVER`), even if `SHARE_HISTORY` names it.
