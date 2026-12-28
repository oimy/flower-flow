import logging
from pathlib import Path

from lib.docker.image import DockerImage
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel, BuildStep
from lib.github.repository import GithubRepository

log = logging.getLogger(__name__)


def _handle_fail(flower_client: FlowerClient, job_srl: int, e: Exception):
    log.error("download failed", e)
    try:
        flower_client.build_jobs.fail(job_srl=job_srl, reason=str(e)[:1000], )
    except Exception as se:
        log.error(f"failed to update job status FAIL for {job_srl}", se)
    raise


class BuildApplicationV2:
    @staticmethod
    def build(
        build_job: BuildJobModel,
        application: ApplicationModel,
        flower_client: FlowerClient,
        github_repository: GithubRepository,
        docker_image: DockerImage
    ):
        download_dir_path: Path = github_repository.make_download_dir_path(application.project.name)
        flower_client.build_jobs.progress(job_srl=build_job.srl, step=BuildStep.DOWNLOAD, message="")
        try:
            github_repository.download(
                author=application.project.owner,
                name=application.project.name,
                branch=application.project.branch,
                path=download_dir_path,
            )
        except Exception as e:
            _handle_fail(flower_client=flower_client, job_srl=build_job.srl, e=e)

        flower_client.build_jobs.progress(job_srl=build_job.srl, step=BuildStep.BUILD, message="")
        try:
            docker_image.build(
                path=download_dir_path,
                dockerfile=application.project.dockerfile_path,
                repository=f"oimd/{application.project.name}",
                tag=build_job.image_tag
            )
        except Exception as e:
            _handle_fail(flower_client=flower_client, job_srl=build_job.srl, e=e)

    @staticmethod
    def push(
        build_job: BuildJobModel,
        application: ApplicationModel,
        flower_client: FlowerClient,
        docker_image: DockerImage
    ) -> None:
        try:
            docker_image.push(
                repository=f"oimd/{application.project.name}",
                tag=build_job.image_tag
            )
        except Exception as e:
            _handle_fail(flower_client=flower_client, job_srl=build_job.srl, e=e)
