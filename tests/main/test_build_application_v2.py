from datetime import timedelta
from unittest.mock import create_autospec, patch

import pytest
from airflow.sdk.exceptions import AirflowSkipException

from lib.docker.image import DockerImage
from lib.flower.apis.application import ApplicationApi
from lib.flower.apis.build import BuildJobApi
from lib.flower.client import FlowerClient
from main.deployment import build_application_v2

BUILD_JOB = {
    "srl": 7, "application_srl": 10, "image_tag": "t1", "status": "PROGRESS", "step": "DOWNLOAD",
    "created_at": "2026-01-01T00:00:00", "modified_at": "2026-01-01T00:00:00",
}
APPLICATION = {
    "srl": 10, "name": "flower", "namespace": "default", "version": "1", "comment": "",
    "deployment": {"srl": 1, "replicas": 1, "termination_grace_period_seconds": 30},
    "project": {
        "srl": 1, "owner": "oimy", "name": "flower-api", "branch": "main",
        "dockerfile_path": "./Dockerfile",
    },
}


@pytest.fixture
def flower_client():
    client = create_autospec(
        FlowerClient,
        instance=True,
        build_jobs=create_autospec(BuildJobApi, instance=True),
        applications=create_autospec(ApplicationApi, instance=True),
    )
    with patch.object(FlowerClient, "from_connection", return_value=client):
        yield client


def run_task(task, **kwargs):
    return task.operator.python_callable(**kwargs)


def test_runs_claim_build_and_push_in_order():
    dag = build_application_v2.task_claim.operator.dag

    assert dag.dag_id == "build_application_v2"
    assert set(dag.task_ids) == {"claim", "build", "push"}
    assert dag.get_task("build").upstream_task_ids == {"claim"}
    assert "build" in dag.get_task("push").upstream_task_ids


def test_limits_concurrent_runs_and_execution_time():
    dag = build_application_v2.task_claim.operator.dag

    assert dag.max_active_runs == 1
    assert {task.task_id: task.execution_timeout for task in dag.tasks} == {
        "claim": timedelta(minutes=5),
        "build": timedelta(hours=1),
        "push": timedelta(minutes=30),
    }


def test_claim_skips_without_a_pending_job(flower_client):
    flower_client.build_jobs.poll_pending.return_value = None
    with pytest.raises(AirflowSkipException):
        run_task(build_application_v2.task_claim)


@pytest.mark.parametrize(("task", "kwargs"), [
    (build_application_v2.task_build, {"build_job_dict": BUILD_JOB}),
    (build_application_v2.task_push, {"build_job_dict": BUILD_JOB, "application_dict": APPLICATION}),
], ids=["build", "push"])
def test_reports_a_docker_connection_failure(flower_client, task, kwargs):
    with patch.object(DockerImage, "open", side_effect=ConnectionError("docker is down")):
        with pytest.raises(ConnectionError):
            run_task(task, **kwargs)
    flower_client.build_jobs.fail.assert_called_once_with(job_srl=7, reason="docker is down")
