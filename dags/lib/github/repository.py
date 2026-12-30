# %%
import base64
import logging
import os
import shutil
import subprocess
from pathlib import Path

from airflow.sdk import BaseHook
from airflow.sdk.exceptions import AirflowNotFoundException

log = logging.getLogger(__name__)


class GithubRepository:
    token: str

    def __init__(self, token: str = ""):
        self.token = token

    @staticmethod
    def from_connection(connection_id: str = "github") -> "GithubRepository":
        try:
            connection = BaseHook.get_connection(connection_id)
        except AirflowNotFoundException:
            log.warning("connection '%s' is not defined, only public repositories can be cloned", connection_id)
            return GithubRepository()
        return GithubRepository(token=connection.password or "")

    def _make_git_env(self) -> dict[str, str]:
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        if self.token:
            credential = base64.b64encode(f"x-access-token:{self.token}".encode()).decode()
            env.update({
                "GIT_CONFIG_COUNT": "1",
                "GIT_CONFIG_KEY_0": "http.https://github.com/.extraHeader",
                "GIT_CONFIG_VALUE_0": f"Authorization: Basic {credential}",
            })
        return env

    def download(self, author: str, name: str, branch: str, path: Path):
        repo_url = f"https://github.com/{author}/{name}.git"
        if path.exists():
            shutil.rmtree(path)

        result = subprocess.run(
            ["git", "clone", "--branch", branch, repo_url, str(path)],
            capture_output=True,
            text=True,
            timeout=300,
            env=self._make_git_env(),
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"git clone failed: {author}/{name}@{branch} (exit {result.returncode}): {result.stderr.strip()}"
            )
        return result

    def make_download_dir_path(self, name: str) -> Path:
        dir_path = Path(f"/tmp/github/repo/{name}").resolve()
        dir_path.mkdir(parents=True, exist_ok=True)
        return dir_path
