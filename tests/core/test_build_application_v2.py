import logging
from pathlib import Path
from unittest.mock import create_autospec

import pytest

from core.deployment.build.application import v2
from core.deployment.build.application.v2 import BuildApplicationV2
from lib.docker.image import DockerImage
from lib.flower.apis.build import BuildJobApi
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel, BuildStep
from lib.github.repository import GithubRepository

SOURCE_DIR = Path("/tmp/source")


class Env:
    def __init__(self):
        self.build_jobs = create_autospec(BuildJobApi, instance=True)
        self.flower_client = create_autospec(FlowerClient, instance=True, build_jobs=self.build_jobs)
        self.repository = create_autospec(GithubRepository, instance=True)
        self.repository.make_download_dir_path.return_value = SOURCE_DIR
        self.docker_image = create_autospec(DockerImage, instance=True)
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

    def build(self) -> None:
        BuildApplicationV2.build(
            build_job=self.job,
            application=self.application,
            flower_client=self.flower_client,
            github_repository=self.repository,
            docker_image=self.docker_image,
        )

    def push(self) -> None:
        BuildApplicationV2.push(
            build_job=self.job,
            application=self.application,
            flower_client=self.flower_client,
            docker_image=self.docker_image,
        )

    def steps(self) -> list[BuildStep]:
        return [call.kwargs["step"] for call in self.build_jobs.progress.call_args_list]


@pytest.fixture
def env() -> Env:
    return Env()


@pytest.fixture
def muted_log(monkeypatch):
    # _handle_fail의 로그 형식 오류를 pytest가 예외로 바꾸므로, 실패 보고를 검사할 때는 로그를 막습니다.
    # 형식 오류 자체는 test_logs_the_failure가 다룹니다.
    monkeypatch.setattr(v2, "log", create_autospec(logging.Logger, instance=True))


class TestBuild:
    def test_downloads_the_project_and_builds_the_image(self, env):
        env.build()

        env.repository.download.assert_called_once_with(
            author="oimy", name="flower-api", branch="main", path=SOURCE_DIR
        )
        env.docker_image.build.assert_called_once_with(
            path=SOURCE_DIR,
            dockerfile="docker/Dockerfile.prod",
            repository="oimd/flower-api",
            tag="t1",
        )
        env.build_jobs.fail.assert_not_called()

    def test_reports_each_step(self, env):
        env.build()
        assert env.steps() == [BuildStep.DOWNLOAD, BuildStep.BUILD]

    def test_does_not_build_when_the_download_fails(self, env, muted_log):
        env.repository.download.side_effect = ValueError("boom")
        with pytest.raises(ValueError, match="boom"):
            env.build()
        env.docker_image.build.assert_not_called()


class TestPush:
    def test_pushes_the_built_image(self, env):
        env.push()
        env.docker_image.push.assert_called_once_with(repository="oimd/flower-api", tag="t1")
        env.build_jobs.fail.assert_not_called()

    @pytest.mark.xfail(strict=True, reason="push가 PUSH 단계와 성공을 Flower에 보고하지 않습니다.")
    def test_reports_the_step_and_success(self, env):
        env.push()
        assert env.steps() == [BuildStep.PUSH]
        env.build_jobs.success.assert_called_once_with(1)


def fail_download(env: Env, error: BaseException):
    env.repository.download.side_effect = error
    return env.build


def fail_build(env: Env, error: BaseException):
    env.docker_image.build.side_effect = error
    return env.build


def fail_push(env: Env, error: BaseException):
    env.docker_image.push.side_effect = error
    return env.push


@pytest.mark.parametrize("fail_step", [fail_download, fail_build, fail_push])
class TestFailure:
    def test_reports_the_failure_and_raises(self, env, muted_log, fail_step):
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError, match="boom"):
            run()
        env.build_jobs.fail.assert_called_once_with(job_srl=1, reason="boom")

    def test_limits_the_reason_length(self, env, muted_log, fail_step):
        run = fail_step(env, ValueError("x" * 5000))
        with pytest.raises(ValueError):
            run()
        assert len(env.build_jobs.fail.call_args.kwargs["reason"]) == 1000

    def test_keeps_the_original_error_when_reporting_fails(self, env, muted_log, fail_step):
        env.build_jobs.fail.side_effect = ConnectionError("flower is down")
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError, match="boom"):
            run()

    @pytest.mark.xfail(strict=True, reason="AirflowTaskTimeout은 BaseException이라 except Exception에 걸리지 않습니다.")
    def test_reports_a_task_timeout(self, env, muted_log, fail_step):
        class TaskTimeout(BaseException):
            pass

        run = fail_step(env, TaskTimeout("timed out"))
        with pytest.raises(TaskTimeout):
            run()
        env.build_jobs.fail.assert_called_once()

    @pytest.mark.xfail(strict=True, raises=TypeError, reason="log.error에 넘긴 예외를 받을 형식 지정자가 없습니다.")
    def test_logs_the_failure(self, env, caplog, fail_step):
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError):
            run()
        assert "boom" in caplog.text
