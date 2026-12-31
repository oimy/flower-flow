import base64
import json
from unittest.mock import Mock, PropertyMock, create_autospec

import pytest
import yaml
from kubernetes import client

from core.deployment.deploy.application import v2
from core.deployment.deploy.application.rollout import RolloutStatus
from core.deployment.deploy.application.v2 import DEPLOY_JOB_LABEL, DOCKER_IMAGE_PULL_SECRET, \
    DeployApplicationV2, RolloutError
from lib.docker.auth import DockerAuth, DockerHook
from lib.flower.apis.application import ApplicationApi
from lib.flower.apis.build import BuildJobApi
from lib.flower.apis.deploy import DeployJobApi
from lib.flower.apis.vault import VaultApi
from lib.flower.client import FlowerClient
from lib.flower.models.build_job import BuildJobModel
from lib.flower.models.deploy_job import DeployJobModel, DeployStep
from lib.flower.models.secret_storage import SecretFormType
from lib.kubernetes import KubernetesMaker
from lib.vault.auth import VaultAuth
from lib.vault.secret import format_secret


class Env:
    def __init__(self, monkeypatch, application):
        self.deploy_jobs = create_autospec(DeployJobApi, instance=True)
        self.deploy_jobs.get_progress_jobs.return_value = [self.job(6), self.job(7)]
        self.applications = create_autospec(ApplicationApi, instance=True)
        self.applications.get_application.return_value = application
        self.build_jobs = create_autospec(BuildJobApi, instance=True)
        self.build_jobs.get.return_value = BuildJobModel(
            srl=3, application_srl=10, image_tag="t1", status="SUCCESS", step="PUSH",
            created_at="2026-01-01T00:00:00", modified_at="2026-01-01T00:00:00",
        )
        self.vaults = create_autospec(VaultApi, instance=True)
        self.vaults.user_login.return_value = "user-token"
        self.vaults.unwrap_secret_id.return_value = "secret-id"
        self.vaults.approle_login.return_value = "app-token"
        self.vaults.get_secret.return_value = {"password": "hunter2"}
        self.flower_client = create_autospec(
            FlowerClient, instance=True, deploy_jobs=self.deploy_jobs, applications=self.applications,
            build_jobs=self.build_jobs, vaults=self.vaults,
        )
        self.open_vault = create_autospec(
            VaultAuth.from_connection, return_value=VaultAuth(username="flow", password="password")
        )
        # 호출 순서를 보려고 두 API를 한 Mock 아래에 둡니다.
        self.cluster = Mock()
        self.cluster.attach_mock(Mock(spec=client.CoreV1Api), "core")
        self.cluster.attach_mock(Mock(spec=client.AppsV1Api), "apps")
        self.open_kubernetes = create_autospec(
            KubernetesMaker.open,
            return_value=KubernetesMaker(core_v1=self.cluster.core, apps_v1=self.cluster.apps),
        )
        self.docker_user = PropertyMock(return_value=DockerAuth(username="oimd", access_token="docker-token"))
        self.sleep = Mock()

        monkeypatch.setattr(FlowerClient, "from_connection", Mock(return_value=self.flower_client))
        monkeypatch.setattr(VaultAuth, "from_connection", self.open_vault)
        monkeypatch.setattr(DockerHook, "user", self.docker_user)
        monkeypatch.setattr(KubernetesMaker, "open", self.open_kubernetes)
        monkeypatch.setattr(v2.time, "sleep", self.sleep)

    @staticmethod
    def job(srl: int) -> DeployJobModel:
        return DeployJobModel(
            srl=srl, build_job_srl=3, application_srl=10, status="PROGRESS", step="WAITING",
            role_id="role", secret_id=f"wrapped-{srl}",
        )

    # 단계마다 별도 Airflow 태스크로 실행되므로, 객체를 매번 새로 만듭니다.
    def apply_secrets(self):
        DeployApplicationV2(deploy_job_srl=7).apply_secrets()

    def apply_services(self):
        DeployApplicationV2(deploy_job_srl=7).apply_services()

    def apply_deployment(self):
        DeployApplicationV2(deploy_job_srl=7).apply_deployment()

    def trace(self):
        DeployApplicationV2(deploy_job_srl=7).trace_deployment(rollout_timeout_second=600, poll_interval_second=5)

    def applied_secrets(self) -> dict[str, client.V1Secret]:
        calls = self.cluster.core.replace_namespaced_secret.call_args_list
        return {call.kwargs["name"]: call.kwargs["body"] for call in calls}

    def cluster_writes(self) -> list[str]:
        return [
            name for name, _, _ in self.cluster.mock_calls
            if name.split(".")[-1].startswith(("create_", "replace_"))
        ]


@pytest.fixture
def make_env(monkeypatch, make_application):
    return lambda **overrides: Env(monkeypatch, make_application(**overrides))


@pytest.fixture
def env(make_env) -> Env:
    return make_env()


@pytest.fixture
def statuses(monkeypatch):
    """judge_rollout이 차례로 돌려줄 상태를 정합니다. 마지막 상태는 계속 반복됩니다."""

    def set_statuses(*values: RolloutStatus):
        remaining = list(values)
        monkeypatch.setattr(
            v2, "judge_rollout", lambda **_: remaining.pop(0) if len(remaining) > 1 else remaining[0]
        )

    return set_statuses


WAITING = RolloutStatus(DeployStep.WAITING, "0/1")
RUNNING = RolloutStatus(DeployStep.RUNNING, "1/1", done=True)


class TestApplySecrets:
    def test_reads_secrets_with_the_job_credentials(self, env):
        env.apply_secrets()
        env.vaults.user_login.assert_called_once_with(username="flow", password="password")
        env.vaults.unwrap_secret_id.assert_called_once_with(secret_id="wrapped-7", token="user-token")
        env.vaults.approle_login.assert_called_once_with(role_id="role", secret_id="secret-id")
        env.vaults.get_secret.assert_called_once_with(secret_path="kv/flower", token="app-token")
        assert env.applied_secrets()["flower-secret"].string_data == {"app.yaml": "password: hunter2\n"}
        env.deploy_jobs.fail.assert_not_called()

    def test_creates_a_missing_namespace_before_the_secrets(self, env):
        env.cluster.core.read_namespace.side_effect = client.ApiException(status=404)
        env.apply_secrets()
        assert env.cluster_writes() == [
            "core.create_namespace", "core.replace_namespaced_secret", "core.replace_namespaced_secret",
        ]
        assert env.cluster.core.create_namespace.call_args.kwargs["body"].metadata.name == "apps"

    def test_applies_only_the_image_pull_secret_without_secret_storages(self, make_env):
        env = make_env(secretStorages=[])
        env.apply_secrets()
        env.cluster.core.read_namespace.assert_called_once_with(name="apps")
        assert list(env.applied_secrets()) == [DOCKER_IMAGE_PULL_SECRET]
        env.open_vault.assert_not_called()
        assert env.vaults.mock_calls == []

    def test_image_pull_secret_logs_in_to_docker_hub(self, env):
        env.apply_secrets()
        secret = env.applied_secrets()[DOCKER_IMAGE_PULL_SECRET]

        assert secret.metadata.namespace == "apps"
        assert secret.type == "kubernetes.io/dockerconfigjson"
        [(registry, login)] = json.loads(secret.string_data[".dockerconfigjson"])["auths"].items()
        assert registry == "https://index.docker.io/v1/"
        assert (login["username"], login["password"]) == ("oimd", "docker-token")
        assert base64.b64decode(login["auth"]) == b"oimd:docker-token"

    def test_does_not_log_secrets(self, env, caplog):
        caplog.set_level("DEBUG")
        env.apply_secrets()
        for secret in ("hunter2", "user-token", "secret-id", "app-token", "wrapped-7", "docker-token"):
            assert secret not in caplog.text

    def test_fails_when_the_job_is_not_in_progress(self, env):
        env.deploy_jobs.get_progress_jobs.return_value = [env.job(6)]
        with pytest.raises(ValueError, match="not in progress"):
            env.apply_secrets()
        env.deploy_jobs.fail.assert_called_once_with(job_srl=7, reason="deploy job is not in progress: 7")


def test_apply_services_applies_the_application_services(env):
    env.apply_services()
    assert env.cluster_writes() == ["core.replace_namespaced_service"]
    service = env.cluster.core.replace_namespaced_service.call_args.kwargs["body"]
    assert service.metadata.name == "flower-web"
    assert service.spec.selector == {"app": "flower"}
    env.deploy_jobs.fail.assert_not_called()


class TestApplyDeployment:
    def test_applies_the_built_image(self, env):
        env.apply_deployment()
        env.applications.get_application.assert_called_once_with(10)
        env.build_jobs.get.assert_called_once_with(3)
        assert env.cluster_writes() == ["apps.replace_namespaced_deployment"]
        deployment = env.cluster.apps.replace_namespaced_deployment.call_args.kwargs["body"]
        assert [c.image for c in deployment.spec.template.spec.containers] == ["oimd/flower-api:t1"]
        env.deploy_jobs.success.assert_not_called()
        env.deploy_jobs.fail.assert_not_called()

    def test_changes_nothing_when_the_manifest_is_invalid(self, make_env, make_deployment_map):
        env = make_env(deployment=make_deployment_map("redis:7"))
        with pytest.raises(ValueError, match="oimd/flower-api"):
            env.apply_deployment()
        assert env.cluster_writes() == []
        env.deploy_jobs.fail.assert_called_once()


@pytest.fixture
def deploy(monkeypatch):
    """배포 단계를 실행하고 클러스터에 적용된 Deployment를 돌려줍니다."""

    def run(application) -> client.V1Deployment:
        env = Env(monkeypatch, application)
        env.apply_deployment()
        return env.cluster.apps.replace_namespaced_deployment.call_args.kwargs["body"]

    return run


def images_of(deployment: client.V1Deployment) -> list[str]:
    return [container.image for container in deployment.spec.template.spec.containers]


class TestDeploymentManifest:
    def test_applies_the_application_settings(self, deploy, make_application):
        deployment = deploy(make_application())
        pod = deployment.spec.template.spec
        container = pod.containers[0]

        assert (deployment.metadata.name, deployment.metadata.namespace) == ("flower", "apps")
        assert deployment.metadata.labels == {"app": "flower", "part": "deployment"}
        assert deployment.spec.replicas == 2
        assert deployment.spec.strategy.rolling_update.max_surge == 1
        assert pod.node_selector == {"disk": "ssd"}
        assert pod.termination_grace_period_seconds == 45
        assert pod.volumes[0].secret.secret_name == "flower-secret"
        assert container.image == "oimd/flower-api:t1"
        assert container.env[0].name == "PROFILE"
        assert container.volume_mounts[0].mount_path == "/config"
        assert container.readiness_probe.http_get.port == 8080

    def test_marks_pods_but_not_the_selector_with_the_job(self, deploy, make_application):
        # selector는 만든 뒤에 바꿀 수 없으므로 작업 번호가 들어가면 다음 배포가 실패합니다.
        spec = deploy(make_application()).spec

        assert spec.selector.match_labels == {"app": "flower", "part": "pod"}
        assert spec.template.metadata.labels == {"app": "flower", "part": "pod", DEPLOY_JOB_LABEL: "7"}

    def test_pulls_private_images_with_the_registry_secret(self, deploy, make_application):
        pod = deploy(make_application()).spec.template.spec
        assert [secret.name for secret in pod.image_pull_secrets] == [DOCKER_IMAGE_PULL_SECRET]

    def test_separates_init_containers_and_drops_their_probes(self, deploy, make_application, make_deployment_map):
        deployment_map = make_deployment_map("oimd/flower-api", "busybox:1")
        deployment_map["containers"][1]["initialized"] = True
        pod = deploy(make_application(deployment=deployment_map)).spec.template.spec

        assert [(c.name, c.image) for c in pod.containers] == [("c0", "oimd/flower-api:t1")]
        assert [(c.name, c.image) for c in pod.init_containers] == [("c1", "busybox:1")]
        assert pod.containers[0].readiness_probe is not None
        assert pod.init_containers[0].readiness_probe is None


class TestImage:
    @pytest.mark.parametrize("image", [
        "oimd/flower-api", "oimd/flower-api:old", "docker.io/oimd/flower-api", "flower-api", "flower-api:latest",
        "oimd/flower-api@sha256:abc",
    ])
    def test_tags_the_built_image(self, deploy, make_application, make_deployment_map, image):
        application = make_application(deployment=make_deployment_map(image))
        assert images_of(deploy(application)) == ["oimd/flower-api:t1"]

    @pytest.mark.parametrize("image", [
        "nginx/flower-api-gateway:1", "nginx/flower-api:1", "localhost:5000/flower-api", "redis:7",
    ])
    def test_keeps_other_images(self, deploy, make_application, make_deployment_map, image):
        application = make_application(deployment=make_deployment_map("oimd/flower-api", image))
        assert images_of(deploy(application)) == ["oimd/flower-api:t1", image]

    def test_rejects_an_application_that_does_not_use_the_built_image(
        self, deploy, make_application, make_deployment_map
    ):
        application = make_application(deployment=make_deployment_map("redis:7"))
        with pytest.raises(ValueError, match="oimd/flower-api"):
            deploy(application)


class TestTrace:
    def test_reports_success_after_the_rollout(self, env, statuses):
        statuses(WAITING, WAITING, RUNNING)
        env.trace()
        # 같은 상태는 한 번만 보고합니다.
        assert [call.kwargs["step"] for call in env.deploy_jobs.progress.call_args_list] == [
            DeployStep.WAITING, DeployStep.RUNNING,
        ]
        env.deploy_jobs.success.assert_called_once_with(job_srl=7)
        env.deploy_jobs.fail.assert_not_called()

    def test_reports_one_failure_and_stops(self, env, statuses):
        statuses(WAITING, RolloutStatus(DeployStep.IMAGE_PULL_BACK_OFF, "not found", failed=True))
        with pytest.raises(RolloutError):
            env.trace()
        env.deploy_jobs.fail.assert_called_once_with(job_srl=7, reason="IMAGE_PULL_BACK_OFF: not found")
        env.deploy_jobs.success.assert_not_called()
        assert env.sleep.call_count == 1

    def test_gives_up_after_ten_minutes(self, env, statuses):
        statuses(WAITING)
        with pytest.raises(TimeoutError, match="600 seconds: 0/1"):
            env.trace()
        assert sum(call.args[0] for call in env.sleep.call_args_list) == 600
        env.deploy_jobs.fail.assert_called_once()

    def test_finds_the_pods_that_this_job_deployed(self, env, statuses):
        # 배포가 붙인 라벨과 추적이 찾는 라벨이 다르면 파드 오류를 감지하지 못합니다.
        statuses(RUNNING)
        env.apply_deployment()
        env.trace()

        deployment = env.cluster.apps.replace_namespaced_deployment.call_args.kwargs["body"]
        env.cluster.core.list_namespaced_pod.assert_called_once_with(
            namespace="apps", label_selector=f"app=flower,{DEPLOY_JOB_LABEL}=7"
        )
        selector = env.cluster.core.list_namespaced_pod.call_args.kwargs["label_selector"]
        searched = dict(label.split("=") for label in selector.split(","))
        assert searched.items() <= deployment.spec.template.metadata.labels.items()


def fail_job_lookup(env, error):
    env.deploy_jobs.get_progress_jobs.side_effect = error
    return env.apply_secrets


def fail_application_lookup(env, error):
    env.applications.get_application.side_effect = error
    return env.apply_secrets


def fail_docker_connection(env, error):
    env.docker_user.side_effect = error
    return env.apply_secrets


def fail_vault_connection(env, error):
    env.open_vault.side_effect = error
    return env.apply_secrets


def fail_vault(env, error):
    env.vaults.unwrap_secret_id.side_effect = error
    return env.apply_secrets


def fail_kubernetes_open(env, error):
    env.open_kubernetes.side_effect = error
    return env.apply_secrets


def fail_apply_services(env, error):
    env.cluster.core.replace_namespaced_service.side_effect = error
    return env.apply_services


def fail_build_job_lookup(env, error):
    env.build_jobs.get.side_effect = error
    return env.apply_deployment


def fail_apply_deployment(env, error):
    env.cluster.apps.replace_namespaced_deployment.side_effect = error
    return env.apply_deployment


def fail_kubernetes_open_on_trace(env, error):
    env.open_kubernetes.side_effect = error
    return env.trace


def fail_pod_lookup(env, error):
    env.cluster.core.list_namespaced_pod.side_effect = error
    return env.trace


@pytest.mark.parametrize("fail_step", [
    fail_job_lookup, fail_application_lookup, fail_docker_connection, fail_vault_connection, fail_vault,
    fail_kubernetes_open, fail_apply_services, fail_build_job_lookup, fail_apply_deployment, fail_kubernetes_open_on_trace,
    fail_pod_lookup,
])
class TestFailure:
    def test_reports_the_failure_and_raises(self, env, fail_step):
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError, match="boom"):
            run()
        env.deploy_jobs.fail.assert_called_once_with(job_srl=7, reason="boom")
        env.deploy_jobs.success.assert_not_called()

    def test_reports_a_task_timeout(self, env, fail_step):
        class TaskTimeout(BaseException):
            pass

        run = fail_step(env, TaskTimeout("timed out"))
        with pytest.raises(TaskTimeout):
            run()
        env.deploy_jobs.fail.assert_called_once_with(job_srl=7, reason="TaskTimeout: timed out")

    def test_keeps_the_original_error_when_reporting_fails(self, env, fail_step):
        env.deploy_jobs.fail.side_effect = ConnectionError("flower is down")
        run = fail_step(env, ValueError("boom"))
        with pytest.raises(ValueError, match="boom"):
            run()


@pytest.mark.parametrize(("form_type", "parse"), [
    (SecretFormType.JSON, json.loads),
    (SecretFormType.YAML, yaml.safe_load),
    (SecretFormType.KEY_VALUE, lambda text: dict(line.split("=", 1) for line in text.splitlines())),
])
def test_format_secret_round_trips(form_type, parse):
    values = {"user": "flower", "password": "a=b"}
    assert parse(format_secret(form_type, values)) == values


def test_format_secret_rejects_an_unknown_form_type():
    with pytest.raises(ValueError, match="invalid secret form type: TOML"):
        format_secret("TOML", {})
