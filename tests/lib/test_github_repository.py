import base64
import subprocess
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from airflow.sdk.exceptions import AirflowNotFoundException

from lib.github.repository import BaseHook, GithubRepository

TOKEN = "github_pat_secret"
CREDENTIAL = base64.b64encode(f"x-access-token:{TOKEN}".encode()).decode()


def download(repository: GithubRepository, path, returncode: int = 0, stderr: str = ""):
    completed = subprocess.CompletedProcess([], returncode, stdout="", stderr=stderr)
    with patch("lib.github.repository.subprocess.run", return_value=completed) as run:
        repository.download(author="oimy", name="app", branch="main", path=path)
    return run.call_args


def test_reads_the_token_from_the_connection():
    with patch.object(BaseHook, "get_connection", return_value=SimpleNamespace(password=TOKEN)) as get_connection:
        assert GithubRepository.from_connection().token == TOKEN
    get_connection.assert_called_once_with("github")


def test_clones_anonymously_without_the_connection(tmp_path):
    with patch.object(BaseHook, "get_connection", side_effect=AirflowNotFoundException("missing")):
        repository = GithubRepository.from_connection()
    call = download(repository, tmp_path / "app")
    assert "GIT_CONFIG_VALUE_0" not in call.kwargs["env"]


def test_passes_the_token_only_through_the_environment(tmp_path):
    call = download(GithubRepository(token=TOKEN), tmp_path / "app")
    assert call.kwargs["env"]["GIT_CONFIG_VALUE_0"] == f"Authorization: Basic {CREDENTIAL}"
    assert call.kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert TOKEN not in str(call.args)
    assert CREDENTIAL not in str(call.args)


def test_reports_the_git_error_without_the_token(tmp_path):
    with pytest.raises(RuntimeError, match="Remote branch main not found") as error:
        download(GithubRepository(token=TOKEN), tmp_path / "app", 128, "fatal: Remote branch main not found")
    assert TOKEN not in str(error.value)
    assert CREDENTIAL not in str(error.value)
