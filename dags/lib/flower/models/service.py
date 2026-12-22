from lib.flower.models import CamelBaseModel


class ServiceModel(CamelBaseModel):
    srl: int
    name: str
    service_type: str
    protocol_type: str
    port: int
    target_port: int
    node_port: int | None = None
