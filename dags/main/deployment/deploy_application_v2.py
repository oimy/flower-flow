from datetime import timedelta

from airflow import DAG
from airflow.exceptions import AirflowSkipException
from airflow.sdk.definitions.decorators import task

from core.deployment.deploy.application.v2 import DeployApplicationV2, DeployApplicationV2Run
from lib.flower.client import FlowerClient
from lib.flower.models.deploy_job import DeployJobModel

with DAG(dag_id="deploy_application_v2", catchup=False, schedule="*/10 * * * *", max_active_runs=1):
    @task(execution_timeout=timedelta(minutes=5))
    def claim() -> dict:
        flower_client = FlowerClient.from_connection()
        deploy_job_model: DeployJobModel | None = flower_client.deploy_jobs.poll_pending()
        if deploy_job_model is None:
            raise AirflowSkipException("no pending deploy jobs to start.")

        # 반환값은 XCom에 남으므로 role_id와 secret_id가 든 작업 전체를 넘기지 않습니다.
        return {
            "deploy_job_srl": deploy_job_model.srl
        }


    @task(execution_timeout=timedelta(minutes=10))
    def apply_secrets(deploy_job_srl: int) -> None:
        run: DeployApplicationV2Run = DeployApplicationV2(deploy_job_srl=deploy_job_srl)
        run.apply_secrets()


    @task(execution_timeout=timedelta(minutes=10))
    def apply_services(deploy_job_srl: int) -> None:
        run: DeployApplicationV2Run = DeployApplicationV2(deploy_job_srl=deploy_job_srl)
        run.apply_services()


    @task(execution_timeout=timedelta(minutes=10))
    def apply_deployment(deploy_job_srl: int) -> None:
        run: DeployApplicationV2Run = DeployApplicationV2(deploy_job_srl=deploy_job_srl)
        run.apply_deployment()


    @task(execution_timeout=timedelta(minutes=15))
    def trace_deployment(deploy_job_srl: int) -> None:
        run: DeployApplicationV2Run = DeployApplicationV2(deploy_job_srl=deploy_job_srl)
        run.trace_deployment(rollout_timeout_second=600, poll_interval_second=5)


    task_claim = claim()
    task_apply_secrets = apply_secrets(deploy_job_srl=task_claim['deploy_job_srl'])
    task_apply_services = apply_services(deploy_job_srl=task_claim['deploy_job_srl'])
    task_apply_deployment = apply_deployment(deploy_job_srl=task_claim['deploy_job_srl'])
    task_trace_deployment = trace_deployment(deploy_job_srl=task_claim['deploy_job_srl'])

    # noinspection All
    task_claim >> task_apply_secrets >> task_apply_services >> task_apply_deployment >> task_trace_deployment
