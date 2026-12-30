from typing import Any

from pydantic import Field

from lib.flower.models import CamelBaseModel


class ContainerModel(CamelBaseModel):
    args: list[Any] = Field(default_factory=list)
    deployment_srl: int
    entrypoints: list[Any] = Field(default_factory=list)
    etc_map: dict[str, Any] = Field(default_factory=dict)
    image: str
    image_pull_policy: str
    initialized: bool
    name: str
    probe_map: dict[str, Any] = Field(default_factory=dict)
    resource_map: dict[str, Any] = Field(default_factory=dict)
    srl: int


class DeploymentModel(CamelBaseModel):
    srl: int
    replicas: int
    termination_grace_period_seconds: int
    etc_map: dict[str, Any] = Field(default_factory=dict)
    containers: list[ContainerModel] = Field(default_factory=list)
