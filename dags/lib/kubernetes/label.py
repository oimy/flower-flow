import logging

from lib.flower.models.label import LabelLocationType, LabelModel


class KubernetesLabel:
    log: logging.Logger

    def __init__(self):
        self.log = logging.getLogger(__name__)

    def make_all(self, labels: list[LabelModel], location_type: LabelLocationType) -> dict[str, str]:
        return {
            label.field: label.value
            for label in labels
            if label.location_type == location_type
        }
