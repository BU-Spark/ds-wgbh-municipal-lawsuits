FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    GBH_DEVICE=cpu \
    HF_HOME=/app/models \
    HF_HUB_OFFLINE=1 \
    TRANSFORMERS_OFFLINE=1

WORKDIR /app
COPY requirements.lock /tmp/requirements.lock
RUN grep '^torch==' /tmp/requirements.lock > /tmp/torch.txt \
    && pip install --no-cache-dir -r /tmp/torch.txt --index-url https://download.pytorch.org/whl/cpu \
    && pip install --no-cache-dir -r /tmp/requirements.lock

COPY . .
ARG ASSET_ARCHIVE_URL
RUN python download_assets.py
RUN python verify_deployment.py

CMD ["sh", "-c", "python verify_deployment.py --assets-only && exec python -m uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
