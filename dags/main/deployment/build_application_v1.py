import logging
from pathlib import Path

import docker
from airflow import DAG
from airflow.exceptions import AirflowSkipException
from airflow.sdk.definitions.decorators import task
from docker.errors import ImageNotFound

from lib.docker.auth import DockerHook
from lib.docker.logging import DockerLogger
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel, BuildStep
from lib.github.repository import GithubRepository

log = logging.getLogger(__name__)

with DAG(dag_id="build_application_v1", catchup=False, schedule="*/10 * * * *"):
    @task
    def fetch_pending() -> dict | None:
        flower_client = FlowerClient.from_connection("api_flower")
        pending_jobs: list[BuildJobModel] = flower_client.build_jobs.get_pendings()

        job: BuildJobModel | None = None
        for candidate in sorted(pending_jobs, key=lambda x: x.created_at):
            try:
                flower_client.build_jobs.start(candidate.srl)
                job = candidate
                break
            except Exception as exc:
                log.warning("Failed to start build job srl=%s: %s", candidate.srl, exc)

        if job is None:
            raise AirflowSkipException("No pending build jobs to start.")

        application: ApplicationModel = flower_client.applications.get_application(
            srl=job.application_srl
        )

        return {
            "build_job_dict": job.model_dump(mode="json"),
            "application_dict": application.model_dump(mode="json"),
        }


    @task
    def build(payload: dict) -> None:
        job = BuildJobModel.model_validate(payload["build_job_dict"])
        application = ApplicationModel.model_validate(payload["application_dict"])
        client = FlowerClient.from_connection("api_flower")

        repo = GithubRepository.from_connection()
        download_dir_path: Path = repo.make_download_dir_path(application.project.name)
        try:
            download_result = repo.download(
                author=application.project.owner,
                name=application.project.name,
                branch=application.project.branch,
                path=download_dir_path,
            )
            log.info(download_result)
        except Exception as e:
            log.exception("download failed: %s", e)
            try:
                client.build_jobs.fail(
                    job_srl=job.srl,
                    reason=str(e)[:1000],
                )
            except Exception as status_exc:
                log.error(
                    "Failed to report ERROR status for job srl=%s: %s",
                    job.srl,
                    status_exc,
                )
            raise

        docker_hook = DockerHook()
        docker_url = docker_hook.url or 'unix://var/run/docker.sock'
        docker_api_client = docker.APIClient(docker_url)

        try:
            docker_api_client.ping()

            docker_user = docker_hook.user
            docker_api_client.login(
                username=docker_user.username,
                password=docker_user.access_token,
                registry="https://index.docker.io/v1/",
            )

            image_repo = f"oimd/{application.project.name}"
            full_tag = f"{image_repo}:{job.image_tag}"
            docker_logger = DockerLogger(log=log)

            client.build_jobs.progress(job_srl=job.srl, step=BuildStep.BUILD, message="")
            build_stream = docker_api_client.build(
                path=str(download_dir_path),
                dockerfile="Dockerfile",
                tag=full_tag,
                rm=True,
                pull=True,
                decode=True,
            )
            docker_logger.consume(build_stream)

            try:
                docker_api_client.inspect_image(full_tag)
            except ImageNotFound as inf:
                raise RuntimeError(f"no image is inspected: {full_tag}") from inf

            client.build_jobs.progress(job_srl=job.srl, step=BuildStep.PUSH, message="")
            push_stream = docker_api_client.push(
                repository=image_repo,
                tag=job.image_tag,
                stream=True,
                decode=True,
            )
            docker_logger.consume(push_stream)

            client.build_jobs.success(job.srl)

        except Exception as e:
            log.exception("Build job failed srl=%s: %s", job.srl, e)
            try:
                client.build_jobs.fail(
                    job_srl=job.srl,
                    reason=str(e)[:1000],
                )
            except Exception as status_exc:
                log.error(
                    "Failed to report ERROR status for job srl=%s: %s",
                    job.srl,
                    status_exc,
                )
            raise

        finally:
            try:
                docker_api_client.close()
            except Exception as e:
                log.error("Failed to close docker client: %s", e)
                pass


    build(fetch_pending())
