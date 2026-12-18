import requests

from lib.flower import ApiAuth


class EdgeAuth(ApiAuth):
    base_url: str
    name: str
    key: str
    access_token: str = None
    refresh_token: str = None

    def __init__(self, base_url: str, name: str, key: str):
        self.base_url = base_url
        self.name = name
        self.key = key

    @property
    def token(self):
        if self.access_token is None:
            self.login()
        return self.access_token

    def login(self):
        response = requests.post(
            url=self.base_url + "/edge/sign/app/in",
            json={"name": self.name, "key": self.key}
        )
        if response.status_code != 200:
            raise ValueError(f"invalid response: {response.text}")

        response_dict = response.json()
        self.access_token = response_dict["access"]
        self.refresh_token = response_dict["refresh"]

    def refresh(self, retried: bool = False):
        response = requests.post(
            url=self.base_url + "/edge/sign/app/refresh",
            json={"name": self.name, "refreshToken": self.refresh_token}
        )
        if response.status_code == 403:
            if retried:
                raise ValueError("invalid refresh token")

            self.login()
            self.refresh(retried=True)
            return

        if response.status_code != 200:
            raise ValueError(f"invalid response: {response.text}")

        response_dict = response.json()
        self.access_token = response_dict["accessToken"]
