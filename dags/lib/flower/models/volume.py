from enum import Enum

from pydantic import Field

from lib.flower.models import CamelBaseModel


class VolumeMountModel(CamelBaseModel):
    container_srl: int
    volume_srl: int
    path: str
    sub_path: str | None
    read_only: bool


class VolumeSourceType(str, Enum):
    CONFIG_MAP = 'CONFIG_MAP'
    SECRET = 'SECRET'
    EMPTY_DIR = 'EMPTY_DIR'
    PERSISTENT_VOLUME_CLAIM = 'PERSISTENT_VOLUME_CLAIM'


class VolumeModel(CamelBaseModel):
    srl: int
    name: str
    source_name: str
    source_key: str
    source_type: VolumeSourceType
    mounts: list[VolumeMountModel] = Field(default_factory=list)
