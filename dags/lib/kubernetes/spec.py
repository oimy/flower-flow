from kubernetes import client
from pydantic import BaseModel


class RollingUpdateStrategy(BaseModel):
    max_unavailable: int
    max_surge: int

    @staticmethod
    def from_dict(strategy_dict: dict | None) -> 'RollingUpdateStrategy | None':
        if not strategy_dict:
            return None

        if strategy_dict.get("type", "") != "RollingUpdate":
            return None

        rolling_update_dict = strategy_dict.get("rollingUpdate", {})
        return RollingUpdateStrategy(
            max_unavailable=rolling_update_dict.get("maxUnavailable", 0),
            max_surge=rolling_update_dict.get("maxSurge", 0),
        )


class KubernetesSpec:
    def make(
        self,
        name: str,
        replicas: int,
        node_selector: dict[str, str] | None,
        selector_labels: dict[str, str],
        template_labels: dict[str, str],
        strategy: RollingUpdateStrategy | None,
        init_containers: list[client.V1Container],
        containers: list[client.V1Container],
        volumes: list[client.V1Volume],
        image_pull_secrets: list[str] | None = None,
    ) -> client.V1DeploymentSpec:
        pod_spec = client.V1PodSpec(
            init_containers=init_containers,
            containers=containers,
            volumes=volumes,
        )

        template = client.V1PodTemplateSpec(
            metadata=client.V1ObjectMeta(labels={"app": name, **template_labels}),
            spec=pod_spec
        )

        if image_pull_secrets:
            template.spec.image_pull_secrets = [
                client.V1LocalObjectReference(name=secret_name)
                for secret_name in image_pull_secrets
            ]

        if node_selector:
            template.spec.node_selector = node_selector

        selector = client.V1LabelSelector(
            match_labels={"app": name, **selector_labels}
        )

        spec = client.V1DeploymentSpec(
            replicas=replicas,
            selector=selector,
            template=template,
        )

        if strategy:
            spec.strategy = client.V1DeploymentStrategy(
                type="RollingUpdate",
                rolling_update=client.V1RollingUpdateDeployment(
                    max_unavailable=strategy.max_unavailable,
                    max_surge=strategy.max_surge
                )
            )

        return spec
