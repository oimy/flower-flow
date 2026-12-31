import logging
import time
from abc import ABCMeta

from core.deployment.deploy.application.manifest import make_deployment, make_services, pod_labels
from core.deployment.deploy.application.rollout import RolloutStatus, judge_rollout
from core.deployment.deploy.application.secret import SecretFile
from lib.docker.auth import DockerHook
from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.build_job import BuildJobModel
from lib.flower.models.deploy_job import DeployJobModel
from lib.kubernetes import KubernetesMaker
from lib.vault.auth import VaultAuth
from lib.vault.secret import format_secret

log = logging.getLogger(__name__)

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
            for service in make_services(maker=maker, application=self.application_model):
                maker.services.apply(service=service)

    def apply_deployment(self):
        try:
            self._apply_deployment()

        except BaseException as e:
            _handle_fail(flower_client=self.flower_client, job_srl=self.deploy_job_srl, e=e)
            raise

    def _apply_deployment(self):
        with KubernetesMaker.open() as maker:
            deployment = make_deployment(
                maker=maker,
                application=self.application_model,
                image_tag=self.build_job_model.image_tag,
                job_srl=self.deploy_job_srl,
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
                        labels=pod_labels(self.application_model.name, self.deploy_job_srl)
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
