import json
from typing import Any, NamedTuple

import yaml

from lib.flower.client import FlowerClient
from lib.flower.models.application import ApplicationModel
from lib.flower.models.deploy_job import DeployJobModel
from lib.flower.models.secret_storage import SecretFormType
from lib.vault.auth import VaultAuth


class SecretFile(NamedTuple):
    secret_name: str
    file_name: str
    content: str


def format_secret(form_type: SecretFormType, values: dict[str, Any]) -> str:
    if form_type == SecretFormType.JSON:
        return json.dumps(values)
    if form_type == SecretFormType.YAML:
        return yaml.dump(values, default_flow_style=False)
    if form_type == SecretFormType.KEY_VALUE:
        return "\n".join(f"{key}={value}" for key, value in values.items())
    raise ValueError(f"invalid secret form type: {form_type}")


def read_secrets(
    deploy_job: DeployJobModel,
    application: ApplicationModel,
    flower_client: FlowerClient,
    vault_auth: VaultAuth,
) -> list[SecretFile]:
    """Vault에서 시크릿을 읽습니다. 토큰과 시크릿은 로그나 XCom에 남기지 않습니다."""
    vaults = flower_client.vaults
    user_token = vaults.user_login(username=vault_auth.username, password=vault_auth.password)
    secret_id = vaults.unwrap_secret_id(secret_id=deploy_job.secret_id, token=user_token)
    token = vaults.approle_login(role_id=deploy_job.role_id, secret_id=secret_id)

    return [
        SecretFile(
            secret_name=storage.name,
            file_name=storage.file_name,
            content=format_secret(storage.form_type, vaults.get_secret(secret_path=storage.path, token=token)),
        )
        for storage in application.secret_storages
    ]
