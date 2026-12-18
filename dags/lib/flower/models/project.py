from lib.flower.models import CamelBaseModel


class ProjectModel(CamelBaseModel):
    branch: str
    dockerfile_path: str
    name: str
    owner: str
    srl: int
