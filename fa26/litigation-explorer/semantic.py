"""Local passage embeddings, preserving the existing index and passage IDs."""

from contextlib import closing
from pathlib import Path
import sqlite3
from threading import Lock
import numpy as np

from inference import LocalModel

BASE = Path(__file__).parent
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
_lock = Lock()


def build():
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL)
    with closing(sqlite3.connect(BASE / "explorer.sqlite")) as c:
        rows = c.execute("select rowid,text from search").fetchall()
    ids = np.array([r[0] for r in rows], dtype=np.int64)
    vectors = model.encode(
        [r[1] for r in rows],
        batch_size=64,
        normalize_embeddings=True,
        show_progress_bar=True,
    )
    np.savez(
        BASE / "semantic.npz",
        ids=ids,
        vectors=vectors.astype("float16"),
        stamp=(BASE / "explorer.sqlite").stat().st_mtime_ns,
    )


def encoder(device):
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL, device=device, local_files_only=True)


encoder_model = LocalModel(encoder)
_index = None


def retrieve_filtered(
    q, eligible, limit=350, per_case=5, threshold=0.2, diagnostics=None
):
    global _index
    with _lock:
        if _index is None:
            with np.load(BASE / "semantic.npz") as z:
                _index = {k: z[k] for k in ("ids", "vectors", "stamp")}
    if int(_index["stamp"]) != (BASE / "explorer.sqlite").stat().st_mtime_ns:
        raise ValueError("Embedding IDs no longer match explorer.sqlite")
    ids = _index["ids"]
    vectors = _index["vectors"]
    requested = np.fromiter(eligible, dtype=np.int64)
    positions = np.searchsorted(ids, requested)
    valid = positions < len(ids)
    positions = positions[valid]
    requested = requested[valid]
    positions = positions[ids[positions] == requested]
    if diagnostics is not None:
        diagnostics["eligible_embedding_passages"] = len(positions)
    if not len(positions):
        return []
    query = encoder_model.run("encode", q, normalize_embeddings=True).astype("float32")
    scores = np.empty(len(positions), dtype=np.float32)
    for start in range(0, len(positions), 50000):
        chunk = positions[start : start + 50000]
        scores[start : start + len(chunk)] = vectors[chunk].astype("float32") @ query
    matches = np.flatnonzero(scores >= threshold)
    order = matches[np.argsort(-scores[matches], kind="stable")]
    if diagnostics is not None:
        diagnostics["semantic_above_threshold"] = len(order)
        diagnostics["semantic_trace_above_threshold"] = (
            sum(
                eligible[int(ids[positions[i]])] == diagnostics.get("trace_case_id")
                for i in order
            )
            if diagnostics.get("trace_case_id")
            else None
        )
    from retrieval import diverse_hits

    return diverse_hits(
        (
            (int(ids[positions[i]]), float(scores[i]), eligible[int(ids[positions[i]])])
            for i in order
        ),
        limit,
        per_case,
        diagnostics,
        "semantic",
    )


if __name__ == "__main__":
    build()
