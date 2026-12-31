"""Celery background worker configuration with local thread-pool fallback."""

import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Any

from app.core.config import settings

logger = logging.getLogger(__name__)

celery_app = None
try:
    from celery import Celery

    celery_app = Celery(
        "devflow_ai",
        broker=settings.CELERY_BROKER_URL,
        backend=settings.CELERY_RESULT_BACKEND,
    )
    celery_app.conf.update(
        task_serializer="json",
        accept_content=["json"],
        result_serializer="json",
        timezone="UTC",
        enable_utc=True,
        task_track_started=True,
        task_acks_late=True,
    )
except ImportError:
    logger.warning("Celery not installed; falling back to local ThreadPoolExecutor.")

_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="devflow-worker")


def dispatch_background_task(fn: Callable[..., Any], *args: Any, **kwargs: Any) -> None:
    """Submit background work to Celery when enabled, otherwise run in local executor."""
    if settings.USE_CELERY and celery_app is not None and hasattr(fn, "delay"):
        fn.delay(*args, **kwargs)
    else:
        _executor.submit(fn, *args, **kwargs)
