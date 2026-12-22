import logging
from enum import Enum

from kubernetes import client


class ServiceType(str, Enum):
    CLUSTER_IP = 'ClusterIP'
    NODE_PORT = 'NodePort'
    LOAD_BALANCER = 'LoadBalancer'
    EXTERNAL_NAME = 'ExternalName'

    @staticmethod
    def from_name(name: str) -> 'ServiceType':
        if name == 'CLUSTER_IP':
            return ServiceType.CLUSTER_IP
        if name == 'NODE_PORT':
            return ServiceType.NODE_PORT
        if name == 'LOAD_BALANCER':
            return ServiceType.LOAD_BALANCER
        if name == 'EXTERNAL_NAME':
            return ServiceType.EXTERNAL_NAME
        raise ValueError(f'invalid service type: {name}')


class KubernetesService:
    core_v1: client.CoreV1Api
    log: logging.Logger

    def __init__(self, core_v1: client.CoreV1Api):
        self.core_v1 = core_v1
        self.log = logging.getLogger(__name__)

    def make(
        self,
        name: str,
        namespace: str,
        service_type: str,
        protocol: str,
        port: int,
        target_port: int,
        node_port: int | None = None
    ) -> client.V1Service:
        metadata = client.V1ObjectMeta(
            name=name,
            namespace=namespace,
            labels={"app": name},
        )

        service_type = ServiceType.from_name(service_type)

        spec = client.V1ServiceSpec(
            type=service_type.value,
            selector={"app": name},
            ports=[
                client.V1ServicePort(
                    name=name,
                    protocol=protocol,
                    port=port,
                    target_port=target_port,
                    node_port=node_port
                )
            ]
        )

        return client.V1Service(
            api_version="v1",
            kind="Service",
            metadata=metadata,
            spec=spec
        )

    def apply(self, service: client.V1Service):
        try:
            self.log.info("updating existing Service: %s", service.metadata.name)
            self.core_v1.replace_namespaced_service(
                name=service.metadata.name,
                namespace=service.metadata.namespace,
                body=service
            )
        except client.rest.ApiException as e:
            if e.status != 404:
                raise e
            self.log.info("creating new Service: %s", service.metadata.name)
            self.core_v1.create_namespaced_service(
                namespace=service.metadata.namespace,
                body=service
            )
