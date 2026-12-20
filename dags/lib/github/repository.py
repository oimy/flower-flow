# %%
import shutil
import subprocess
from pathlib import Path


class GithubRepository:
    token: str

    def __init__(self, token: str = ""):
        self.token = token

    def download(self, author: str, name: str, branch: str, path: Path):
        if self.token:
            repo_url = f"https://{self.token}@github.com/{author}/{name}.git"
        else:
            repo_url = f"https://github.com/{author}/{name}.git"
        if path.exists():
            shutil.rmtree(path)

        result = subprocess.run(
            ["git", "clone", "--branch", branch, repo_url, str(path)],
            capture_output=True,
            text=True,
            check=True,
            timeout=300
        )
        return result

    def make_download_dir_path(self, name: str) -> Path:
        dir_path = Path(f"/tmp/github/repo/{name}").resolve()
        dir_path.mkdir(parents=True, exist_ok=True)
        return dir_path
