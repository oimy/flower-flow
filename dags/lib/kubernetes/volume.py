from enum import Enum

from kubernetes import client


class KubernetesVolumeType(str, Enum):
    EMPTY_DIR = 'EMPTY_DIR'
    SECRET = 'SECRET'

    @staticmethod
    def from_name(name: str) -> 'KubernetesVolumeType':
        if name == 'EMPTY_DIR':
            return KubernetesVolumeType.EMPTY_DIR
        if name == 'SECRET':
            return KubernetesVolumeType.SECRET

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

        else:
            raise ValueError(f"invalid volume type: {volume_type}")
