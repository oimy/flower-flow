from datetime import timedelta
from unittest.mock import create_autospec, patch

import pytest
from airflow.sdk.exceptions import AirflowSkipException

from core.deployment.deploy.application.v2 import DeployApplicationV2
from lib.flower.apis.deploy import DeployJobApi
from lib.flower.client import FlowerClient
from lib.flower.models.deploy_job import DeployJobModel
from main.deployment import deploy_application_v2


@pytest.fixture
def flower_client():
    client = create_autospec(
        FlowerClient, instance=True, deploy_jobs=create_autospec(DeployJobApi, instance=True)
    )
    with patch.object(FlowerClient, "from_connection", return_value=client):
        yield client


def run_task(task, **kwargs):
    return task.operator.python_callable(**kwargs)


def test_dag_structure():
    dag = deploy_application_v2.task_claim.operator.dag

    assert dag.dag_id == "deploy_application_v2"
    assert dag.max_active_runs == 1
    # 모든 태스크가 claim의 결과를 쓰므로 claim은 항상 선행 태스크입니다.
    assert {task.task_id: task.upstream_task_ids for task in dag.tasks} == {
        "claim": set(),
        "apply_secrets": {"claim"},
        "apply_services": {"claim", "apply_secrets"},
        "apply_deployment": {"claim", "apply_services"},
        "trace_deployment": {"claim", "apply_deployment"},
    }
    assert {task.task_id: task.execution_timeout for task in dag.tasks} == {
        "claim": timedelta(minutes=5),
        "apply_secrets": timedelta(minutes=10),
        "apply_services": timedelta(minutes=10),
        "apply_deployment": timedelta(minutes=10),
        "trace_deployment": timedelta(minutes=15),
    }


def test_claim_returns_only_the_job_number(flower_client):
    # 반환값은 XCom과 로그에 남으므로 secret_id가 들어가면 안 됩니다.
    flower_client.deploy_jobs.poll_pending.return_value = DeployJobModel(
        srl=7, build_job_srl=3, application_srl=10, status="PROGRESS", step="WAITING",
        role_id="role", secret_id="wrapped",
    )
    assert run_task(deploy_application_v2.task_claim) == {"deploy_job_srl": 7}


def test_claim_skips_without_a_pending_job(flower_client):
    flower_client.deploy_jobs.poll_pending.return_value = None
    with pytest.raises(AirflowSkipException):
        run_task(deploy_application_v2.task_claim)


@pytest.mark.parametrize(("task", "step", "arguments"), [
    (deploy_application_v2.task_apply_secrets, "apply_secrets", {}),
    (deploy_application_v2.task_apply_services, "apply_services", {}),
    (deploy_application_v2.task_apply_deployment, "apply_deployment", {}),
    (
        deploy_application_v2.task_trace_deployment, "trace_deployment",
        {"rollout_timeout_second": 600, "poll_interval_second": 5},
    ),
], ids=["secrets", "services", "deployment", "trace"])
def test_runs_the_step_of_the_claimed_job(task, step, arguments):
    with patch.object(DeployApplicationV2, step, autospec=True) as run_step:
        assert run_task(task, deploy_job_srl=7) is None
    [run] = run_step.call_args.args
    assert run.deploy_job_srl == 7
    run_step.assert_called_once_with(run, **arguments)
