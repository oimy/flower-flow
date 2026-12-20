import json
import logging
from typing import Callable

import yaml
from airflow import DAG
from airflow.exceptions import AirflowSkipException
from airflow.sdk import BaseHook
from airflow.sdk.definitions.decorators import task
from kubernetes import client, config

from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel
from lib.flower.models.deploy_job import DeployJobModel, DeployStep
from lib.flower.models.label import LabelLocationType
from lib.flower.models.secret_storage import SecretFormType
from lib.kubernetes import KubernetesMaker
from lib.kubernetes.container import KubernetesEnvironment, KubernetesVolumeMount, KubernetesResourceRequirements, \
    KubernetesProbe, ImagePullPolicy, KubernetesContainerPort
from lib.kubernetes.engine import KubernetesDeploymentTracer
from lib.kubernetes.spec import RollingUpdateStrategy
from lib.kubernetes.volume import KubernetesVolumeType

log = logging.getLogger(__name__)

with DAG(dag_id="deploy_application_v1", catchup=False):

    @task
    def setup() -> dict | None:
        flower_client = FlowerClient.from_connection("api_flower")
        pending_jobs: list[DeployJobModel] = flower_client.deploy_jobs.get_pendings()

        job: DeployJobModel | None = None
        for candidate in sorted(pending_jobs, key=lambda x: x.srl):
            try:
                flower_client.deploy_jobs.start(candidate.srl)
                job = candidate
                break
            except Exception as exc:
                log.warning("Failed to start deploy job srl=%s: %s", candidate.srl, exc)

        if job is None:
            raise AirflowSkipException("No pending deploy jobs to start.")

        application: ApplicationModel = flower_client.applications.get_application(job.application_srl)
        build_job: BuildJobModel = flower_client.build_jobs.get(job.build_job_srl)

        return {
            "deploy_job_dict": job.model_dump(mode="json"),
            "application_dict": application.model_dump(mode="json"),
            "build_job_dict": build_job.model_dump(mode="json"),
        }


    @task
    def read_secret(payload: dict) -> dict:
        deploy_job = DeployJobModel.model_validate(payload["deploy_job_dict"])
        application = ApplicationModel.model_validate(payload["application_dict"])

        vault_hook = BaseHook.get_connection("vault")

        flower_client = FlowerClient.from_connection("api_flower")
        flow_token = flower_client.vaults.user_login(username=vault_hook.login, password=vault_hook.password)
        log.warning("flow_token = %s", flow_token)
        approle_secret_id = flower_client.vaults.unwrap_secret_id(secret_id=deploy_job.secret_id, token=flow_token)
        log.warning("approle_secret_id = %s", approle_secret_id)
        approle_token = flower_client.vaults.approle_login(role_id=deploy_job.role_id, secret_id=approle_secret_id)
        log.warning("approle_token = %s", approle_token)

        secret_dict = dict()
        for storage in application.secret_storages:
            log.warning("storage = %s", storage.model_dump(mode="json"))
            vault_secret = flower_client.vaults.get_secret(secret_path=storage.path, token=approle_token)

            if storage.form_type == SecretFormType.JSON:
                formatted_secret = json.dumps(vault_secret)
            elif storage.form_type == SecretFormType.YAML:
                formatted_secret = yaml.dump(vault_secret, default_flow_style=False)
            elif storage.form_type == SecretFormType.KEY_VALUE:
                formatted_secret = "\n".join([f"{key}={value}" for key, value in vault_secret.items()])
            else:
                raise ValueError(f"invalid secret form type: {storage.form_type}")

            secret_dict[storage.name] = [storage.file_name, formatted_secret]

        return secret_dict


    @task
    def deploy(setup_result: dict, secret_result: dict) -> int:
        deploy_job = DeployJobModel.model_validate(setup_result["deploy_job_dict"])
        application = ApplicationModel.model_validate(setup_result["application_dict"])
        build_job = BuildJobModel.model_validate(setup_result["build_job_dict"])

        log.info(f"# deploy job : {deploy_job.model_dump(mode='json')}")
        log.info(f"# build job : {build_job.model_dump(mode='json')}")

        flower_client = FlowerClient.from_connection("api_flower")

        try:
            config.load_incluster_config()
        except config.ConfigException:
            config.load_kube_config()

        apps_v1 = client.AppsV1Api()
        core_v1 = client.CoreV1Api()
        maker = KubernetesMaker(core_v1, apps_v1)

        maker.namespaces.put_namespace(application.namespace)

        for secret_name, secret_pair in secret_result.items():
            maker.secrets.make(
                application_name=application.name,
                name=secret_name,
                namespace=application.namespace,
                field=secret_pair[0],
                value=secret_pair[1]
            )

        containers = list()
        for container in application.deployment.containers:
            image = maker.containers.make_image(
                application_name=application.name,
                container_image=container.image,
                build_job_image_tag=build_job.image_tag,
            )

            containers.append(
                maker.containers.make(
                    name=container.name,
                    image=image,
                    image_pull_policy=ImagePullPolicy.from_name(container.image_pull_policy),
                    command=container.entrypoints,
                    args=container.args,
                    ports=KubernetesContainerPort.from_ports(container.etc_map.get('ports', [])),
                    env=KubernetesEnvironment.from_models(application.environments),
                    volume_mounts=KubernetesVolumeMount.from_models(application.volumes, container_srl=container.srl),
                    resources=KubernetesResourceRequirements.from_dict(container.resource_map),
                    startup_probe=KubernetesProbe.from_dict(container.probe_map.get('startupProbe', None)),
                    liveness_probe=KubernetesProbe.from_dict(container.probe_map.get('livenessProbe', None)),
                    readiness_probe=KubernetesProbe.from_dict(container.probe_map.get('readinessProbe', None)),
                )
            )

        volumes = [
            maker.volumes.make(
                name=volume.name,
                volume_type=KubernetesVolumeType.from_name(volume.source_type),
                secret_name=volume.source_name,
                secret_item_key=volume.source_key,
                secret_item_path=volume.source_key
            )
            for volume in application.volumes
        ]

        spec = maker.specs.make(
            name=application.name,
            replicas=application.deployment.replicas,
            selector_labels=maker.labels.make_all(labels=application.labels, location_type=LabelLocationType.SELECTOR),
            template_labels=maker.labels.make_all(labels=application.labels, location_type=LabelLocationType.TEMPLATE),
            strategy=RollingUpdateStrategy.from_dict(application.deployment.etc_map.get('strategy', None)),
            containers=containers,
            volumes=volumes
        )

        deployment_name = application.name
        deployment = maker.deployments.make(
            name=deployment_name,
            namespace=application.namespace,
            metadata_labels=maker.labels.make_all(
                labels=application.labels,
                location_type=LabelLocationType.DEPLOYMENT
            ),
            spec=spec,
        )

        maker.deployments.apply(
            deployment=deployment,
            name=deployment_name,
            namespace=application.namespace
        )

        def on_progress(step: DeployStep) -> Callable[..., None]:
            def inner(message: str) -> None:
                flower_client.deploy_jobs.progress(job_srl=deploy_job.srl, step=step, message=message)

            return inner

        def on_done(step: DeployStep) -> Callable[..., None]:
            def inner(message: str) -> None:
                if step == DeployStep.RUNNING:
                    flower_client.deploy_jobs.success(job_srl=deploy_job.srl)
                    return
                flower_client.deploy_jobs.progress(job_srl=deploy_job.srl, step=step, message=message)
                flower_client.deploy_jobs.fail(deploy_job.srl, message)

            return inner

        tracer = KubernetesDeploymentTracer(apps_v1=apps_v1, core_v1=core_v1)
        tracer.on_waiting(on_progress(DeployStep.WAITING))
        tracer.on_container_creating(on_progress(DeployStep.CONTAINER_CREATING))
        tracer.on_crash_loop_back(on_done(DeployStep.CRASH_LOOP_BACK_OFF))
        tracer.on_image_pull_back(on_done(DeployStep.IMAGE_PULL_BACK_OFF))
        tracer.on_running(on_done(DeployStep.RUNNING))
        tracer.on_failed(on_done(DeployStep.FAILED))

        tracer.trace(name=deployment_name, namespace=application.namespace)

        return 0


    task_setup = setup()
    task_secret = read_secret(task_setup)
    task_deploy = deploy(task_setup, task_secret)

    # noinspection All
    task_setup >> task_secret >> task_deploy
