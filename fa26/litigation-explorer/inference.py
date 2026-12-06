"""Local model loading and runtime device fallback."""

import os
from threading import Lock


def device_order():
    requested = os.environ.get("GBH_DEVICE", "auto").lower()
    if requested not in ("auto", "cpu", "mps", "cuda"):
        raise ValueError("GBH_DEVICE must be auto, cpu, mps, or cuda")
    if requested == "cpu":
        return ["cpu"]
    import torch

    available = {
        "cuda": torch.cuda.is_available(),
        "mps": torch.backends.mps.is_available(),
    }
    return [
        name for name in available if requested in ("auto", name) and available[name]
    ] + ["cpu"]


class LocalModel:
    def __init__(self, factory):
        self.factory = factory
        self.model = None
        self.device = None
        self.fallback = None
        self.lock = Lock()

    def run(self, method, *args, **kwargs):
        with self.lock:
            devices = (
                [self.device, "cpu"]
                if self.model and self.device != "cpu"
                else (["cpu"] if self.model else device_order())
            )
            for device in devices:
                try:
                    if self.model is None or self.device != device:
                        self.model = self.factory(device)
                        self.device = device
                    return getattr(self.model, method)(*args, **kwargs)
                except Exception as error:
                    if device == "cpu":
                        raise
                    self.fallback = f"{device}: {error}"


def cross_encoder(device):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(
        "cross-encoder/ms-marco-MiniLM-L6-v2", device=device, local_files_only=True
    )
