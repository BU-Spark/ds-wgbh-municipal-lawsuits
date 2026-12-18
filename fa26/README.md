<h1 align="center">
  <br>
  <a href="https://www.bu.edu/spark/" target="_blank"><img src="https://www.bu.edu/spark/files/2023/08/logo.png" alt="BUSpark" width="200"></a>
  <br>
  GBH: MassCourts Municipal Lawsuits
  <br>
</h1>

<h4 align="center">How often Massachusetts cities and towns get sued, what happens when they do, and what it costs them. Built for the GBH News Center for Investigative Reporting and the Equity and Justice Unit.</h4>

<p align="center">
  <a href="#key-features">Key Features</a> |
  <a href="#how-to-use">How To Use</a> |
  <a href="#running-the-pipeline">Pipeline</a> |
  <a href="#project-description">Project Description</a> |
  <a href="#key-findings-fall-2026">Key Findings</a> |
  <a href="#data-locations">Data Locations</a> |
  <a href="#dashboard">Dashboard</a> |
  <a href="#handoff-notes-for-the-next-team">Handoff Notes</a>
</p>

> **Status (Fall 2026):** Statewide dataset built for all 351 MA cities and towns, lawsuits filed 2006–2024, with Gateway City comparisons, outlier flags and a Looker Studio dashboard. Payout amounts and federal (PACER) cases are not yet covered. See [Handoff Notes](#handoff-notes-for-the-next-team).

---

## Key Features

**What this project produces**
* A cleaned, case-level dataset of civil lawsuits filed against Massachusetts municipalities, with case type, disposition (trial / settlement / dismissal) and payout amounts where they can be found.
* A statewide analysis of litigation patterns: case-type mix, outcome rates, trends over time, and a comparison between Gateway Cities and the rest of the state.
* A deeper case-level analysis of municipalities chosen from the statewide findings and client feedback, with per-capita and per-budget comparisons and outlier flags.
* An internal dashboard (Google Looker Studio) with geographic and time views and links back to the underlying case and docket numbers, so reporters can fact-check.
* A [litigation explorer](fa26/litigation-explorer/README.md) for searching cases and docket evidence.
* A final report and presentation with a statistical summary of the findings.

**Repository structure**

```
ds-wgbh-municipal-lawsuits/
├── dataset-documentation/      # Dataset docs and field definitions
└── fa26/                       # Fall 2026 pipeline (run all commands from here)
    ├── Notebooks/
    │   ├── sambisha_data_analysis.ipynb        # DLS context: spending per resident and general-government share by town size (FY2010–2024)
    │   ├── sambisha_litigation_analysis.ipynb  # Housing court cases, Gateway Cities vs. similar-size cities (FY2018–2024)
    │   ├── MunicipalLitagationFYandFinances.ipynb # Exploring the financial data
    │   ├── MunicpalityData.ipynb # Looking at case types, comparing with Gateway Cities and looking at how per population changes the results
    │   ├── gateway_income_analysis.ipynb # Exploring the income Gateway City data
    │   ├── gateway_litigation_analysis.ipynb # Using keywords to further explore Mass Courts Data
    │   ├── mass_courts_exploratory_analysis.ipynb # Beginning exploration of Mass Courts Data
    │   ├── outcome_analysis.ipynb #Analyzing the outcomes of cases, classifying judgments, settlements, etc.
    ├── data/
    │   ├── raw/                # DLS downloads, MassCourts party candidates
    │   ├── processed/
    │   │   ├── dls/            # Finances, population, quality
    │   │   └── masscourts/     # Extracted cases, registry versions, validation
    │   └── analysis/           # Municipal DLS panel
    ├── scripts/
    │   ├── dls/                # Municipal finance and population panel
    │   ├── masscourts/         # Case extraction, municipal registry, outcomes
    │   └── validation/         # Registry match audits, docket outcome review
    ├── litigation-explorer/    # Case and docket search tool
    ├── visuals/                # Defendant counts, population-adjusted and empirical Bayes rates
    ├── sambisha_data_analysis.ipynb        # DLS context: spending per resident and general-government share by town size (FY2010–2024)
    ├── sambisha_litigation_analysis.ipynb  # Housing court cases, Gateway Cities vs. similar-size cities (FY2018–2024)
    └── requirements.txt
```

## How To Use

To clone and run this project you'll need <a href="https://git-scm.com" target="_blank">Git</a> and Python 3.10+.

```bash
# Clone this repository
$ git clone https://github.com/BU-Spark/ds-wgbh-municipal-lawsuits/
$ cd ds-wgbh-municipal-lawsuits/fa26

# Install dependencies
$ python -m pip install -r requirements.txt

# For DLS downloads, install Chromium
$ python -m playwright install chromium

# Download the data from the project Google Drive (see Data Locations)
# and place it in data/raw/ and data/processed/
```

Database scripts require authorized credentials, supplied through the `DATABASE_URL` or `MASSCOURTS_DATABASE_URL` environment variable. See the [dataset docs](dataset-documentation/README.md).

### Contributing

Create a new branch from `dev` and make your changes there.
See <a href="https://git-scm.com/docs/git-branch" target="_blank">git branch</a> and <a href="https://git-scm.com/docs/git-checkout" target="_blank">git checkout</a>.

```bash
# Create and check out a new branch if it doesn't exist
$ git checkout -b your-branch dev
```

Open a Pull Request to `dev` and add your PM and TPM as reviewers.

At the end of the semester, during project wrap-up, open a final Pull Request from `dev` to `main`.

## Running the Pipeline

Run all commands from `fa26`.

### Script reference

Built-in paths in the table resolve from `fa26`. Relative CLI paths resolve from the working directory.

| Script | Inputs | Outputs |
| --- | --- | --- |
| `scripts/dls/download_dls.py` | Public DLS report | `data/raw/dls/schedule_a/` |
| `scripts/dls/combine_dls.py` | `data/raw/dls/` | Finances, population, quality in `data/processed/dls/`; municipal panel in `data/analysis/` |
| `scripts/masscourts/build_municipal_registry.py` | Explicit CLI flags | Explicit `--output-dir` |
| `scripts/masscourts/extract_municipal_cases.py` | Explicit `--registry`, database environment variable | Explicit `--output-dir` (normally `data/processed/masscourts/`) |
| `scripts/masscourts/extract_case_context.py` | `validation/initial/municipal_entities_uncertain_researched.csv`, `DATABASE_URL` | `validation/case_context/municipal_entity_case_context.csv` |
| `scripts/masscourts/extract_municipal_entity_case_context.py` | Explicit `--input`, `DATABASE_URL` or `MASSCOURTS_DATABASE_URL` | `validation/case_context/municipal_entity_case_context.csv` by default, or `--output` |
| `scripts/masscourts/build_litigation_panel.py` | Extracted cases in `LITIGATION_REBUILD_DIR` (defaults to `data/processed/masscourts/`), municipal panel in `data/analysis/` | Litigation panel in `LITIGATION_REBUILD_DIR` |
| `scripts/merge_litigation_dls.py` | Municipal panel in `data/analysis/`, litigation panel in `LITIGATION_REBUILD_DIR` (defaults to `data/processed/masscourts/`) | Merged panel in `LITIGATION_REBUILD_DIR` |
| `scripts/plot_litigation_map.py` | Merged panel in `data/processed/` | `visuals/municipal_defendant_*.html` |
| `scripts/validation/validate_municipal_entities.py` | Original registry in `versions/v33/` | `validation/initial/` |
| `scripts/validation/validate_high_impact_entities.py` | Original registry in `versions/v33/`, extracted case parties | `validation/initial/` |
| `scripts/validation/apply_municipal_validation.py` | Review CSV or existing overrides in `validation/case_context/`, original registry in `versions/v33/` | Overrides in `validation/case_context/`; annotations in `validation/initial/` |
| `scripts/validation/audit_municipal_entities.py` | `versions/v33/` and `versions/v36/` under `--base` (defaults to `data/processed/masscourts/`) | `validation/v36_audit/` by default, or `--out` |
| `scripts/test.py` | Population in `data/processed/dls/` | Displays population charts |

All `validation/` and `versions/` paths in the table are beneath
`data/processed/masscourts/`. Initial validation continues to use v33, and the
audit compares v33 with v36. Neither step automatically selects a newer version.
The two case-context extraction scripts produce different schemas under the same
default filename; choose the extractor appropriate to your workflow.

### Build a registry

Build a registry into a new output directory:

```bash
python scripts/masscourts/build_municipal_registry.py \
  --candidates data/raw/parties_expanded_v3.csv \
  --municipalities data/analysis/municipal_panel_2000_2025.csv \
  --output-dir data/processed/masscourts/versions/rebuilt \
  --compare-dir data/processed/masscourts/versions/v33 \
  --overrides data/processed/masscourts/validation/case_context/municipal_entity_case_context_overrides.csv
```

The registry builder uses its current classification rules regardless of the
output folder name.

### Audit, build and merge

```bash
python scripts/validation/audit_municipal_entities.py
python scripts/masscourts/build_litigation_panel.py
python scripts/merge_litigation_dls.py
```

To build and merge a versioned extraction, run both steps from `fa26`:

```bash
LITIGATION_REBUILD_DIR=data/processed/masscourts/rebuild_v371 \
  python scripts/masscourts/build_litigation_panel.py
LITIGATION_REBUILD_DIR=data/processed/masscourts/rebuild_v371 \
  python scripts/merge_litigation_dls.py
```

A relative `LITIGATION_REBUILD_DIR` resolves from your current working directory.
The shared DLS panel always resolves from `fa26/data/analysis/`.

### Outcomes and payments

| Scripts in `scripts/masscourts/` | Purpose |
| --- | --- |
| `extract_case_outcomes.py`, `classify_municipal_outcomes.py`, `enrich_municipal_outcomes.py`, `integrate_municipal_outcomes.py` | Extract, classify, enrich, and join docket outcomes |
| `inspect_municipal_actions.py` | Inspect case actions |
| `classify_municipal_outcomes_v3.py`, `build_analysis_datasets.py`, `analyze_municipal_outliers.py` | Review resolution signals, build the case and fiscal-year panels, and flag exploratory outliers |
| `extract_municipal_judgement_text.py`, `classify_municipal_judgment_amounts.py`, `refine_municipal_judgments*.py` | Extract judgment evidence and refine monetary award classifications |
| `extract_municipal_payments.py`, `attribute_municipal_payments.py` | Extract payment mentions and build review queues |

The remaining validation scripts query party judgments, review and resolve case outcomes, finalize municipal validation, and check database connectivity.

## Project Description

GBH News' Investigations and Equity and Justice Unit wants to understand how often Massachusetts cities and towns get sued and what happens when they do, and to turn that into story-ready visualizations for the newsroom.

* Coverage starts with a broad statewide view of lawsuits against Massachusetts municipalities. The state's 26 Gateway Cities are a key comparison group, tied to GBH's "26 in 26" reporting. Municipalities chosen for deeper case-level analysis are guided by the statewide findings and client feedback, and may include towns outside the Gateway Cities.
* **Scope this semester:** all 351 Massachusetts cities and towns, lawsuits filed 2006–2024 (the years with complete court records).
* The team assembles and cleans a dataset covering lawsuit type, outcome (trial / settlement / dismissal) and payout values where available, sourced mainly from MassCourts. PACER may supplement this for federal civil rights and police misconduct suits, subject to access, cost and feasibility.

**Base questions**
1. What types of lawsuits are most commonly filed against MA cities and towns, and how does that mix differ between Gateway Cities and the rest of the state?
2. Of lawsuits filed, what share go to trial, settle, or get dismissed?
   - Does that pattern differ by case type?
   - Does it differ by municipality?
3. Where payout data is available, what do Gateway Cities pay in settlements and judgments, and how do they compare with each other?
4. Do Gateway Cities face a disproportionate share of lawsuits, or of particular case types, compared with the statewide pattern?
5. Which municipalities or case types stand out as outliers (unusually high litigation volume, high payout burden, or unusual outcome patterns)?

## Key Findings (Fall 2026)

| Question | Answer |
|---|---|
| What are towns sued for, and how do Gateway Cities differ? | Per resident, Gateway Cities face more government, injury and housing cases. |
| How do lawsuits end? | About 3 in 4 are dismissed. A "judgment" outcome does not mean the case went to trial. |
| Are Gateway Cities sued more? | No. In 2024 the rate was 1.2 per 10,000 residents for Gateway Cities vs. 1.4 for the rest of the state, so about the same. |
| Which towns stand out? | **Most suits:** Boston (3,835), Springfield (953), Worcester (760). **Highest per resident:** Cape Cod and Islands towns, led by Nantucket. **Unusual outcomes:** Malden resolves about half its cases through agreements for judgment. |
| What do Gateway Cities pay out? | Not answerable from court records; dollar amounts are rarely recorded. |

**Bottom line:** Most lawsuits against Massachusetts towns are dismissed, and Gateway Cities are sued at about the same rate as other towns, though more often for government, injury and housing cases. The stories are in the outliers, such as the Cape Cod and Islands towns and Malden.

**Client:** GBH News — Jenifer McKim (Senior Editor, Center for Investigative Reporting and Equity and Justice Unit), Liz Neisloss, Christopher Burrell.

**Tech stack:** Python, Playwright (DLS downloads), PyMuPDF (PACER PDFs), Google Looker Studio.

## Dashboard

* **Looker Studio dashboard:** <a href="https://datastudio.google.com/s/j6GV2wlT_d4">Looker Studio Dashboard</a>
* Data source(s) behind the dashboard:
  - MassCourts is on SCC
  - DLS is on Google Drive

## Data Locations

Full field definitions: <a href="dataset-documentation/README.md">Dataset Documentation</a>

* **MassCourts (held on SCC):**
  - Case-level parties, case type, filing date and docket text for 2006–2024, with individual cases by docket number.
  - Processed outputs live in `fa26/data/processed/masscourts/`.
* **DLS (Division of Local Services) Municipal Databank (held on Google Drive):**
  - Population and finance figures used for population and financial insights.
  - Raw downloads go in `fa26/data/raw/dls/`; processed outputs in `fa26/data/processed/dls/`; the municipal panel in `fa26/data/analysis/`.

## Handoff Notes for the Next Team

### What we did (Fall 2026)
* Pulled MassCourts records through a research API for all 351 MA cities and towns, lawsuits filed 2006–2024, and processed them on BU's SCC.
* Matched case parties to municipalities and kept only cases where the town is a defendant.
* Classified outcomes from docket text (dismissed / judgment / settled / agreement for judgment).
* Joined DLS population and finance data, computed lawsuits per 10,000 residents (towns with 10,000+ residents), and flagged outliers with the IQR method.
* Answered base questions 1, 2, 4 and 5 (see [Key Findings](#key-findings-fall-2026)). Question 3 (payouts) couldn't be answered from court records.
* Built the Looker Studio dashboard (see [Dashboard](#dashboard)), plus the final report and presentation.

### Known limitations
* **Payouts:** dollar amounts are rarely in court records, so payouts couldn't be measured.
* **Win or loss:** who won is unclear in 93% of cases.
* **Missing outcomes:** about a third of cases have no clear outcome.
* **Settlements are undercounted:** they're often recorded as dismissals or agreements for judgment.
* **Federal cases are missing:** civil rights and police suits are mostly filed in federal court, not MassCourts.
* **Seasonal towns:** rates use year-round population, so towns with large seasonal populations (like Nantucket) may look higher than they are.
* **Case types:** court categories describe the filing, not what the case was actually about.
* **Data entry:** court records depend on how clerks enter them, so a lot is unrecorded or inconsistent.

### Recommended next tasks
* **Get payout data.** Request town settlement records (public records requests to municipalities), starting with Gateway Cities and the outlier towns.
* **Add federal court data.** Search RECAP/CourtListener first (free) for civil rights and police misconduct suits naming MA municipalities, then decide with the client whether paid PACER pulls are worth it.
* **Dig into the outliers.** Look up individual cases in MassCourts for the outlier towns (Nantucket and other Cape Cod and Islands towns, Malden's agreements for judgment, Boston/Springfield/Worcester volume) to find the specific stories.
* **Improve outcome classification.** Reduce the roughly one-third of cases with no clear outcome, and separate real dismissals from cases that settled and were then dismissed.
* **Fix seasonal-population bias.** Try a seasonal or housing-unit-based denominator for Cape Cod and Islands towns.

**Fall 2026 team:** Varuni Gupta (PM), Jihyeon Yun (TPM), Reetom Gangopadhyay, Sambisha Godi, Christina Collazzo, Natalie Quintana.
