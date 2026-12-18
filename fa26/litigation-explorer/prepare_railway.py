from pathlib import Path
import hashlib
import importlib.metadata as metadata
import json
import os
import shutil
import sys
import tempfile
import numpy as np
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

BASE = Path(__file__).resolve().parent
FILES = (
    "Dockerfile", "requirements.txt", "app.py", "auth.py", "app.js",
    "index.html",
    "style.css", "evidence.py", "enrich_outcomes.py", "retrieval.py",
    "inference.py", "semantic.py", "explorer.sqlite", "explorer_v3.sqlite",
    "municipalities.geojson", "maps/municipal_defendant_counts.html",
    "maps/municipal_defendant_rates.html", "semantic.npz", "verify_deployment.py", "download_assets.py",
)


def main():
    missing = [name for name in FILES if not (BASE / name).is_file()]
    if missing:
        sys.exit("Missing deployment files: " + ", ".join(missing))
    with np.load(BASE / "semantic.npz") as index:
        stamp = int(index["stamp"])
    if stamp != (BASE / "explorer.sqlite").stat().st_mtime_ns:
        sys.exit("Semantic index does not match the local database; rebuild it first.")
    destination = Path(tempfile.mkdtemp(prefix="municipal-explorer-railway-"))
    for name in FILES:
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(BASE / name, target)
    cache = Path(os.environ.get("HF_HUB_CACHE", Path(os.environ.get("HF_HOME", Path.home() / ".cache/huggingface")) / "hub"))
    revisions = {}
    for model in ("sentence-transformers/all-MiniLM-L6-v2", "cross-encoder/ms-marco-MiniLM-L6-v2"):
        folder = "models--" + model.replace("/", "--")
        source = cache / folder
        revision = (source / "refs/main").read_text().strip()
        target = destination / "models/hub" / folder
        (target / "refs").mkdir(parents=True)
        (target / "refs/main").write_text(revision)
        shutil.copytree(source / "snapshots" / revision, target / "snapshots" / revision)
        revisions[model] = revision
    # Pin the installed dependency closure, excluding unselected optional extras.
    pending = [line.strip() for line in (BASE / "requirements.txt").read_text().splitlines() if line.strip()]
    pinned = {}
    while pending:
        requirement = Requirement(pending.pop())
        if requirement.marker and not requirement.marker.evaluate({"extra": ""}):
            continue
        name = canonicalize_name(requirement.name)
        if name in pinned:
            continue
        package = metadata.distribution(name)
        pinned[name] = package.version
        pending.extend(package.requires or [])
    (destination / "requirements.lock").write_text("\n".join(f"{name}=={version}" for name, version in sorted(pinned.items())) + "\n")
    from fastapi.testclient import TestClient
    import app
    from verify_deployment import SEARCH_PARAMS, signature
    reference = {}
    with TestClient(app.app) as client:
        for mode in ("keyword", "semantic", "hybrid"):
            response = client.get("/api/cases", params={**SEARCH_PARAMS, "mode": mode})
            response.raise_for_status()
            data = response.json()
            if data["info"]["semantic_error"] or (mode == "hybrid" and not data["info"]["reranking_active"]):
                sys.exit(f"Local {mode} search is unhealthy; refusing to package degraded behavior.")
            reference[mode] = signature(data)
    (destination / "search-reference.json").write_text(json.dumps(reference, indent=2))
    docker = destination / "Dockerfile"
    docker.write_text(docker.read_text().replace("python:3.12-slim", f"python:{sys.version_info.major}.{sys.version_info.minor}-slim"))
    # Keep the large index locally for validation, but transfer it via S3.
    (destination / ".gitignore").write_text("semantic.npz\n")
    files = {}
    for path in sorted(destination.rglob("*")):
        if path.is_file():
            with path.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            files[str(path.relative_to(destination))] = digest
    (destination / "deployment-manifest.json").write_text(json.dumps({"files": files, "database_mtime_ns": stamp, "models": revisions}, indent=2))
    print(destination)


if __name__ == "__main__":
    main()
