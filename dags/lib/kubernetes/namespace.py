import logging

from kubernetes import client
from kubernetes.client import ApiException


class KubernetesNamespace:
    core_v1: client.CoreV1Api
    log: logging.Logger

    def __init__(self, core_v1: client.CoreV1Api):
        self.core_v1 = core_v1
        self.log = logging.getLogger(__name__)

    def put_namespace(self, namespace: str):
        try:
            self.core_v1.read_namespace(name=namespace)
        except ApiException as e:
            if e.status == 404:
                self.log.info("Creating namespace: %s", namespace)
                self.core_v1.create_namespace(
                    body=client.V1Namespace(metadata=client.V1ObjectMeta(name=namespace))
                )
            else:
                raise
