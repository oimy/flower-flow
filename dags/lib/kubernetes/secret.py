import base64
import json
import logging

from kubernetes import client


class KubernetesSecret:
    core_v1: client.CoreV1Api
    log: logging.Logger

    def __init__(self, core_v1: client.CoreV1Api):
        self.core_v1 = core_v1
        self.log = logging.getLogger(__name__)

    def make(self, application_name: str, name: str, namespace: str, field: str, value: str) -> client.V1Secret:
        metadata = client.V1ObjectMeta(
            name=name,
            namespace=namespace,
            labels={"app": application_name},
        )

        return client.V1Secret(
            api_version="v1",
            kind="Secret",
            metadata=metadata,
            type="Opaque",
            string_data={field: value}
        )

    def make_docker_registry(
        self, name: str, namespace: str, registry: str, username: str, password: str
    ) -> client.V1Secret:
        auth = base64.b64encode(f"{username}:{password}".encode()).decode()
        docker_config = {"auths": {registry: {"username": username, "password": password, "auth": auth}}}

        return client.V1Secret(
            api_version="v1",
            kind="Secret",
            metadata=client.V1ObjectMeta(name=name, namespace=namespace),
            type="kubernetes.io/dockerconfigjson",
            string_data={".dockerconfigjson": json.dumps(docker_config)}
        )

    def apply(self, secret: client.V1Secret):
        try:
            self.log.info("updating existing Secret: %s", secret.metadata.name)
            self.core_v1.replace_namespaced_secret(
                name=secret.metadata.name,
                namespace=secret.metadata.namespace,
                body=secret
            )
        except client.exceptions.ApiException as e:
            if e.status == 404:
                self.log.info("secret not exists, creating new Secret: %s", secret.metadata.name)
                self.core_v1.create_namespaced_secret(
                    namespace=secret.metadata.namespace,
                    body=secret
                )
            else:
                raise e
