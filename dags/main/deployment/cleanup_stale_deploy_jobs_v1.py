import logging
from datetime import datetime, timezone, timedelta

from airflow import DAG
from airflow.sdk.definitions.decorators import task

from lib.flower.client import FlowerClient
from lib.flower.models.deploy_job import DeployJobModel

log = logging.getLogger(__name__)

with DAG(
    dag_id="cleanup_stale_deploy_jobs_v1",
    catchup=False,
    schedule="@hourly",
    start_date=datetime(2024, 1, 1),
):

    @task
    def cleanup_stale_jobs():
        flower_client = FlowerClient.from_connection("api_flower")
        progress_jobs: list[DeployJobModel] = flower_client.deploy_jobs.get_progress_jobs()

        now = datetime.now(timezone.utc)
        stale_threshold = timedelta(hours=1)

        for job in progress_jobs:
            modified_at = datetime.fromisoformat(job.modified_at)
            if modified_at.tzinfo is None:
                modified_at = modified_at.replace(tzinfo=timezone.utc)

            if now - modified_at > stale_threshold:
                flower_client.deploy_jobs.fail(
                    srl=job.srl,
                    reason=f"Job failed due to timeout. Running for over 1 hour (started at {job.modified_at})."
                )


    cleanup_stale_jobs()
