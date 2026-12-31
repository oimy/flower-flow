import logging
import time
from abc import ABCMeta

from core.deployment.deploy.application.rollout import RolloutStatus, judge_rollout
from lib.docker.auth import DockerHook
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel
from lib.flower.models.deploy_job import DeployJobModel
from lib.flower.models.label import LabelLocationType
from lib.kubernetes import KubernetesMaker
from lib.kubernetes.container import ImagePullPolicy, KubernetesContainerPort, KubernetesEnvironment, KubernetesProbe, \
    KubernetesResourceRequirements, KubernetesVolumeMount
from lib.kubernetes.spec import RollingUpdateStrategy
from lib.kubernetes.volume import KubernetesVolumeType
from lib.vault.auth import VaultAuth
from lib.vault.secret import SecretFile, format_secret

log = logging.getLogger(__name__)

DEPLOY_JOB_LABEL = "flower-flow/deploy-job-srl"

DOCKER_IMAGE_PULL_SECRET = "docker-hub"
DOCKER_HUB_REGISTRY = "https://index.docker.io/v1/"


class RolloutError(RuntimeError):
    pass


def _handle_fail(flower_client: FlowerClient, job_srl: int, e: BaseException):
    log.exception("deploy job failed: srl=%s", job_srl)
    reason = str(e) if isinstance(e, Exception) else f"{type(e).__name__}: {e}"
    try:
        flower_client.deploy_jobs.fail(job_srl=job_srl, reason=reason[:1000])
    except Exception as se:
        log.exception("failed to update job status FAIL: srl=%s, %s", job_srl, se)


def _find_job(flower_client: FlowerClient, job_srl: int) -> DeployJobModel:
    for job in flower_client.deploy_jobs.get_progress_jobs():
        if job.srl == job_srl:
            return job
    raise ValueError(f"deploy job is not in progress: {job_srl}")


def _repository_of(image: str) -> str:
    repository = image.removeprefix("docker.io/").split("@")[0]
    directory, separator, name = repository.rpartition("/")
    return f"{directory}{separator}{name.split(':')[0]}"


class DeployApplicationV2Run(metaclass=ABCMeta):
    def apply_secrets(self):
        pass

    def apply_services(self):
        pass

    def apply_deployment(self):
        pass

    def trace_deployment(self, rollout_timeout_second: int, poll_interval_second: int):
        pass


class DeployApplicationV2(DeployApplicationV2Run):
    def __init__(self, deploy_job_srl: int):
        self.deploy_job_srl = deploy_job_srl

        self._flower_client: FlowerClient | None = None
        self._deploy_job_model: DeployJobModel | None = None
        self._application_model: ApplicationModel | None = None
        self._build_job_model: BuildJobModel | None = None

        self._vault_auth: VaultAuth | None = None

    @property
    def flower_client(self) -> FlowerClient:
        if not self._flower_client:
            self._flower_client = FlowerClient.from_connection()

        return self._flower_client

    @property
    def deploy_job_model(self) -> DeployJobModel:
        if not self._deploy_job_model:
            self._deploy_job_model = _find_job(flower_client=self.flower_client, job_srl=self.deploy_job_srl)

        return self._deploy_job_model

    @property
    def application_model(self) -> ApplicationModel:
        if not self._application_model:
            self._application_model = self.flower_client.applications.get_application(
                self.deploy_job_model.application_srl
            )

        return self._application_model

    @property
    def build_job_model(self) -> BuildJobModel:
        if not self._build_job_model:
            self._build_job_model = self.flower_client.build_jobs.get(self.deploy_job_model.build_job_srl)

        return self._build_job_model

    @property
    def vault_auth(self) -> VaultAuth:
        if not self._vault_auth:
            self._vault_auth = VaultAuth.from_connection()

        return self._vault_auth

    @property
    def pod_labels(self) -> dict[str, str]:
        """이 배포 작업이 만든 파드만 가리키는 라벨입니다."""
        return {"app": self.application_model.name, DEPLOY_JOB_LABEL: str(self.deploy_job_srl)}

    def apply_secrets(self):
        try:
            self._apply_secrets()

        except BaseException as e:
            _handle_fail(flower_client=self.flower_client, job_srl=self.deploy_job_srl, e=e)
            raise

    def _apply_secrets(self):
        secret_files = []
        if self.application_model.secret_storages:
            user_token = self.flower_client.vaults.user_login(
                username=self.vault_auth.username,
                password=self.vault_auth.password
            )
            secret_id = self.flower_client.vaults.unwrap_secret_id(
                secret_id=self.deploy_job_model.secret_id,
                token=user_token
            )
            token = self.flower_client.vaults.approle_login(
                role_id=self.deploy_job_model.role_id,
                secret_id=secret_id
            )

            for storage in self.application_model.secret_storages:
                raw_secret_content = self.flower_client.vaults.get_secret(secret_path=storage.path, token=token)
                secret_content = format_secret(form_type=storage.form_type, values=raw_secret_content)
                secret_file = SecretFile(secret_name=storage.name, file_name=storage.file_name, content=secret_content)
                secret_files.append(secret_file)

        docker_user = DockerHook().user

        with KubernetesMaker.open() as maker:
            maker.namespaces.put_namespace(self.application_model.namespace)

            docker_secret = maker.secrets.make_docker_registry(
                name=DOCKER_IMAGE_PULL_SECRET,
                namespace=self.application_model.namespace,
                registry=DOCKER_HUB_REGISTRY,
                username=docker_user.username,
                password=docker_user.access_token
            )
            maker.secrets.apply(secret=docker_secret)

            for secret_file in secret_files:
                application_secret = maker.secrets.make(
                    application_name=self.application_model.name,
                    namespace=self.application_model.namespace,
                    name=secret_file.secret_name,
                    field=secret_file.file_name,
                    value=secret_file.content,
                )

                maker.secrets.apply(secret=application_secret)

    def apply_services(self):
        try:
            self._apply_services()

        except BaseException as e:
            _handle_fail(flower_client=self.flower_client, job_srl=self.deploy_job_srl, e=e)
            raise

    def _apply_services(self):
        with KubernetesMaker.open() as maker:
            for service_model in self.application_model.services:
                service = maker.services.make(
                    name=service_model.name,
                    namespace=self.application_model.namespace,
                    service_type=service_model.service_type,
                    protocol=service_model.protocol_type,
                    port=service_model.port,
                    target_port=service_model.target_port,
                    node_port=service_model.node_port,
                )
                # 파드의 app 라벨은 애플리케이션 이름이므로, 서비스 이름이 달라도 연결되게 합니다.
                service.spec.selector = {"app": self.application_model.name}

                maker.services.apply(service=service)

    def apply_deployment(self):
        try:
            self._apply_deployment()

        except BaseException as e:
            _handle_fail(flower_client=self.flower_client, job_srl=self.deploy_job_srl, e=e)
            raise

    def _apply_deployment(self):
        deployment_model = self.application_model.deployment

        # build_application_v2가 푸시하는 이미지 이름과 같아야 합니다.
        built_repository = f"oimd/{self.application_model.project.name}"
        built_image = f"{built_repository}:{self.build_job_model.image_tag}"
        images = [
            built_image
            if _repository_of(container_model.image) in (built_repository, self.application_model.project.name)
            else container_model.image
            for container_model in deployment_model.containers
        ]
        if built_image not in images:
            raise ValueError(f"no container uses the built image: {built_repository}")

        with KubernetesMaker.open() as maker:
            init_containers = []
            containers = []
            for container_model, image in zip(deployment_model.containers, images):
                settings = dict(
                    name=container_model.name,
                    image=image,
                    image_pull_policy=ImagePullPolicy.from_name(container_model.image_pull_policy),
                    command=container_model.entrypoints,
                    args=container_model.args,
                    ports=KubernetesContainerPort.from_ports(container_model.etc_map.get("ports", [])),
                    env=KubernetesEnvironment.from_models(self.application_model.environments),
                    volume_mounts=KubernetesVolumeMount.from_models(
                        self.application_model.volumes, container_srl=container_model.srl
                    ),
                    resources=KubernetesResourceRequirements.from_dict(container_model.resource_map),
                )
                if container_model.initialized:
                    # Kubernetes는 초기화 컨테이너에 프로브가 있으면 배포를 거부합니다.
                    init_containers.append(maker.containers.make_init(**settings))
                    continue

                containers.append(maker.containers.make(
                    **settings,
                    startup_probe=KubernetesProbe.from_dict(container_model.probe_map.get("startupProbe")),
                    liveness_probe=KubernetesProbe.from_dict(container_model.probe_map.get("livenessProbe")),
                    readiness_probe=KubernetesProbe.from_dict(container_model.probe_map.get("readinessProbe")),
                ))

            volumes = [
                maker.volumes.make(
                    name=volume_model.name,
                    volume_type=KubernetesVolumeType.from_name(volume_model.source_type),
                    secret_name=volume_model.source_name,
                    secret_item_key=volume_model.source_key,
                    secret_item_path=volume_model.source_key,
                )
                for volume_model in self.application_model.volumes
            ]

            labels = self.application_model.labels
            spec = maker.specs.make(
                name=self.application_model.name,
                replicas=deployment_model.replicas,
                node_selector=deployment_model.etc_map.get("nodeSelector", {}),
                selector_labels=maker.labels.make_all(labels, LabelLocationType.SELECTOR),
                template_labels={**maker.labels.make_all(labels, LabelLocationType.TEMPLATE), **self.pod_labels},
                strategy=RollingUpdateStrategy.from_dict(deployment_model.etc_map.get("strategy")),
                init_containers=init_containers,
                containers=containers,
                volumes=volumes,
                image_pull_secrets=[DOCKER_IMAGE_PULL_SECRET],
            )
            spec.template.spec.termination_grace_period_seconds = deployment_model.termination_grace_period_seconds

            deployment = maker.deployments.make(
                name=self.application_model.name,
                namespace=self.application_model.namespace,
                metadata_labels=maker.labels.make_all(labels, LabelLocationType.DEPLOYMENT),
                spec=spec,
            )
            maker.deployments.apply(
                deployment=deployment,
                name=self.application_model.name,
                namespace=self.application_model.namespace
            )

    def trace_deployment(
        self,
        rollout_timeout_second: int,
        poll_interval_second: int
    ):
        try:
            self._trace_deployment(
                rollout_timeout_second=rollout_timeout_second,
                poll_interval_second=poll_interval_second
            )

        except BaseException as e:
            _handle_fail(flower_client=self.flower_client, job_srl=self.deploy_job_srl, e=e)
            raise

    def _trace_deployment(
        self,
        rollout_timeout_second: int,
        poll_interval_second: int
    ) -> None:
        with KubernetesMaker.open() as maker:
            reported: RolloutStatus | None = None

            for _ in range(rollout_timeout_second // poll_interval_second):
                status = judge_rollout(
                    deployment=maker.deployments.read(
                        name=self.application_model.name,
                        namespace=self.application_model.namespace
                    ),
                    pods=maker.pods.find_all(
                        namespace=self.application_model.namespace,
                        labels=self.pod_labels
                    ),
                )
                if status != reported:
                    self.flower_client.deploy_jobs.progress(
                        job_srl=self.deploy_job_srl,
                        step=status.step,
                        message=status.message[:1000]
                    )
                    reported = status
                if status.failed:
                    raise RolloutError(f"{status.step.value}: {status.message}")
                if status.done:
                    self.flower_client.deploy_jobs.success(job_srl=self.deploy_job_srl)
                    log.info("deploy job success: srl=%s", self.deploy_job_srl)
                    return
                time.sleep(poll_interval_second)

            raise TimeoutError(f"rollout did not finish in {rollout_timeout_second} seconds: {reported.message}")
