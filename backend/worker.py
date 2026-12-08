from celery import Celery
from prometheus_client import start_http_server
import os

from backend.config import settings
from backend.db import setup
from backend.jobs import process, purge

celery = Celery("speechsense", broker=settings.broker)
celery.conf.update(
    task_ignore_result=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    task_time_limit=7200,
    broker_transport_options={"visibility_timeout": 9000},
    beat_schedule={"purge-expired-recordings": {"task": "speechsense.purge", "schedule": 900.0}},
)

@celery.task(name="speechsense.process")
def process_recording(identifier: str):
    setup()
    process(identifier)

@celery.task(name="speechsense.purge")
def purge_expired():
    setup()
    purge()

if __name__ == "__main__":
    if os.getenv("SPEECH_WORKER_METRICS_PORT"):
        start_http_server(int(os.environ["SPEECH_WORKER_METRICS_PORT"]))
    celery.worker_main(["worker", "--pool=solo", "--loglevel=INFO"])

