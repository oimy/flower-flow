from kubernetes import client


class KubernetesPod:
    core_v1: client.CoreV1Api

    def __init__(self, core_v1: client.CoreV1Api):
        self.core_v1 = core_v1

    def find_all(self, namespace: str, labels: dict[str, str]) -> list[client.V1Pod]:
        label_selector = ",".join(f"{key}={value}" for key, value in labels.items())
        return self.core_v1.list_namespaced_pod(namespace=namespace, label_selector=label_selector).items
