from airflow import DAG
from airflow.exceptions import AirflowSkipException
from airflow.sdk.definitions.decorators import task

from core.deployment.build.application.v2 import BuildApplicationV2
from lib.docker import DockerImage
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel
from lib.github.repository import GithubRepository

with DAG(dag_id="build_application_v2", catchup=False, schedule="*/10 * * * *"):
    @task
    def claim() -> dict:
        flower_client = FlowerClient.from_connection()
        build_job: BuildJobModel | None = flower_client.build_jobs.poll_pending()
        if build_job is None:
            raise AirflowSkipException("no pending build jobs to start.")

        return {
            "build_job_dict": build_job.model_dump(mode="json"),
        }


    @task
    def build(build_job_dict: dict) -> dict:
        build_job = BuildJobModel.model_validate(build_job_dict)

        flower_client = FlowerClient.from_connection()
        application = flower_client.applications.get_application(srl=build_job.application_srl)
        github_repository = GithubRepository()

        with DockerImage.open() as docker_image:
            BuildApplicationV2.build(
                build_job=build_job,
                application=application,
                flower_client=flower_client,
                github_repository=github_repository,
                docker_image=docker_image,
            )

        return {
            "build_job_dict": build_job.model_dump(mode="json"),
            "application_dict": application.model_dump(mode="json"),
        }


    @task
    def push(build_job_dict: dict, application_dict: dict) -> int:
        build_job = BuildJobModel.model_validate(build_job_dict)
        application = ApplicationModel.model_validate(application_dict)

        flower_client = FlowerClient.from_connection()

        with DockerImage.open() as docker_image:
            BuildApplicationV2.push(
                build_job=build_job,
                application=application,
                flower_client=flower_client,
                docker_image=docker_image,
            )

        return 0


    task_claim = claim()
    task_build = build(build_job_dict=task_claim['build_job_dict'])
    task_push = push(build_job_dict=task_claim['build_job_dict'], application_dict=task_build['application_dict'])

    # noinspection All
    task_claim >> task_build >> task_push
