from enum import Enum

from lib.flower.models import CamelBaseModel


class LabelLocationType(str, Enum):
    DEPLOYMENT = 'DEPLOYMENT'
    SELECTOR = 'SELECTOR'
    TEMPLATE = 'TEMPLATE'
    SERVICE = 'SERVICE'


class LabelModel(CamelBaseModel):
    field: str
    location_type: LabelLocationType
    srl: int
    value: str
