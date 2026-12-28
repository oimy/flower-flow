import logging
from pathlib import Path

from docker import APIClient
from docker.errors import ImageNotFound

from lib.docker.auth import DockerHook
from lib.docker.logging import DockerLogger

DOCKER_HUB_REGISTRY = "https://index.docker.io/v1/"


class DockerImage:
    def __init__(self, client: APIClient, log: logging.Logger | None = None):
        self.client = client
        self.log = log or logging.getLogger(__name__)
        self.stream_logger = DockerLogger(log=self.log)

    @staticmethod
    def open(docker_hook: DockerHook = DockerHook()) -> 'DockerImage':
        url = docker_hook.url or 'unix://var/run/docker.sock'
        image = DockerImage(APIClient(url))
        try:
            user = docker_hook.user
            image.login(username=user.username, password=user.access_token, registry=DOCKER_HUB_REGISTRY)

        except Exception:
            image.client.close()
            raise

        return image

    def __enter__(self) -> "DockerImage":
        return self

    def __exit__(self, *_) -> None:
        self.client.close()

    def login(self, username: str, password: str, registry: str = DOCKER_HUB_REGISTRY) -> None:
        self.client.login(username=username, password=password, registry=registry)

    def build(self, path: Path, dockerfile: str, repository: str, tag: str) -> None:
        image = f"{repository}:{tag}"
        stream = self.client.build(
            path=str(path),
            dockerfile=dockerfile,
            tag=image,
            rm=True,
            pull=True,
            decode=True,
        )
        self.stream_logger.consume(stream, stage="build")

        try:
            self.client.inspect_image(image)
        except ImageNotFound as exc:
            raise RuntimeError(f"no image is inspected: {image}") from exc

    def push(self, repository: str, tag: str) -> None:
        stream = self.client.push(repository=repository, tag=tag, stream=True, decode=True)
        self.stream_logger.consume(stream, stage="push")
