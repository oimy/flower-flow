from enum import Enum

from kubernetes import client
from pydantic import BaseModel

from lib.flower.models.environment import EnvironmentModel
from lib.flower.models.volume import VolumeModel


class ImagePullPolicy(str, Enum):
    ALWAYS = "Always"
    IF_NOT_PRESENT = "IfNotPresent"
    NEVER = "Never"

    @staticmethod
    def from_name(name: str):
        if name == "ALWAYS":
            return ImagePullPolicy.ALWAYS
        if name == "IF_NOT_PRESENT":
            return ImagePullPolicy.IF_NOT_PRESENT
        if name == "NEVER":
            return ImagePullPolicy.NEVER

        raise ValueError(f"invalid ImagePullPolicy name: {name}")


class KubernetesEnvironment(BaseModel):
    name: str
    value: str

    @staticmethod
    def from_models(environments: list[EnvironmentModel]) -> 'list[KubernetesEnvironment]':
        return [
            KubernetesEnvironment(
                name=environment.name,
                value=environment.value,
            )
            for environment in environments
        ]


class KubernetesVolumeMount(BaseModel):
    name: str
    mount_path: str
    read_only: bool
    sub_path: str | None = None

    @staticmethod
    def from_models(volumes: list[VolumeModel], container_srl: int) -> 'list[KubernetesVolumeMount]':
        volume_mounts = []
        for volume in volumes:
            for mount in volume.mounts:
                if mount.container_srl != container_srl:
                    continue
                volume_mount = KubernetesVolumeMount(
                    name=volume.name,
                    mount_path=mount.path,
                    read_only=mount.read_only,
                )
                if mount.sub_path:
                    volume_mount.sub_path = mount.sub_path

                volume_mounts.append(volume_mount)

        return volume_mounts


class KubernetesResourceRequirements(BaseModel):
    limits: dict[str, str]
    requests: dict[str, str]

    @staticmethod
    def from_dict(resource_dict: dict) -> 'KubernetesResourceRequirements | None':
        if 'limits' not in resource_dict and 'requests' not in resource_dict:
            return None

        return KubernetesResourceRequirements(
            limits=resource_dict.get('limits', {}),
            requests=resource_dict.get('requests', {}),
        )


class KubernetesProbe(BaseModel):
    path: str | None
    port: int | str | None
    initial_delay_seconds: int | None
    period_seconds: int | None
    timeout_seconds: int | None
    failure_threshold: int | None

    @staticmethod
    def from_dict(probe_dict: dict | None) -> 'KubernetesProbe | None':
        if not probe_dict:
            return None

        path = None
        port = None

        if 'httpGet' in probe_dict:
            path = probe_dict['httpGet'].get('path', None)
            port = probe_dict['httpGet'].get('port', None)
        initial_delay_seconds = probe_dict.get('initialDelaySeconds', None)
        period_seconds = probe_dict.get('periodSeconds', None)
        timeout_seconds = probe_dict.get('timeoutSeconds', None)
        failure_threshold = probe_dict.get('failureThreshold', None)

        return KubernetesProbe(
            path=path,
            port=port,
            initial_delay_seconds=initial_delay_seconds,
            period_seconds=period_seconds,
            timeout_seconds=timeout_seconds,
            failure_threshold=failure_threshold,
        )


class KubernetesContainerPort(BaseModel):
    name: str | None = 'http'
    container_port: int
    protocol: str | None = "TCP"

    @staticmethod
    def from_ports(ports: list[int]) -> 'list[KubernetesContainerPort]':
        if not isinstance(ports, list) or not ports:
            return []

        container_ports = []
        for port in ports:
            if isinstance(port, int):
                container_ports.append(KubernetesContainerPort(container_port=port))
            if not isinstance(port, dict) or 'containerPort' not in port:
                continue
            protocol = port.get('protocol', 'TCP')
            name = port.get('name', 'http')
            container_ports.append(
                KubernetesContainerPort(name=name, container_port=port['containerPort'], protocol=protocol)
            )

        return container_ports


class KubernetesContainer:
    def make_init(
        self,
        name: str,
        image: str,
        image_pull_policy: ImagePullPolicy,
        command: list[str],
        args: list[str],
        ports: list[KubernetesContainerPort],
        env: list[KubernetesEnvironment],
        volume_mounts: list[KubernetesVolumeMount],
        resources: KubernetesResourceRequirements | None,
    ) -> client.V1Container:
        v1_container_ports: list[client.V1ContainerPort] = [
            client.V1ContainerPort(
                name=port.name,
                container_port=port.container_port,
                protocol=port.protocol,
            )
            for port in ports
        ]

        v1_env_vars: list[client.V1EnvVar] = [
            client.V1EnvVar(name=environment.name, value=environment.value)
            for environment in env
        ]

        v1_volume_mounts = [
            client.V1VolumeMount(
                name=volume_mount.name,
                mount_path=volume_mount.mount_path,
                sub_path=volume_mount.sub_path,
                read_only=volume_mount.read_only,
            )
            for volume_mount in volume_mounts
        ]

        v1_container = client.V1Container(
            name=name,
            image=image,
            image_pull_policy=image_pull_policy.value,
            command=command,
            args=args,
            ports=v1_container_ports,
            env=v1_env_vars,
            volume_mounts=v1_volume_mounts,
        )

        if resources:
            v1_container.resources = client.V1ResourceRequirements(
                limits=resources.limits,
                requests=resources.requests
            )

        return v1_container

    def make(
        self,
        name: str,
        image: str,
        image_pull_policy: ImagePullPolicy,
        command: list[str],
        args: list[str],
        ports: list[KubernetesContainerPort],
        env: list[KubernetesEnvironment],
        volume_mounts: list[KubernetesVolumeMount],
        resources: KubernetesResourceRequirements | None,
        startup_probe: KubernetesProbe | None,
        liveness_probe: KubernetesProbe | None,
        readiness_probe: KubernetesProbe | None,
    ) -> client.V1Container:
        v1_container = self.make_init(
            name=name,
            image=image,
            image_pull_policy=image_pull_policy,
            command=command,
            args=args,
            ports=ports,
            env=env,
            volume_mounts=volume_mounts,
            resources=resources,
        )

        if startup_probe:
            v1_container.startup_probe = client.V1Probe(
                http_get=client.V1HTTPGetAction(
                    path=startup_probe.path,
                    port=startup_probe.port,
                ),
                initial_delay_seconds=startup_probe.initial_delay_seconds,
                period_seconds=startup_probe.period_seconds,
                timeout_seconds=startup_probe.timeout_seconds,
                failure_threshold=startup_probe.failure_threshold,
            )

        if liveness_probe:
            v1_container.liveness_probe = client.V1Probe(
                http_get=client.V1HTTPGetAction(
                    path=liveness_probe.path,
                    port=liveness_probe.port,
                ),
                initial_delay_seconds=liveness_probe.initial_delay_seconds,
                period_seconds=liveness_probe.period_seconds,
                timeout_seconds=liveness_probe.timeout_seconds,
                failure_threshold=liveness_probe.failure_threshold,
            )

        if readiness_probe:
            v1_container.readiness_probe = client.V1Probe(
                http_get=client.V1HTTPGetAction(
                    path=readiness_probe.path,
                    port=readiness_probe.port,
                ),
                initial_delay_seconds=readiness_probe.initial_delay_seconds,
                period_seconds=readiness_probe.period_seconds,
                timeout_seconds=readiness_probe.timeout_seconds,
                failure_threshold=readiness_probe.failure_threshold,
            )

        return v1_container

    def make_image(
        self,
        application_name: str,
        container_image: str,
        build_job_image_tag: str,
    ) -> str:
        if application_name in container_image:
            return f"oimd/{application_name}:{build_job_image_tag}"
        return container_image
