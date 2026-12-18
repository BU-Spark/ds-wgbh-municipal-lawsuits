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

## Deploy to Railway

This setup packages both SQLite databases, the complete semantic index, maps,
frontend, and exact cached encoder and reranker snapshots into one Docker
service. Keyword, semantic, and hybrid search are all included. Models load
offline. Python's major/minor version and the installed application dependency
versions are captured from the interpreter used to prepare the package.

From this directory, use the same Python environment as the working local app
(Python 3.11 or later) to prepare a dedicated upload folder. Both models must
already be cached. The final line printed is the folder path:

```sh
python prepare_railway.py
```

The folder contains only the application and required data assets, not the raw
research datasets, credentials, or review queues. It includes case-level records;
deploy it only to the project's approved destination. Keep it outside Git.
Regenerate the folder whenever code or data changes.

Install the CLI and log in:

```sh
brew install railway
railway login
```

Use the existing **WGBH Municipal-Lawsuits** project and `municipal-explorer`
service. For a new service, add an **Empty Service** and click **Deploy** in the
dashboard to apply its creation before uploading. From the prepared folder:

```sh
cd /path/printed/by/prepare_railway.py
railway link
```

The full package exceeds Railway's CLI upload limit. Create the private
`municipal-explorer-assets` bucket once in the same project (US East / `iad`).
Install `boto3` in a separate uploader environment or your tooling environment,
then run the helper from the repository, passing the prepared folder:

```sh
python -m pip install boto3
python upload_railway.py /path/printed/by/prepare_railway.py
```

The helper uploads the unchanged databases, index, maps, and models to the private bucket, sets a
24-hour signed download URL through stdin, and deploys the remaining package.
The Docker build downloads the assets, verifies every SHA-256, and includes them in
the final image. Running containers do not depend on the URL or bucket. Run the
helper again for future builds to refresh the URL; do not use a plain `railway up`
after the URL expires. Bucket credentials are never stored in the package.

Select the existing project and production environment when linking. Leave the
service's root directory at `/` and its build/start command overrides empty;
Railway detects the Dockerfile. The server listens on Railway's `PORT`.
No volume or separate database service is required for these read-only indexes.

Before generating a public domain, add both of these service variables in
Railway. Use a unique, randomly generated password and share it only through an
approved channel:

```text
BASIC_AUTH_USERNAME=<client username>
BASIC_AUTH_PASSWORD=<client password>
```

When both variables are set, HTTP Basic Authentication protects every route,
including the API, exports, documentation, and static assets. If only one is
set, the application refuses to start. Authentication is disabled when both are
unset so the existing local development workflow continues to work.

After deployment, open **Settings → Networking → Generate Domain**. The app
will prompt for the configured Basic Auth credentials. Treat Basic Auth as a
temporary access control and retain Railway's HTTPS endpoint; credentials are
only encoded, not encrypted, in the HTTP authorization header.

The package records SHA-256 hashes for every deployed file and local reference
results for the building-permit query in all three search modes. The image build
checks all hashes, restores the database's nanosecond timestamp only after hash
verification, then checks search counts, categories, and first-page ranking
against the local reference. Missing semantic retrieval or reranking fails the
build. Railway uses Linux CPU inference instead of macOS MPS; the reference
checks catch changes for this query, but are not a proof of identical floating
point results for every possible query.

For the building-permit query, production was verified at 415 unique cases
(30 strong, 153 related, 232 broad). The complete CSV contains the same records
and values as the local MPS run, but some relevance ordering differs. Running
the package locally with `GBH_DEVICE=cpu` produces the same CSV ordering as
Railway. Use CPU locally when checking exact ranking parity across environments.

Verify the homepage, a municipality filter, all search modes, a case detail,
CSV export, and both maps. `railway logs --service municipal-explorer` shows
runtime errors.

Optional local check, with Docker Desktop running, from the prepared folder:

```sh
docker build -t municipal-explorer .
docker run --rm -p 8000:8000 municipal-explorer
```

Open `http://localhost:8000`. The first build installs Python packages and runs
search parity checks, which may take several minutes. Model weights are copied
from your device rather than downloaded during the build.

See Railway's [CLI deployment guide](https://docs.railway.com/cli/deploying)
and [Dockerfile documentation](https://docs.railway.com/builds/dockerfiles).
