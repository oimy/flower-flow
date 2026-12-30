from airflow.sdk import BaseHook
from pydantic import BaseModel, Field


class VaultAuth(BaseModel):
    username: str
    password: str = Field(repr=False)

    @staticmethod
    def from_connection(connection_id: str = "vault") -> "VaultAuth":
        connection = BaseHook.get_connection(connection_id)
        return VaultAuth(username=connection.login, password=connection.password)
