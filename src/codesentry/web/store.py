"""In-memory scan job store.

Deliberately not a database. Findings are the most sensitive data this tool
handles — a scan result is a map of exactly where a repository's credentials are.
Persisting that turns a convenience feature into a high-value breach target, and
it means a leak outlives the process. So results live in RAM, are evicted after
`result_ttl_seconds`, and die with a restart.

If you later need durable history, store *counts and rule ids*, never excerpts.

Concurrency: scans are CPU- and subprocess-bound, so they run in a thread pool
bounded by `max_concurrent_scans`. Without that bound, a handful of concurrent
requests for large repositories exhausts memory and the box stops responding.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from enum import Enum

from codesentry.models import ScanResult


class JobStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    ERROR = "error"


@dataclass
class ScanJob:
    """One dashboard scan, from submission to result."""

    id: str
    label: str
    status: JobStatus = JobStatus.QUEUED
    stage: str = "queued"
    created_at: float = field(default_factory=time.monotonic)
    finished_at: float | None = None
    result: ScanResult | None = None
    error: str | None = None
    #: Supabase user id that started this scan. None in single-user local mode.
    #: The API checks this before returning findings, since the store is shared.
    owner_id: str | None = None
    #: Corresponding row in `public.scans`, when Supabase is configured.
    db_scan_id: str | None = None

    @property
    def age_seconds(self) -> float:
        return time.monotonic() - self.created_at

    @property
    def elapsed_seconds(self) -> float:
        end = self.finished_at if self.finished_at is not None else time.monotonic()
        return round(end - self.created_at, 1)

    def summary(self) -> dict[str, object]:
        """Status payload for polling. Excludes findings to keep it small."""
        payload: dict[str, object] = {
            "id": self.id,
            "label": self.label,
            "status": self.status.value,
            "stage": self.stage,
            "elapsed_seconds": self.elapsed_seconds,
        }
        if self.status is JobStatus.ERROR:
            payload["error"] = self.error
        if self.result is not None:
            payload["grade"] = self.result.grade
            payload["risk_score"] = self.result.risk_score
            payload["finding_count"] = len(self.result.findings)
            payload["counts"] = {s.value: n for s, n in self.result.counts().items()}
        return payload


class ScanStore:
    """Thread-safe job registry with TTL eviction."""

    def __init__(self, ttl_seconds: int = 3600, max_jobs: int = 200) -> None:
        self.ttl_seconds = ttl_seconds
        self.max_jobs = max_jobs
        self._jobs: dict[str, ScanJob] = {}
        self._order: deque[str] = deque()
        self._lock = threading.Lock()

    def create(self, label: str) -> ScanJob:
        job = ScanJob(id=uuid.uuid4().hex[:16], label=label)
        with self._lock:
            self._jobs[job.id] = job
            self._order.append(job.id)
            self._evict_locked()
        return job

    def get(self, job_id: str) -> ScanJob | None:
        with self._lock:
            self._evict_locked()
            return self._jobs.get(job_id)

    def update(self, job_id: str, **changes: object) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            for key, value in changes.items():
                if hasattr(job, key):
                    setattr(job, key, value)

    def recent(self, limit: int = 20) -> list[ScanJob]:
        with self._lock:
            self._evict_locked()
            ids = list(self._order)[-limit:]
            return [self._jobs[i] for i in reversed(ids) if i in self._jobs]

    def delete(self, job_id: str) -> bool:
        """Delete a specific job. Returns True if deleted, False if not found."""
        with self._lock:
            if job_id in self._jobs:
                del self._jobs[job_id]
                try:
                    self._order.remove(job_id)
                except ValueError:
                    pass  # Already removed
                return True
            return False

    def _evict_locked(self) -> None:
        """Drop expired jobs, then oldest-first if over capacity."""
        while self._order:
            oldest = self._order[0]
            job = self._jobs.get(oldest)
            if job is None:
                self._order.popleft()
                continue
            expired = job.age_seconds > self.ttl_seconds
            over_capacity = len(self._order) > self.max_jobs
            if not (expired or over_capacity):
                break
            self._order.popleft()
            self._jobs.pop(oldest, None)


class RateLimiter:
    """Fixed-window per-client limiter.

    A hosted scanner performs an outbound clone per request, so an unlimited
    endpoint is both a DoS on this box and a way to make it hammer a third party.
    """

    def __init__(self, limit_per_hour: int = 20) -> None:
        self.limit = limit_per_hour
        self._hits: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def check(self, client: str) -> tuple[bool, int]:
        """Return (allowed, seconds_until_retry)."""
        if self.limit <= 0:
            return True, 0
        now = time.monotonic()
        window = 3600.0
        with self._lock:
            hits = self._hits.setdefault(client, deque())
            while hits and now - hits[0] > window:
                hits.popleft()
            if len(hits) >= self.limit:
                return False, int(window - (now - hits[0])) + 1
            hits.append(now)
            if len(self._hits) > 10_000:  # bound memory against IP churn
                for key in [k for k, v in self._hits.items() if not v][:5000]:
                    self._hits.pop(key, None)
            return True, 0
