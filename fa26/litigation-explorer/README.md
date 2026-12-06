# Municipal Litigation Explorer

Local search, maps, and docket evidence review.

From this directory, with the v3 analysis CSVs and `municipal_defendant_actions.csv` in `../data/analysis/` (v3 files under `v3/`):

```sh
python -m pip install -r requirements.txt
python build.py
python migrate_v3.py
python -m uvicorn app:app
```

Open `http://127.0.0.1:8000`. Run `python semantic.py` for the optional local embedding index.

| Files | Purpose |
| --- | --- |
| `build.py`, `migrate_v3.py` | Build SQLite search and evidence indexes |
| `app.py`, `index.html`, `app.js`, `style.css` | API and browser UI |
| `evidence.py`, `enrich_outcomes.py` | Interpret evidence and attribute outcomes |
| `retrieval.py`, `semantic.py`, `inference.py` | Search, ranking, and local models |
| `theme_maps.py`, `generate_geography.py` | Generate map assets |
| `test_v*.py`, `evaluate.py`, `benchmark_*` | Tests, review queues, and benchmarks |

See [data security](../../dataset-documentation/DATASETDOC.md).
