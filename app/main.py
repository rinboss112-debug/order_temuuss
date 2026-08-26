import logging

from fastapi import FastAPI, HTTPException, Query

from app.config import get_settings
from app.container import build_processor, build_repository

settings = get_settings()
logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
repository = build_repository(settings)
app = FastAPI(title="4Seller Order Manager", version="0.1.0")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "adapter": settings.fourseller_adapter, "temu_direct_access": False}


@app.post("/runs")
def run_orders() -> dict:
    try:
        return build_processor(settings, repository).run()
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"{type(exc).__name__}: {exc}") from exc


@app.get("/orders")
def list_orders(limit: int = Query(default=100, ge=1, le=1000)) -> list[dict]:
    return repository.list_orders(limit)


@app.get("/events")
def list_events(limit: int = Query(default=200, ge=1, le=2000),
                unique_key: str | None = None) -> list[dict]:
    return repository.list_events(limit, unique_key)


@app.post("/orders/retry")
def retry_order(unique_key: str = Query(min_length=1)) -> dict:
    if not repository.allow_manual_retry(unique_key):
        raise HTTPException(status_code=409, detail="Only REVIEW/ERROR orders can be retried")
    return {"unique_key": unique_key, "released": True,
            "note": "Print-job deduplication remains active"}
