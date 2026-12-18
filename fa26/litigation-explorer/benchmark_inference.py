"""Compare warmed local inference and complete search on the same workloads."""

import argparse
import json
import os
from statistics import median
import subprocess
import sys
import time

QUERY = "Police officers using excessive force during arrests"


def benchmark(device, repeats):
    import torch

    if device == "mps" and not torch.backends.mps.is_available():
        return {"requested_device": device, "available": False}
    if device == "cuda" and not torch.cuda.is_available():
        return {"requested_device": device, "available": False}

    from fastapi.testclient import TestClient
    from app import app
    from retrieval import rerank_model
    from semantic import encoder_model

    os.environ["GBH_DEVICE"] = device
    params = {"q": QUERY, "mode": "hybrid", "rerank_limit": 80, "include_broad": True}

    def measure(operation):
        started = time.perf_counter()
        value = operation()
        return round((time.perf_counter() - started) * 1000, 2), value

    with TestClient(app) as client:

        def search(batch):
            response = client.get(
                "/api/cases", params={**params, "rerank_batch_size": batch}
            )
            response.raise_for_status()
            return response.json()

        cold_ms, initial = measure(lambda: search(16))
        texts = [
            passage["text"] for row in initial["rows"] for passage in row["passages"]
        ]
        if not texts:
            raise RuntimeError("No docket evidence available for timing")
        pairs = [(QUERY, texts[index % len(texts)]) for index in range(80)]
        embed = lambda: encoder_model.run("encode", QUERY, normalize_embeddings=True)
        embed()
        results = {
            "requested_device": device,
            "available": True,
            "cold_api_ms": cold_ms,
            "query_embedding_median_ms": median(
                measure(embed)[0] for _ in range(repeats)
            ),
            "batch_sizes": {},
        }
        for batch in (4, 16, 32, 64):

            def predict():
                return rerank_model.run(
                    "predict", pairs, batch_size=batch, show_progress_bar=False
                )

            predict()
            timings = [measure(lambda: search(batch)) for _ in range(repeats)]
            active = all(result["info"]["reranking_active"] for _, result in timings)
            results["batch_sizes"][batch] = {
                "cross_encoder_80_pairs_median_ms": median(
                    measure(predict)[0] for _ in range(repeats)
                ),
                "warm_api_median_ms": median(elapsed for elapsed, _ in timings),
                "api_reranker_active": active,
            }
        results.update(
            encoder_device=encoder_model.device,
            reranker_device=rerank_model.device,
            encoder_fallback=encoder_model.fallback,
            reranker_fallback=rerank_model.fallback,
        )
        return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--device", choices=("cpu", "mps", "cuda"))
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.device:
        print(json.dumps(benchmark(args.device, args.repeats)))
    else:
        for device in ("cpu", "mps"):
            subprocess.run(
                [
                    sys.executable,
                    __file__,
                    "--device",
                    device,
                    "--repeats",
                    str(args.repeats),
                ],
                check=True,
            )
