# Fall 2026 pipeline

Run commands from `fa26`. Install dependencies with `python -m pip install -r requirements.txt`. For DLS downloads, install Chromium with `python -m playwright install chromium`. Database scripts require authorized credentials. See the [dataset docs](../dataset-documentation/README.md).

- `scripts/dls/` builds the municipal finance and population panel.
- `scripts/masscourts/` extracts cases, builds the municipal registry, and classifies outcomes.
- `scripts/validation/` audits registry matches and reviews docket outcomes.
- `visuals/` contains municipal defendant counts, population-adjusted rates, and empirical Bayes rates.
- [Litigation explorer](litigation-explorer/README.md) searches cases and docket evidence.

## Script reference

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

## Outcomes and payments

| Scripts in `scripts/masscourts/` | Purpose |
| --- | --- |
| `extract_case_outcomes.py`, `classify_municipal_outcomes.py`, `enrich_municipal_outcomes.py`, `integrate_municipal_outcomes.py` | Extract, classify, enrich, and join docket outcomes |
| `inspect_municipal_actions.py` | Inspect case actions |
| `classify_municipal_outcomes_v3.py`, `build_analysis_datasets.py`, `analyze_municipal_outliers.py` | Review resolution signals, build the case and fiscal-year panels, and flag exploratory outliers |
| `extract_municipal_judgement_text.py`, `classify_municipal_judgment_amounts.py`, `refine_municipal_judgments*.py` | Extract judgment evidence and refine monetary award classifications |
| `extract_municipal_payments.py`, `attribute_municipal_payments.py` | Extract payment mentions and build review queues |

The remaining validation scripts query party judgments, review and resolve case outcomes, finalize municipal validation, and check database connectivity.
