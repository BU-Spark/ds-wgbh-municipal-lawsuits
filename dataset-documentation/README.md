# Dataset documentation

This top-level folder follows Spark’s repository template and documents both DLS and MassCourts. **MassCourts data stays on the SCC; its documentation stays here in Git.** Paths below are relative to `fa26/` in the working checkout. See [data handling](DATASETDOC.md) and the [script reference](../fa26/README.md).

## DLS: municipal finances and population

**Source and collection.** We downloaded public Massachusetts Division of Local Services reports: [Schedule A General Fund](https://dls-gw.dor.state.ma.us/reports/rdPage.aspx?rdReport=ScheduleA.GenFund_MAIN) and [municipal population](https://dls-gw.dor.state.ma.us/reports/rdPage.aspx?rdReport=Socioeconomic.Population.population_main). `scripts/dls/download_dls.py` uses Playwright to export revenue and expenditure Excel workbooks for each fiscal year, producing 48 files for 2002–2025. Population for 2000–2024 was downloaded separately as one workbook. Inputs go in `data/raw/dls/`, with Schedule A files under `schedule_a/`.

**Processing.** `scripts/dls/combine_dls.py` combines revenue and expenditure records, reshapes population into municipality-year rows, and outer-joins by three-digit DOR code and year. It adds county information and quality flags while preserving reported financial values. Run `python fa26/scripts/dls/combine_dls.py` from the repository root.

| File | Contents |
| --- | --- |
| `data/processed/dls/municipal_finances_2002_2025.csv` | 8,424 municipality–fiscal-year rows: DOR code, municipality, fiscal year, and reported revenue/expenditure categories and totals. |
| `data/processed/dls/municipal_population_2000_2024.csv` | 8,775 municipality-year rows with annual population. |
| `data/analysis/municipal_panel_2000_2025.csv` | 9,126 rows covering 351 municipalities: DOR code, name, county, year, population, financial fields, `has_population`, `has_finances`, and `finance_zero_flag`. |
| `data/processed/dls/dls_data_quality.csv` | Issue-level records identifying municipality, year, affected field, value, and explanation. |

**Limitations.** Population uses calendar years; finances use fiscal years. Finances are missing for 2000–2001 and population for 2025. The documented quality report contains 13 municipality-years with zero revenue and expenditure totals and 80 negative financial values; these are flagged, not corrected.

## MassCourts: municipal litigation

**Source and collection.** The project extracts records from the existing MassCourtsPlus PostgreSQL database using authorized access (`DATABASE_URL` or `MASSCOURTS_DATABASE_URL`). The repository documents this extraction, not the upstream collection of the database. `scripts/masscourts/build_municipal_registry.py` classifies candidate parties from `parties_expanded_v3.csv`, matches them to DLS municipalities, and applies reviewed overrides. Validation scripts review uncertain matches and case context. `extract_municipal_cases.py` uses the matched party IDs to query `case_parties` and `cases`; subsequent scripts retrieve docket actions and judgment evidence.

**Processing.** Matched parties are grouped into municipality-case records, then linked to docket-derived outcomes. Litigation counts are aggregated by fiscal year (July–June) and joined to DLS by DOR code and year. A case involving multiple municipalities can appear once for each municipality.

| Files on the SCC | Contents |
| --- | --- |
| `data/processed/masscourts/versions/*/municipal_entities_{matched,review,excluded}.csv` | Party registry: IDs/names, entity type, municipality/DOR code, relationship, match status, reason, confidence, and procedural designation. |
| `municipal_case_parties.csv` | Municipal party-case associations: case identifiers/title/type, filing date, party ID/name/role, and match information. |
| `municipal_cases.csv` | One row per DOR code and case ID: case metadata, filing year, municipal party count/roles, and plaintiff/defendant/other/procedural flags. |
| `municipal_litigation_fy_2002_2025.csv`; `municipal_dispositions_fy_2002_2025.csv` | Municipality-level litigation counts by filing fiscal year and dispositions by disposition fiscal year, respectively. |
| `municipal_litigation_finances_2000_2025.csv` | Litigation counts joined to the DLS finance/population panel. |
| `data/analysis/v3/municipal_cases_v3.csv`; `municipal_litigation_finances_v3.csv` | Case-level outcome classifications, evidence and review flags; municipal-year counts, outcome counts, and defendant rates per 10,000 residents. |
| Outcome, monetary-award, payment-evidence, and validation CSVs | Docket events/text, inferred dispositions, monetary mentions, attribution evidence, and manual-review queues. These are intermediate/review outputs, not confirmed municipal payments. |

Core extracts and panel outputs normally sit under `data/processed/masscourts/`, including versioned/rebuild directories; analysis outputs sit under `data/analysis/`. See the script reference for overrides.

**Limitations.** Municipal matches and docket-based outcomes require review. FY 2002–2025 is an assumed analysis window, not proof of complete court coverage. Missing outcomes are unknown; a dollar amount or settlement mention does not establish that a municipality paid it.
