import base64
import json
from unittest.mock import Mock

import pytest
from kubernetes import client

from core.deployment.deploy.application.manifest import DEPLOY_JOB_LABEL, IMAGE_PULL_SECRET, make_deployment, \
    make_image_pull_secret, make_secrets, make_services, pod_labels
from core.deployment.deploy.application.secret import SecretFile
from lib.docker.auth import DockerAuth
from lib.kubernetes import KubernetesMaker


@pytest.fixture
def maker() -> KubernetesMaker:
    return KubernetesMaker(core_v1=Mock(spec=client.CoreV1Api), apps_v1=Mock(spec=client.AppsV1Api))


@pytest.fixture
def deploy(maker):
    return lambda application: make_deployment(maker, application, image_tag="t1", job_srl=7)


def images_of(deployment: client.V1Deployment) -> list[str]:
    return [container.image for container in deployment.spec.template.spec.containers]


class TestDeployment:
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
        assert pod_labels("flower", 7).items() <= spec.template.metadata.labels.items()

    def test_pulls_private_images_with_the_registry_secret(self, deploy, make_application):
        pod = deploy(make_application()).spec.template.spec
        assert [secret.name for secret in pod.image_pull_secrets] == [IMAGE_PULL_SECRET]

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


def test_service_selects_the_application_pods(maker, make_application):
    [service] = make_services(maker, make_application())
    assert service.metadata.name == "flower-web"
    assert service.spec.selector == {"app": "flower"}


def test_image_pull_secret_logs_in_to_docker_hub(maker, make_application):
    secret = make_image_pull_secret(maker, make_application(), DockerAuth(username="oimd", access_token="token"))

    assert (secret.metadata.name, secret.metadata.namespace) == (IMAGE_PULL_SECRET, "apps")
    assert secret.type == "kubernetes.io/dockerconfigjson"
    [(registry, login)] = json.loads(secret.string_data[".dockerconfigjson"])["auths"].items()
    assert registry == "https://index.docker.io/v1/"
    assert (login["username"], login["password"]) == ("oimd", "token")
    assert base64.b64decode(login["auth"]) == b"oimd:token"


def test_groups_files_of_the_same_secret(maker, make_application):
    secrets = make_secrets(maker, make_application(), [
        SecretFile("a", "one.json", "1"), SecretFile("a", "two.json", "2"), SecretFile("b", "one.json", "3"),
    ])
    assert {secret.metadata.name: secret.string_data for secret in secrets} == {
        "a": {"one.json": "1", "two.json": "2"},
        "b": {"one.json": "3"},
    }
