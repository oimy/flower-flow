from types import SimpleNamespace
from unittest.mock import patch

from lib.vault.auth import BaseHook, VaultAuth


def test_reads_the_vault_connection_and_hides_the_password():
    connection = SimpleNamespace(login="flow", password="hunter2")
    with patch.object(BaseHook, "get_connection", return_value=connection) as get_connection:
        auth = VaultAuth.from_connection()
    get_connection.assert_called_once_with("vault")
    assert auth == VaultAuth(username="flow", password="hunter2")
    assert "hunter2" not in repr(auth)
