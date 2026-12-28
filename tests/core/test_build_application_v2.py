from pathlib import Path
from unittest.mock import create_autospec

import pytest

from core.deployment.build.application.v2 import BuildApplicationV2
from lib.docker.image import DockerImage
from lib.flower.apis.application import ApplicationApi
from lib.flower.apis.build import BuildJobApi
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel, BuildStep
from lib.github.repository import GithubRepository

SOURCE_DIR = Path("/tmp/source")


class Env:
    def __init__(self):
        self.build_jobs = create_autospec(BuildJobApi, instance=True)
        self.applications = create_autospec(ApplicationApi, instance=True)
        self.flower_client = create_autospec(
            FlowerClient, instance=True, build_jobs=self.build_jobs, applications=self.applications
        )
        self.repository = create_autospec(GithubRepository, instance=True)
        self.repository.make_download_dir_path.return_value = SOURCE_DIR
        self.docker_image = create_autospec(DockerImage, instance=True)
        self.docker_image.__enter__.return_value = self.docker_image
        self.docker_image.__exit__.return_value = None
        self.open_docker = create_autospec(DockerImage.open, return_value=self.docker_image)
        self.job = BuildJobModel(
            srl=1, application_srl=10, image_tag="t1", status="PROGRESS", step="DOWNLOAD",
            created_at="2026-01-01T00:00:00", modified_at="2026-01-01T00:00:00",
        )
        self.application = ApplicationModel(
            srl=10, name="flower", namespace="default", version="1", comment="",
            deployment={"srl": 1, "replicas": 1, "termination_grace_period_seconds": 30},
            project={
                "srl": 1, "owner": "oimy", "name": "flower-api", "branch": "main",
                "dockerfile_path": "docker/Dockerfile.prod",
            },
        )
        self.applications.get_application.return_value = self.application

    def build(self) -> ApplicationModel:
        return BuildApplicationV2.build(
            build_job=self.job,
            flower_client=self.flower_client,
            github_repository=self.repository,
            open_docker=self.open_docker,
        )

    def push(self) -> None:
        BuildApplicationV2.push(
            build_job=self.job,
            application=self.application,
            flower_client=self.flower_client,
            open_docker=self.open_docker,
        )

    def steps(self) -> list[BuildStep]:
        return [call.kwargs["step"] for call in self.build_jobs.progress.call_args_list]


@pytest.fixture
def env() -> Env:
    return Env()


class TestBuild:
    def test_downloads_the_project_and_builds_the_image(self, env):
        assert env.build() == env.application

        env.applications.get_application.assert_called_once_with(srl=10)
        env.repository.download.assert_called_once_with(
            author="oimy", name="flower-api", branch="main", path=SOURCE_DIR
        )
        env.docker_image.build.assert_called_once_with(
            path=SOURCE_DIR,
            dockerfile="docker/Dockerfile.prod",
            repository="oimd/flower-api",
            tag="t1",
        )
        env.docker_image.__exit__.assert_called_once()
        env.build_jobs.fail.assert_not_called()
        env.build_jobs.success.assert_not_called()

    def test_reports_each_step(self, env):
        env.build()
        assert env.steps() == [BuildStep.DOWNLOAD, BuildStep.BUILD]

    def test_does_not_build_when_the_download_fails(self, env):
        env.repository.download.side_effect = ValueError("boom")
        with pytest.raises(ValueError, match="boom"):
            env.build()
        env.docker_image.build.assert_not_called()


class TestPush:
    def test_pushes_the_built_image(self, env):
        env.push()
        env.docker_image.push.assert_called_once_with(repository="oimd/flower-api", tag="t1")

    def test_reports_the_step_and_only_success(self, env):
        env.push()
        assert env.steps() == [BuildStep.PUSH]
        env.build_jobs.success.assert_called_once_with(job_srl=1)
        env.build_jobs.fail.assert_not_called()

    def test_raises_when_success_cannot_be_reported(self, env):
        env.build_jobs.success.side_effect = ConnectionError("flower is down")
        with pytest.raises(ConnectionError):
            env.push()


def fail_lookup(env: Env, error: BaseException):
    env.applications.get_application.side_effect = error
    return env.build


def fail_docker_open_on_build(env: Env, error: BaseException):
    env.open_docker.side_effect = error
    return env.build


def fail_docker_open_on_push(env: Env, error: BaseException):
    env.open_docker.side_effect = error
    return env.push


def fail_progress_on_build(env: Env, error: BaseException):
    env.build_jobs.progress.side_effect = error
    return env.build


def fail_progress_on_push(env: Env, error: BaseException):
    env.build_jobs.progress.side_effect = error
    return env.push


def fail_download(env: Env, error: BaseException):
    env.repository.download.side_effect = error
    return env.build


def fail_build(env: Env, error: BaseException):
    env.docker_image.build.side_effect = error
    return env.build


def fail_push(env: Env, error: BaseException):
    env.docker_image.push.side_effect = error
    return env.push


@pytest.mark.parametrize("fail_step", [
    fail_lookup,
    fail_docker_open_on_build,
    fail_docker_open_on_push,
    fail_progress_on_build,
    fail_progress_on_push,
    fail_download,
    fail_build,
    fail_push,
])
class TestFailure:
    def test_reports_the_failure_and_raises(self, env, fail_step):
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError, match="boom"):
            run()
        env.build_jobs.fail.assert_called_once_with(job_srl=1, reason="boom")
        env.build_jobs.success.assert_not_called()

    def test_limits_the_reason_length(self, env, fail_step):
        run = fail_step(env, ValueError("x" * 5000))
        with pytest.raises(ValueError):
            run()
        assert len(env.build_jobs.fail.call_args.kwargs["reason"]) == 1000

    def test_keeps_the_original_error_when_reporting_fails(self, env, fail_step):
        env.build_jobs.fail.side_effect = ConnectionError("flower is down")
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError, match="boom"):
            run()

    def test_reports_a_task_timeout(self, env, fail_step):
        class TaskTimeout(BaseException):
            pass

        run = fail_step(env, TaskTimeout("timed out"))
        with pytest.raises(TaskTimeout):
            run()
        env.build_jobs.fail.assert_called_once_with(job_srl=1, reason="TaskTimeout: timed out")

    def test_logs_the_failure(self, env, caplog, fail_step):
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError):
            run()
        assert "boom" in caplog.text
