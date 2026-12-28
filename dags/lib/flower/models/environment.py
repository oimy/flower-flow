from lib.flower.models import CamelBaseModel


class EnvironmentModel(CamelBaseModel):
    srl: int
    name: str
    value: str
