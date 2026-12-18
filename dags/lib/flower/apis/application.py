from lib.flower.api import FlowerApi
from lib.flower.models.application import ApplicationModel, ApplicationCompactModel


class ApplicationApi(FlowerApi):
    def get_applications(self) -> list[ApplicationCompactModel]:
        path = "/applications"

        return self._get(path, model=ApplicationCompactModel).validate_all()

    def get_application(self, srl: int) -> ApplicationModel:
        path = f"/applications/{srl}"

        return self._get(path, model=ApplicationModel).validate()
