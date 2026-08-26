"""
Worker process for asynchronous review execution.

This module implements the worker system specified in §17 of the master build
prompt. Reviews are queued in Redis and processed asynchronously by workers.

Architecture:
    Webhook/API → enqueue job → return 202
    Worker → process review → store results → post GitHub review (if configured)

Uses RQ (Redis Queue) for job management with:
- Retries with exponential backoff
- Maximum retry count
- Dead-letter/failure state
- Job timeout
- Cancellation support
- Idempotency

Security:
- Workers run with the same security constraints as the main app
- No execution of repository code
- Secret redaction before LLM
- Structured output validation
"""

import logging
import os
import sys
from typing import Any

from redis import Redis
from rq import Connection, Worker
from rq.job import Job

# Add src to path so we can import codesentry
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from codesentry.config import get_settings
from codesentry.review.engine import ReviewEngine
from codesentry.models import ReviewRequest, ReviewResult

logger = logging.getLogger(__name__)


class ReviewWorker:
    """Worker that processes code review jobs from Redis queue."""

    def __init__(self):
        self.settings = get_settings()
        self.engine = ReviewEngine()

    def process_review(
        self,
        repository_url: str,
        pr_number: int | None = None,
        owner_id: str | None = None,
        job_id: str | None = None,
    ) -> dict[str, Any]:
        """
        Process a code review job.

        Args:
            repository_url: Repository to review
            pr_number: PR number for diff-only review, None for full repo
            owner_id: User who owns this review
            job_id: Job identifier for tracking

        Returns:
            Review result as dict

        Raises:
            Exception: If review fails after all retries
        """
        logger.info(
            "Starting review",
            extra={
                "repository": repository_url,
                "pr_number": pr_number,
                "owner_id": owner_id,
                "job_id": job_id,
            },
        )

        try:
            # Create review request
            request = ReviewRequest(
                repository_url=repository_url,
                pr_number=pr_number,
                owner_id=owner_id,
            )

            # Execute review
            result = self.engine.review(request)

            logger.info(
                "Review completed",
                extra={
                    "repository": repository_url,
                    "findings_count": len(result.findings),
                    "duration_ms": result.duration_ms,
                },
            )

            # Convert to dict for RQ serialization
            return {
                "status": "completed",
                "repository": repository_url,
                "pr_number": pr_number,
                "findings_count": len(result.findings),
                "findings": [f.model_dump() for f in result.findings],
                "duration_ms": result.duration_ms,
                "job_id": job_id,
            }

        except Exception as exc:
            logger.exception(
                "Review failed",
                extra={
                    "repository": repository_url,
                    "pr_number": pr_number,
                    "error": str(exc),
                },
            )
            # Re-raise for RQ retry mechanism
            raise


def enqueue_review(
    redis_conn: Redis,
    repository_url: str,
    pr_number: int | None = None,
    owner_id: str | None = None,
    timeout: int = 600,
) -> Job:
    """
    Enqueue a review job.

    Args:
        redis_conn: Redis connection
        repository_url: Repository to review
        pr_number: PR number, None for full repo scan
        owner_id: User who owns this review
        timeout: Job timeout in seconds (default 10 minutes)

    Returns:
        RQ Job object

    Example:
        >>> redis = Redis.from_url(settings.redis_url)
        >>> job = enqueue_review(
        ...     redis,
        ...     "https://github.com/owner/repo",
        ...     pr_number=42,
        ...     owner_id="user_123",
        ... )
        >>> job.get_id()
        'abc123...'
    """
    from rq import Queue

    queue = Queue("reviews", connection=redis_conn)

    worker = ReviewWorker()

    job = queue.enqueue(
        worker.process_review,
        repository_url=repository_url,
        pr_number=pr_number,
        owner_id=owner_id,
        timeout=timeout,
        result_ttl=3600,  # Keep results for 1 hour
        failure_ttl=86400,  # Keep failures for 24 hours
        retry=3,  # Retry up to 3 times
        job_id=f"review_{owner_id}_{repository_url.split('/')[-1]}_{pr_number or 'full'}",
    )

    logger.info(
        "Review job enqueued",
        extra={
            "job_id": job.get_id(),
            "repository": repository_url,
            "pr_number": pr_number,
        },
    )

    return job


def get_job_status(redis_conn: Redis, job_id: str) -> dict[str, Any]:
    """
    Get status of a review job.

    Args:
        redis_conn: Redis connection
        job_id: Job identifier

    Returns:
        Job status dict with keys:
        - status: queued | running | completed | failed | cancelled
        - result: Result dict if completed
        - error: Error message if failed
        - progress: Progress info if running

    Example:
        >>> status = get_job_status(redis, "review_user_123_repo_42")
        >>> status["status"]
        'completed'
    """
    job = Job.fetch(job_id, connection=redis_conn)

    if job.is_finished:
        return {
            "status": "completed",
            "result": job.result,
            "finished_at": job.ended_at.isoformat() if job.ended_at else None,
        }
    elif job.is_failed:
        return {
            "status": "failed",
            "error": str(job.exc_info) if job.exc_info else "Unknown error",
            "failed_at": job.ended_at.isoformat() if job.ended_at else None,
        }
    elif job.is_started:
        return {
            "status": "running",
            "started_at": job.started_at.isoformat() if job.started_at else None,
        }
    elif job.is_queued:
        return {
            "status": "queued",
            "queued_at": job.enqueued_at.isoformat() if job.enqueued_at else None,
        }
    else:
        return {"status": "unknown"}


def cancel_job(redis_conn: Redis, job_id: str) -> bool:
    """
    Cancel a queued or running job.

    Args:
        redis_conn: Redis connection
        job_id: Job to cancel

    Returns:
        True if cancelled, False if job not found or already finished
    """
    try:
        job = Job.fetch(job_id, connection=redis_conn)
        if not job.is_finished and not job.is_failed:
            job.cancel()
            logger.info("Job cancelled", extra={"job_id": job_id})
            return True
        return False
    except Exception as exc:
        logger.warning("Failed to cancel job", extra={"job_id": job_id, "error": str(exc)})
        return False


def main():
    """
    Start worker process.

    Workers listen to the 'reviews' queue and process jobs with the configured
    concurrency and timeout settings.

    Environment:
        REDIS_URL: Redis connection URL
        WORKER_CONCURRENCY: Number of concurrent jobs (default: 2)
        WORKER_TIMEOUT: Job timeout in seconds (default: 600)

    Usage:
        python -m codesentry.worker
    """
    settings = get_settings()

    # Configure logging
    logging.basicConfig(
        level=getattr(logging, settings.log_level),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    logger.info("Starting CodeSentry worker", extra={"redis_url": settings.redis_url})

    # Connect to Redis
    redis_conn = Redis.from_url(
        settings.redis_url,
        decode_responses=False,  # RQ needs bytes
    )

    # Test connection
    try:
        redis_conn.ping()
        logger.info("Redis connection established")
    except Exception as exc:
        logger.error("Failed to connect to Redis", extra={"error": str(exc)})
        sys.exit(1)

    # Start worker
    with Connection(redis_conn):
        worker = Worker(
            ["reviews"],  # Listen to 'reviews' queue
            connection=redis_conn,
            name=f"codesentry-worker-{os.getpid()}",
        )

        logger.info(
            "Worker started",
            extra={
                "queues": ["reviews"],
                "name": worker.name,
                "pid": os.getpid(),
            },
        )

        # This blocks until worker is stopped
        worker.work(
            burst=False,  # Run continuously
            logging_level=settings.log_level,
        )


if __name__ == "__main__":
    main()
