# %%
import shutil
import subprocess
from pathlib import Path


class GithubRepository:
    token: str

    def __init__(self, token: str = ""):
        self.token = token

    def download(self, author: str, name: str, branch: str):
        if self.token:
            repo_url = f"https://{self.token}@github.com/{author}/{name}.git"
        else:
            repo_url = f"https://github.com/{author}/{name}.git"
        download_dir_path = self.make_download_dir_path(name)
        if download_dir_path.exists():
            shutil.rmtree(download_dir_path)

        result = subprocess.run(
            ["git", "clone", "--branch", branch, repo_url, str(download_dir_path)],
            capture_output=True,
            text=True,
            check=True,
            timeout=300
        )
        return result

    def make_download_dir_path(self, name: str) -> Path:
        return Path(f"/tmp/github/repo/{name}").resolve()
