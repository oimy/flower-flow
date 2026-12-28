from unittest.mock import create_autospec, patch

import pytest
from docker import APIClient
from docker.errors import APIError, ImageNotFound

from lib.docker.auth import DockerHook
from lib.docker.image import DOCKER_HUB_REGISTRY, DockerImage
from lib.docker.logging import DockerStreamError


@pytest.fixture
def client():
    return create_autospec(APIClient, instance=True)


def make_hook(host: str | None, port: int | None) -> DockerHook:
    hook = DockerHook()
    hook.connection = type("Connection", (), {
        "host": host, "port": port, "login": "user", "password": "token",
    })()
    return hook


class TestOpen:
    def test_connects_and_logs_in(self, client):
        with patch("lib.docker.image.APIClient", return_value=client) as api_client:
            DockerImage.open(make_hook("tcp://docker", 2375))
        api_client.assert_called_once_with("tcp://docker:2375")
        client.login.assert_called_once_with(
            username="user", password="token", registry=DOCKER_HUB_REGISTRY
        )

    def test_closes_the_client_when_login_fails(self, client):
        client.login.side_effect = APIError("unauthorized")
        with patch("lib.docker.image.APIClient", return_value=client):
            with pytest.raises(APIError):
                DockerImage.open(make_hook("tcp://docker", 2375))
        client.close.assert_called_once_with()

    @pytest.mark.xfail(strict=True, reason="host가 비면 주소가 None:None이 되어 로컬 소켓을 쓰지 않습니다.")
    def test_uses_the_local_socket_without_a_host(self, client):
        with patch("lib.docker.image.APIClient", return_value=client) as api_client:
            DockerImage.open(make_hook(None, None))
        assert api_client.call_args.args[0].startswith("unix://")


def test_build_fails_on_an_error_in_the_stream(client, tmp_path):
    client.build.return_value = iter([{"stream": "Step 1"}, {"error": "exit code 1"}])
    with pytest.raises(DockerStreamError, match="exit code 1"):
        DockerImage(client).build(tmp_path, "Dockerfile", "oimd/a", "t1")


def test_build_fails_when_the_image_is_missing(client, tmp_path):
    client.build.return_value = iter([])
    client.inspect_image.side_effect = ImageNotFound("missing")
    with pytest.raises(RuntimeError, match="oimd/a:t1"):
        DockerImage(client).build(tmp_path, "Dockerfile", "oimd/a", "t1")


def test_push_fails_on_an_error_in_the_stream(client):
    client.push.return_value = iter([{"errorDetail": {"message": "denied"}}])
    with pytest.raises(DockerStreamError, match="denied"):
        DockerImage(client).push("oimd/a", "t1")


def test_closes_the_client(client):
    with DockerImage(client):
        pass
    client.close.assert_called_once_with()
