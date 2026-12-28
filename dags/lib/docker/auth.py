from airflow.sdk import BaseHook, Connection
from pydantic.v1 import BaseModel, Field


class DockerAuth(BaseModel):
    username: str = Field(default='unknown')
    access_token: str = Field(default='unknown')


class DockerHook:
    connection: Connection = None
    connection_id: str

    def __init__(self, connection_id: str = "docker"):
        self.connection_id = connection_id

    def _refresh_connection(self):
        self.connection = BaseHook.get_connection(self.connection_id)

    @property
    def user(self) -> DockerAuth:
        if not self.connection:
            self._refresh_connection()

        return DockerAuth(username=self.connection.login, access_token=self.connection.password)

    @property
    def url(self) -> str | None:
        if not self.connection:
            self._refresh_connection()

        if not self.connection.host or not self.connection.port:
            return None
        return f'{self.connection.host}:{self.connection.port}'
