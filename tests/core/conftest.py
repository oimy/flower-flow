import pytest

from lib.flower.models.application import ApplicationModel


@pytest.fixture
def make_application():
    """flower-api가 돌려주는 형태의 애플리케이션을 만듭니다. 인자로 최상위 필드를 바꿉니다."""

    def make(**overrides) -> ApplicationModel:
        return ApplicationModel.model_validate({
            "srl": 10, "name": "flower", "namespace": "apps", "version": "1", "comment": "",
            "labels": [
                {"srl": 1, "field": "part", "value": "deployment", "locationType": "DEPLOYMENT"},
                {"srl": 2, "field": "part", "value": "pod", "locationType": "SELECTOR"},
                {"srl": 3, "field": "part", "value": "pod", "locationType": "TEMPLATE"},
            ],
            "project": {
                "srl": 1, "owner": "oimy", "name": "flower-api", "branch": "main",
                "dockerfilePath": "./Dockerfile",
            },
            "deployment": {
                "srl": 1, "replicas": 2, "terminationGracePeriodSeconds": 45,
                "etcMap": {
                    "nodeSelector": {"disk": "ssd"},
                    "strategy": {"type": "RollingUpdate", "rollingUpdate": {"maxSurge": 1, "maxUnavailable": 0}},
                },
                "containers": [make_container()],
            },
            "environments": [{"srl": 1, "name": "PROFILE", "value": "prod"}],
            "volumes": [{
                "srl": 1, "name": "config", "sourceName": "flower-secret", "sourceKey": "app.yaml",
                "sourceType": "SECRET",
                "mounts": [{
                    "containerSrl": 1, "volumeSrl": 1, "path": "/config", "subPath": None, "readOnly": True,
                }],
            }],
            "secretStorages": [
                {"name": "flower-secret", "path": "kv/flower", "fileName": "app.yaml", "formType": "YAML"},
            ],
            "services": [{
                "srl": 1, "name": "flower-web", "serviceType": "CLUSTER_IP", "protocolType": "TCP",
                "port": 80, "targetPort": 8080,
            }],
            **overrides,
        })

    return make


def make_container(**overrides) -> dict:
    return {
        "srl": 1, "deploymentSrl": 1, "name": "api", "image": "oimd/flower-api",
        "imagePullPolicy": "IF_NOT_PRESENT", "initialized": False,
        "etcMap": {"ports": [8080]},
        "probeMap": {"readinessProbe": {"httpGet": {"path": "/health", "port": 8080}}},
        "resourceMap": {"limits": {"cpu": "1"}},
        **overrides,
    }


@pytest.fixture
def make_deployment_map():
    def make(*images: str) -> dict:
        return {
            "srl": 1, "replicas": 1, "terminationGracePeriodSeconds": 30,
            "containers": [
                make_container(srl=index, name=f"c{index}", image=image) for index, image in enumerate(images)
            ],
        }

    return make
