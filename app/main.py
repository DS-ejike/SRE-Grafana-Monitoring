import asyncio
import os
import random
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import FastAPI, Header, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from prometheus_client import Counter, Gauge, Histogram, CONTENT_TYPE_LATEST, generate_latest

app = FastAPI(title="Observed Portfolio App", version="2.0.0")

SLO_ENDPOINTS = {"/", "/work"}
FAILURE_MODES = ("none", "latency", "errors", "saturation", "unavailable")
FAILURE_INJECTION_KEY = os.getenv("FAILURE_INJECTION_KEY", "local-lab-only")
WORKER_CAPACITY = int(os.getenv("WORKER_CAPACITY", "4"))
WORKER_POOL = asyncio.Semaphore(WORKER_CAPACITY)

REQUEST_COUNT = Counter(
    "app_http_requests_total",
    "Total HTTP requests",
    ["method", "endpoint", "http_status", "slo_eligible"],
)
REQUEST_LATENCY = Histogram(
    "app_http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint", "slo_eligible"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)
REQUESTS_IN_PROGRESS = Gauge(
    "app_http_requests_in_progress",
    "Current HTTP requests being processed",
    ["endpoint"],
)
BUSINESS_TRANSACTIONS = Counter(
    "app_business_transactions_total",
    "Simulated business transactions processed",
)
WORK_IN_PROGRESS = Gauge("app_work_in_progress", "Work requests currently using a worker")
WORK_QUEUE_DEPTH = Gauge("app_work_queue_depth", "Work requests waiting for a worker")
WORK_CAPACITY = Gauge("app_work_capacity", "Maximum concurrent work requests")
APP_READY = Gauge("app_ready_status", "Application readiness status. 1 is ready, 0 is not ready")
FAILURE_ACTIVE = Gauge(
    "app_failure_injection_active",
    "Whether a controlled failure mode is active",
    ["mode"],
)
FAILURE_INJECTIONS = Counter(
    "app_failure_injections_total",
    "Controlled failure injections",
    ["mode"],
)

WORK_CAPACITY.set(WORKER_CAPACITY)
APP_READY.set(1)
for failure_mode in FAILURE_MODES:
    FAILURE_ACTIVE.labels(mode=failure_mode).set(1 if failure_mode == "none" else 0)


class FailureRequest(BaseModel):
    mode: Literal["latency", "errors", "saturation", "unavailable"]
    duration_seconds: int = Field(default=300, ge=10, le=3600)
    latency_seconds: float = Field(default=1.0, ge=0.05, le=10.0)
    error_rate: float = Field(default=1.0, ge=0.0, le=1.0)
    saturation_work_seconds: float = Field(default=3.0, ge=0.1, le=30.0)


class FailureController:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state = self._default_state()

    @staticmethod
    def _default_state() -> dict:
        return {
            "mode": "none",
            "started_at": None,
            "ends_at": None,
            "latency_seconds": 0.0,
            "error_rate": 0.0,
            "saturation_work_seconds": 0.0,
        }

    def set(self, request: FailureRequest) -> dict:
        now = datetime.now(timezone.utc)
        with self._lock:
            self._state = {
                "mode": request.mode,
                "started_at": now,
                "ends_at": now + timedelta(seconds=request.duration_seconds),
                "latency_seconds": request.latency_seconds,
                "error_rate": request.error_rate,
                "saturation_work_seconds": request.saturation_work_seconds,
            }
            self._update_metrics(request.mode)
            FAILURE_INJECTIONS.labels(mode=request.mode).inc()
            return self.serialized()

    def clear(self) -> dict:
        with self._lock:
            self._state = self._default_state()
            self._update_metrics("none")
            return self.serialized()

    def get(self) -> dict:
        with self._lock:
            ends_at = self._state["ends_at"]
            if ends_at is not None and datetime.now(timezone.utc) >= ends_at:
                self._state = self._default_state()
                self._update_metrics("none")
            return dict(self._state)

    def serialized(self) -> dict:
        state = dict(self._state)
        for key in ("started_at", "ends_at"):
            if state[key] is not None:
                state[key] = state[key].isoformat()
        return state

    @staticmethod
    def _update_metrics(active_mode: str) -> None:
        for failure_mode in FAILURE_MODES:
            FAILURE_ACTIVE.labels(mode=failure_mode).set(1 if failure_mode == active_mode else 0)
        APP_READY.set(0 if active_mode == "unavailable" else 1)


FAILURES = FailureController()


def require_failure_key(x_failure_key: str | None) -> None:
    if x_failure_key != FAILURE_INJECTION_KEY:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid failure-injection key")


@app.middleware("http")
async def observe_requests(request: Request, call_next):
    endpoint = request.url.path
    if endpoint == "/metrics":
        return await call_next(request)

    started = time.perf_counter()
    REQUESTS_IN_PROGRESS.labels(endpoint=endpoint).inc()
    response_status = status.HTTP_500_INTERNAL_SERVER_ERROR
    try:
        response = await call_next(request)
        response_status = response.status_code
        return response
    finally:
        elapsed = time.perf_counter() - started
        eligible = "true" if endpoint in SLO_ENDPOINTS else "false"
        REQUESTS_IN_PROGRESS.labels(endpoint=endpoint).dec()
        REQUEST_COUNT.labels(
            method=request.method,
            endpoint=endpoint,
            http_status=str(response_status),
            slo_eligible=eligible,
        ).inc()
        REQUEST_LATENCY.labels(
            method=request.method,
            endpoint=endpoint,
            slo_eligible=eligible,
        ).observe(elapsed)


async def apply_common_failure() -> dict:
    failure = FAILURES.get()
    if failure["mode"] == "unavailable":
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Injected outage")
    if failure["mode"] == "latency":
        await asyncio.sleep(failure["latency_seconds"])
    if failure["mode"] == "errors" and random.random() < failure["error_rate"]:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Injected server error")
    return failure


@app.get("/")
async def root():
    await apply_common_failure()
    return {"message": "Observed app is running", "service": "portfolio-observed-app"}


@app.get("/health")
@app.get("/health/ready")
async def readiness():
    failure = FAILURES.get()
    if failure["mode"] == "unavailable":
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Application is not ready")
    return {"status": "ready"}


@app.get("/health/live")
async def liveness():
    return {"status": "alive"}


@app.get("/work")
async def work():
    failure = await apply_common_failure()
    work_seconds = failure["saturation_work_seconds"] if failure["mode"] == "saturation" else 0.05

    WORK_QUEUE_DEPTH.inc()
    await WORKER_POOL.acquire()
    WORK_QUEUE_DEPTH.dec()
    WORK_IN_PROGRESS.inc()
    try:
        await asyncio.sleep(work_seconds)
        BUSINESS_TRANSACTIONS.inc()
        return {"status": "processed", "worker_capacity": WORKER_CAPACITY}
    finally:
        WORK_IN_PROGRESS.dec()
        WORKER_POOL.release()


@app.get("/admin/failure")
async def get_failure(x_failure_key: str | None = Header(default=None)):
    require_failure_key(x_failure_key)
    state = FAILURES.get()
    for key in ("started_at", "ends_at"):
        if state[key] is not None:
            state[key] = state[key].isoformat()
    return state


@app.post("/admin/failure")
async def inject_failure(payload: FailureRequest, x_failure_key: str | None = Header(default=None)):
    require_failure_key(x_failure_key)
    return FAILURES.set(payload)


@app.delete("/admin/failure")
async def clear_failure(x_failure_key: str | None = Header(default=None)):
    require_failure_key(x_failure_key)
    return FAILURES.clear()


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
