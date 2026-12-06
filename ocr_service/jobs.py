"""In-process job manager: background execution, progress, cancellation,
idempotency keys. Single-process by design for the desktop service host."""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from .domain.models import DocumentResult, Job, JobStatus, ProcessingOptions, utcnow
from .pipeline import Pipeline
from .validation import Detected


class JobManager:
    def __init__(self, pipeline: Pipeline, max_workers: int = 2):
        self.pipeline = pipeline
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="analyzer")
        self._jobs: dict[str, Job] = {}
        self._cancel: dict[str, threading.Event] = {}
        self._idem: dict[str, str] = {}
        self._lock = threading.Lock()

    def find_idempotent(self, key: Optional[str]) -> Optional[Job]:
        if not key:
            return None
        with self._lock:
            jid = self._idem.get(key)
            return self._jobs.get(jid) if jid else None

    def submit(self, job_id: str, result: DocumentResult, data: bytes, detected: Detected,
               options: ProcessingOptions, idempotency_key: Optional[str] = None) -> Job:
        job = Job(job_id=job_id, document_id=result.document_id)
        ev = threading.Event()
        with self._lock:
            self._jobs[job_id] = job
            self._cancel[job_id] = ev
            if idempotency_key:
                self._idem[idempotency_key] = job_id

        def progress(stage: str, pct: float, msg: Optional[str]) -> None:
            with self._lock:
                job.stage = stage
                job.progress = round(pct, 1)
                job.message = msg
                job.updated_at = utcnow()
                if job.status == JobStatus.QUEUED:
                    job.status = JobStatus.RUNNING

        def work() -> None:
            res = self.pipeline.run(result, data, detected, options, progress, ev)
            with self._lock:
                job.status = res.status
                job.updated_at = utcnow()

        self._pool.submit(work)
        return job

    def get(self, job_id: str) -> Optional[Job]:
        with self._lock:
            j = self._jobs.get(job_id)
            return j.model_copy() if j else None

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            ev = self._cancel.get(job_id)
            job = self._jobs.get(job_id)
        if not ev or not job:
            return False
        if job.status in (JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.PARTIAL, JobStatus.CANCELLED):
            return False
        ev.set()
        return True

    def forget_document(self, document_id: str) -> None:
        with self._lock:
            for jid, j in list(self._jobs.items()):
                if j.document_id == document_id:
                    self._cancel[jid].set()
                    del self._jobs[jid]
                    del self._cancel[jid]
            for k, jid in list(self._idem.items()):
                if jid not in self._jobs:
                    del self._idem[k]

    def shutdown(self) -> None:
        for ev in self._cancel.values():
            ev.set()
        self._pool.shutdown(wait=True, cancel_futures=True)
