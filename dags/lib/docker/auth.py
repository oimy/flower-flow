from airflow.sdk import BaseHook
from pydantic.v1 import BaseModel, Field


class DockerAuth(BaseModel):
    username: str = Field(default='unknown')
    access_token: str = Field(default='unknown')


class DockerHook:
    @staticmethod
    def get_user(connection_id: str = "docker") -> DockerAuth:
        hook = BaseHook.get_connection(connection_id)
        return DockerAuth(username=hook.login, access_token=hook.password)
