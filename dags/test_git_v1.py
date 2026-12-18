import logging

from airflow.sdk import DAG, task
from airflow.sdk.definitions.param import ParamsDict, Param

from lib.github.repository import GithubRepository

log = logging.getLogger(__name__)

PARAMS = ParamsDict(
    {
        "author": Param(type="string", name="Author", default="oimy"),
        "name": Param(type="string", name="Name", default="authezat-api"),
        "branch": Param(type="string", name="Branch", default="main"),
    }
)

with DAG(dag_id="test_git_v1", params=PARAMS) as dag:
    @task
    def download(**context):
        author = context["params"]["author"]
        name = context["params"]["name"]
        branch = context["params"]["branch"]

        repo = GithubRepository()
        download_result = repo.download(author, name, branch)
        log.info(download_result)


    # noinspection All
    download()
