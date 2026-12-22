from enum import Enum

from kubernetes import client


class KubernetesVolumeType(str, Enum):
    EMPTY_DIR = 'EMPTY_DIR'
    SECRET = 'SECRET'
    CONFIG_MAP = 'CONFIG_MAP'
    PERSISTENT_VOLUME_CLAIM = 'PERSISTENT_VOLUME_CLAIM'

    @staticmethod
    def from_name(name: str) -> 'KubernetesVolumeType':
        if name == 'EMPTY_DIR':
            return KubernetesVolumeType.EMPTY_DIR
        if name == 'SECRET':
            return KubernetesVolumeType.SECRET
        if name == 'CONFIG_MAP':
            return KubernetesVolumeType.CONFIG_MAP
        if name == 'PERSISTENT_VOLUME_CLAIM':
            return KubernetesVolumeType.PERSISTENT_VOLUME_CLAIM

        raise ValueError(f"invalid volume type: {name}")


class KubernetesVolume:
    def make(
        self,
        name: str,
        volume_type: KubernetesVolumeType,
        secret_name: str | None = None,
        secret_item_key: str | None = None,
        secret_item_path: str | None = None,
    ) -> client.V1Volume:
        if volume_type == KubernetesVolumeType.SECRET:
            return client.V1Volume(
                name=name,
                secret=client.V1SecretVolumeSource(
                    secret_name=secret_name,
                    items=[
                        client.V1KeyToPath(
                            key=secret_item_key,
                            path=secret_item_path
                        )
                    ]
                )
            )

        elif volume_type == KubernetesVolumeType.EMPTY_DIR:
            return client.V1Volume(
                name=name,
                empty_dir=client.V1EmptyDirVolumeSource()
            )

        elif volume_type == KubernetesVolumeType.PERSISTENT_VOLUME_CLAIM:
            return client.V1Volume(
                name=name,
                persistent_volume_claim=client.V1PersistentVolumeClaimVolumeSource(
                    claim_name=secret_name
                )
            )

        elif volume_type == KubernetesVolumeType.CONFIG_MAP:
            return client.V1Volume(
                name=name,
                config_map=client.V1ConfigMapVolumeSource(
                    name=secret_name
                )
            )

        else:
            raise ValueError(f"invalid volume type: {volume_type}")
