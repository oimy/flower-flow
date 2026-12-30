from datetime import timedelta

from airflow import DAG
from airflow.exceptions import AirflowSkipException
from airflow.sdk.definitions.decorators import task

from core.deployment.build.application.v2 import BuildApplicationV2
from lib.docker import DockerImage
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel
from lib.github.repository import GithubRepository

with DAG(dag_id="build_application_v2", catchup=False, schedule="*/10 * * * *", max_active_runs=1):
    @task(execution_timeout=timedelta(minutes=5))
    def claim() -> dict:
        flower_client = FlowerClient.from_connection()
        build_job: BuildJobModel | None = flower_client.build_jobs.poll_pending()
        if build_job is None:
            raise AirflowSkipException("no pending build jobs to start.")

        return {
            "build_job_dict": build_job.model_dump(mode="json"),
        }


    @task(execution_timeout=timedelta(hours=1))
    def build(build_job_dict: dict) -> dict:
        build_job = BuildJobModel.model_validate(build_job_dict)

        application = BuildApplicationV2.build(
            build_job=build_job,
            flower_client=FlowerClient.from_connection(),
            github_repository=GithubRepository.from_connection(),
            open_docker=DockerImage.open,
        )

        return {
            "build_job_dict": build_job.model_dump(mode="json"),
            "application_dict": application.model_dump(mode="json"),
        }


    @task(execution_timeout=timedelta(minutes=30))
    def push(build_job_dict: dict, application_dict: dict) -> int:
        build_job = BuildJobModel.model_validate(build_job_dict)
        application = ApplicationModel.model_validate(application_dict)

        BuildApplicationV2.push(
            build_job=build_job,
            application=application,
            flower_client=FlowerClient.from_connection(),
            open_docker=DockerImage.open,
        )

        return 0


    task_claim = claim()
    task_build = build(build_job_dict=task_claim['build_job_dict'])
    task_push = push(build_job_dict=task_claim['build_job_dict'], application_dict=task_build['application_dict'])

    # noinspection All
    task_claim >> task_build >> task_push
