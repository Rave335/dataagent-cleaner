"""Celery application configuration."""

from __future__ import annotations

import os

from celery import Celery

from backend.common.logger import get_logger
from backend.common.settings import get_settings

logger = get_logger("celery_app")
settings = get_settings()

broker_url = settings.celery_broker_url
result_backend = settings.celery_result_backend

app = Celery("dataagent", broker=broker_url, backend=result_backend)
celery_app = app

app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Asia/Shanghai",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=4,
    result_expires=3600,
    task_default_retry_delay=30,
    task_routes={
        "backend.tasks.cleaning_tasks.*": {"queue": "cleaning"},
        "backend.tasks.evolve_tasks.*": {"queue": "evolve"},
    },
    beat_schedule={
        "evolve-daily": {
            "task": "backend.tasks.evolve_tasks.run_evolution",
            "schedule": 86400.0,
            "args": (),
        },
        "graph-update-hourly": {
            "task": "backend.tasks.evolve_tasks.update_knowledge_graph",
            "schedule": 3600.0,
            "args": (),
        },
    },
)

app.autodiscover_tasks(["backend.tasks"])

logger.info("Celery app initialized with broker %s", broker_url)
