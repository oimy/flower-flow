import logging
from pathlib import Path
from typing import Callable

from lib.docker.image import DockerImage
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel, BuildStep
from lib.github.repository import GithubRepository

log = logging.getLogger(__name__)


def _handle_fail(flower_client: FlowerClient, job_srl: int, e: BaseException):
    log.exception("build job failed: srl=%s", job_srl)
    # 타임아웃의 메시지는 "Timeout, PID: 123"뿐이라 예외 이름을 함께 남깁니다.
    reason = str(e) if isinstance(e, Exception) else f"{type(e).__name__}: {e}"
    try:
        flower_client.build_jobs.fail(job_srl=job_srl, reason=reason[:1000])
    except Exception as se:
        log.exception(f"failed to update job status FAIL for {job_srl}, {se}")


def _handle_success(flower_client: FlowerClient, job_srl: int):
    log.info("build job success")
    try:
        flower_client.build_jobs.success(job_srl=job_srl)
    except Exception as se:
        log.exception(f"failed to update job status SUCCESS for {job_srl}, {se}")
        raise


class BuildApplicationV2:
    @staticmethod
    def build(
        build_job: BuildJobModel,
        flower_client: FlowerClient,
        github_repository: GithubRepository,
        open_docker: Callable[[], DockerImage],
    ) -> ApplicationModel:
        try:
            application = flower_client.applications.get_application(srl=build_job.application_srl)

            with open_docker() as docker_image:
                flower_client.build_jobs.progress(job_srl=build_job.srl, step=BuildStep.DOWNLOAD, message="")
                download_dir_path: Path = github_repository.make_download_dir_path(application.project.name)
                github_repository.download(
                    author=application.project.owner,
                    name=application.project.name,
                    branch=application.project.branch,
                    path=download_dir_path,
                )

                flower_client.build_jobs.progress(job_srl=build_job.srl, step=BuildStep.BUILD, message="")
                docker_image.build(
                    path=download_dir_path,
                    dockerfile=application.project.dockerfile_path,
                    repository=f"oimd/{application.project.name}",
                    tag=build_job.image_tag,
                )

            return application
        except BaseException as e:  # AirflowTaskTimeout은 Exception이 아니라 BaseException입니다.
            _handle_fail(flower_client=flower_client, job_srl=build_job.srl, e=e)
            raise

    @staticmethod
    def push(
        build_job: BuildJobModel,
        application: ApplicationModel,
        flower_client: FlowerClient,
        open_docker: Callable[[], DockerImage],
    ) -> None:
        try:
            with open_docker() as docker_image:
                flower_client.build_jobs.progress(job_srl=build_job.srl, step=BuildStep.PUSH, message="")
                docker_image.push(
                    repository=f"oimd/{application.project.name}",
                    tag=build_job.image_tag,
                )

            _handle_success(flower_client=flower_client, job_srl=build_job.srl)
        except BaseException as e:  # AirflowTaskTimeout은 Exception이 아니라 BaseException입니다.
            _handle_fail(flower_client=flower_client, job_srl=build_job.srl, e=e)
            raise
