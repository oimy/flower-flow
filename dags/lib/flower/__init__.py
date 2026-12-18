from abc import ABCMeta


class ApiAuth(metaclass=ABCMeta):
    @property
    def token(self):
        return None

    def login(self):
        pass

    def refresh(self):
        pass


class ApiClient:
    base_url: str
    auth: ApiAuth
