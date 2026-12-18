"""Fail the image build if any packaged data, model, or search feature is missing."""
import hashlib
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
SEARCH_PARAMS = {"q": "Town refusing to grant a building permit", "include_broad": "true"}


def signature(data):
    return {
        **{key: data[key] for key in ("total", "unique", "covered", "categories", "municipalities")},
        "ranked_rows": [[row["case_id"], row["municipality"]] for row in data["rows"]],
    }


def main():
    manifest = json.loads((BASE / "deployment-manifest.json").read_text())
    for name, expected in manifest["files"].items():
        with (BASE / name).open("rb") as stream:
            actual = hashlib.file_digest(stream, "sha256").hexdigest()
        if actual != expected:
            raise ValueError(f"Deployment file differs from local source: {name}")
    # Docker/archive transports may truncate nanosecond mtimes. Restore only
    # after verifying the exact database and index bytes against the manifest.
    database = BASE / "explorer.sqlite"
    os.utime(database, ns=(database.stat().st_atime_ns, manifest["database_mtime_ns"]))
    if "--assets-only" in sys.argv:
        print("Deployment assets verified; database timestamp restored", flush=True)
        return
    import app
    from fastapi.testclient import TestClient
    reference = json.loads((BASE / "search-reference.json").read_text())
    with TestClient(app.app) as client:
        for mode in ("keyword", "semantic", "hybrid"):
            response = client.get("/api/cases", params={**SEARCH_PARAMS, "mode": mode})
            response.raise_for_status()
            data = response.json()
            if data["info"]["semantic_error"] or (mode == "hybrid" and not data["info"]["reranking_active"]):
                raise ValueError(f"Search did not report healthy retrieval: {mode}")
            if signature(data) != reference[mode]:
                raise ValueError(f"{mode} search differs from local reference: {signature(data)}")
            print(f"Verified {mode} search matches local reference ({data['unique']} unique cases)", flush=True)
    print("All deployment hashes and search modes verified", flush=True)


if __name__ == "__main__":
    main()
