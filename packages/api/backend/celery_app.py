import os

from celery import Celery

celery_app = Celery(
    "worker",
    broker=os.getenv("CELERY_BROKER_URL"),
    backend=os.getenv("CELERY_RESULT_BACKEND"),
    include=["tasks"],
)

celery_app.conf.update(
    task_routes={"correct_essay": {"queue": "correcoes"}},
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=180,
    task_time_limit=240,
    broker_connection_retry_on_startup=True,
)
