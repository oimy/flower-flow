from lib.flower.api import FlowerApi


class VaultApi(FlowerApi):
    def user_login(self, username: str, password: str) -> str:
        path = "/vault/auth/userpass/login"
        body = {"username": username, "password": password}

        response = self._post(path, body=body).execute()
        response.raise_for_status()
        return response.text

    def approle_login(self, role_id: str, secret_id: str) -> str:
        path = "/vault/auth/approle/login"
        body = {"roleId": role_id, "secretId": secret_id}

        response = self._post(path, body=body).execute()
        response.raise_for_status()
        return response.text

    def unwrap_secret_id(self, secret_id: str, token: str) -> str:
        path = "/vault/auth/approle/unwrap"
        body = {"secretId": secret_id}
        headers = {"X-Vault-Token": token}

        response = self._post(path, body=body, headers=headers).execute()
        response.raise_for_status()
        return response.text

    def get_secret(self, secret_path: str, token: str) -> dict:
        path = f"/vault/secret"
        param = {"path": secret_path}
        headers = {"X-Vault-Token": token}

        return self._get(path, param=param, headers=headers).execute().json()["data"]["data"]
