from pydantic import Field

from lib.flower.models import CamelBaseModel
from lib.flower.models.deployment import DeploymentModel
from lib.flower.models.environment import EnvironmentModel
from lib.flower.models.label import LabelModel
from lib.flower.models.project import ProjectModel
from lib.flower.models.secret_storage import SecretStorageModel
from lib.flower.models.service import ServiceModel
from lib.flower.models.volume import VolumeModel


class ApplicationCompactModel(CamelBaseModel):
    srl: int
    name: str
    namespace: str
    version: str
    comment: str


class ApplicationModel(CamelBaseModel):
    srl: int
    name: str
    namespace: str
    version: str
    comment: str

    labels: list[LabelModel] = Field(default_factory=list)
    deployment: DeploymentModel
    environments: list[EnvironmentModel] = Field(default_factory=list)
    volumes: list[VolumeModel] = Field(default_factory=list)
    secret_storages: list[SecretStorageModel] = Field(default_factory=list)
    project: ProjectModel
    services: list[ServiceModel] = Field(default_factory=list)
