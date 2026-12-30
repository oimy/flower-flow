import logging

from kubernetes import client


class KubernetesDeployment:
    apps_v1: client.AppsV1Api
    log: logging.Logger

    def __init__(self, apps_v1: client.AppsV1Api):
        self.apps_v1 = apps_v1
        self.log = logging.getLogger(__name__)

    def read(self, name: str, namespace: str) -> client.V1Deployment:
        return self.apps_v1.read_namespaced_deployment(name=name, namespace=namespace)

    def apply(self, deployment: client.V1Deployment, name: str, namespace: str):
        try:
            self.apps_v1.read_namespaced_deployment(
                name=name,
                namespace=namespace
            )
            self.log.info("Updating existing deployment: %s", name)
            self.apps_v1.replace_namespaced_deployment(
                name=name,
                namespace=namespace,
                body=deployment
            )

        except client.exceptions.ApiException as e:
            if e.status == 404:
                self.log.info("creating new deployment: %s", name)
                self.apps_v1.create_namespaced_deployment(namespace=namespace, body=deployment)
            else:
                raise

    def make(
        self,
        name: str,
        namespace: str,
        metadata_labels: dict[str, str],
        spec: client.V1DeploymentSpec
    ) -> client.V1Deployment:
        metadata = client.V1ObjectMeta(
            name=name,
            namespace=namespace,
            labels={"app": name, **metadata_labels}
        )

        deployment = client.V1Deployment(
            api_version="apps/v1",
            kind="Deployment",
            metadata=metadata,
            spec=spec
        )

        return deployment
