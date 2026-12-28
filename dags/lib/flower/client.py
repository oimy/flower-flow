from airflow.sdk import BaseHook

from lib.flower import ApiClient, ApiAuth
from lib.flower.apis.application import ApplicationApi
from lib.flower.apis.build import BuildJobApi
from lib.flower.apis.deploy import DeployJobApi
from lib.flower.apis.vault import VaultApi
from lib.flower.auth import EdgeAuth


class FlowerClient(ApiClient):
    base_url: str
    auth: ApiAuth

    @property
    def applications(self):
        return ApplicationApi(self)

    @property
    def build_jobs(self):
        return BuildJobApi(self)

    @property
    def deploy_jobs(self):
        return DeployJobApi(self)

    @property
    def vaults(self):
        return VaultApi(self)

    def __init__(self, base_url: str, auth: ApiAuth):
        self.base_url = base_url
        self.auth = auth

    @staticmethod
    def from_connection(connection_id: str = "api_flower") -> 'FlowerClient':
        hook = BaseHook.get_connection(connection_id)
        auth_url = f"{hook.host}:{hook.port}"
        flower_url = f"{hook.host}:{hook.port}/app/flower/v1"

        auth = EdgeAuth(base_url=auth_url, name=hook.login, key=hook.password)
        return FlowerClient(base_url=flower_url, auth=auth)
