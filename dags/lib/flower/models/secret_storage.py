from enum import Enum

from lib.flower.models import CamelBaseModel


class SecretFormType(str, Enum):
    JSON = 'JSON'
    YAML = 'YAML'
    KEY_VALUE = 'KEY_VALUE'


class SecretStorageModel(CamelBaseModel):
    name: str
    path: str
    file_name: str
    form_type: SecretFormType
