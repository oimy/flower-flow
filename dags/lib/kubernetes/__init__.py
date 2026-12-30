from kubernetes import client, config

from lib.kubernetes.container import KubernetesContainer
from lib.kubernetes.deployment import KubernetesDeployment
from lib.kubernetes.label import KubernetesLabel
from lib.kubernetes.namespace import KubernetesNamespace
from lib.kubernetes.pod import KubernetesPod
from lib.kubernetes.secret import KubernetesSecret
from lib.kubernetes.service import KubernetesService
from lib.kubernetes.spec import KubernetesSpec
from lib.kubernetes.volume import KubernetesVolume


class KubernetesMaker:
    apps_v1: client.AppsV1Api
    core_v1: client.CoreV1Api

    def __init__(self, core_v1: client.CoreV1Api, apps_v1: client.AppsV1Api):
        self.core_v1 = core_v1
        self.apps_v1 = apps_v1

    @staticmethod
    def open() -> 'KubernetesMaker':
        try:
            config.load_incluster_config()
        except config.ConfigException:
            config.load_kube_config()

        return KubernetesMaker(core_v1=client.CoreV1Api(), apps_v1=client.AppsV1Api())

    def __enter__(self) -> "KubernetesMaker":
        return self

    def __exit__(self, *_) -> None:
        self.core_v1.close()
        self.apps_v1.close()

    @property
    def namespaces(self):
        return KubernetesNamespace(core_v1=self.core_v1)

    @property
    def labels(self):
        return KubernetesLabel()

    @property
    def deployments(self):
        return KubernetesDeployment(apps_v1=self.apps_v1)

    @property
    def pods(self):
        return KubernetesPod(core_v1=self.core_v1)

    @property
    def specs(self):
        return KubernetesSpec()

    @property
    def volumes(self):
        return KubernetesVolume()

    @property
    def containers(self):
        return KubernetesContainer()

    @property
    def secrets(self):
        return KubernetesSecret(core_v1=self.core_v1)

    @property
    def services(self):
        return KubernetesService(core_v1=self.core_v1)
