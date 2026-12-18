from lib.flower.models import CamelBaseModel


class ServiceModel(CamelBaseModel):
    srl: int
    name: str
    port: int
    protocol_type: str
    service_type: str
    target_port: int
    node_port: int | None = None
