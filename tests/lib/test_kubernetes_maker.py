from unittest.mock import create_autospec, patch

import pytest
from kubernetes import client, config

from lib.kubernetes import KubernetesMaker


@pytest.fixture
def loaders():
    with patch.object(config, "load_incluster_config") as incluster, patch.object(config, "load_kube_config") as kube:
        yield incluster, kube


def test_open_uses_the_cluster_config_inside_a_cluster(loaders):
    incluster, kube = loaders
    maker = KubernetesMaker.open()
    incluster.assert_called_once_with()
    kube.assert_not_called()
    assert isinstance(maker.core_v1, client.CoreV1Api)
    assert isinstance(maker.apps_v1, client.AppsV1Api)


def test_open_falls_back_to_the_local_config(loaders):
    incluster, kube = loaders
    incluster.side_effect = config.ConfigException("not in a cluster")
    KubernetesMaker.open()
    kube.assert_called_once_with()


def test_closes_both_clients():
    core_v1 = create_autospec(client.CoreV1Api, instance=True)
    apps_v1 = create_autospec(client.AppsV1Api, instance=True)
    maker = KubernetesMaker(core_v1=core_v1, apps_v1=apps_v1)
    with maker as opened:
        assert opened is maker
    core_v1.close.assert_called_once_with()
    apps_v1.close.assert_called_once_with()
