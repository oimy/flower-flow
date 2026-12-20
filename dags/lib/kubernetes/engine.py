import time
from typing import Callable

from kubernetes import client
from kubernetes.client import V1Pod


def do_nothing():
    pass


class KubernetesDeploymentTracer:
    apps_v1: client.AppsV1Api
    core_v1: client.CoreV1Api

    _on_waiting: Callable[..., None] = do_nothing
    _on_container_creating: Callable[..., None] = do_nothing
    _on_running: Callable[..., None] = do_nothing
    _on_crash_loop_back: Callable[..., None] = do_nothing
    _on_image_pull_back: Callable[..., None] = do_nothing
    _on_failed: Callable[..., None] = do_nothing

    def __init__(self, apps_v1: client.AppsV1Api, core_v1: client.CoreV1Api):
        self.apps_v1 = apps_v1
        self.core_v1 = core_v1

    def on_waiting(self, func: Callable[..., None]):
        self._on_waiting = func

    def on_container_creating(self, func: Callable[..., None]):
        self._on_container_creating = func

    def on_crash_loop_back(self, func: Callable[..., None]):
        self._on_crash_loop_back = func

    def on_image_pull_back(self, func: Callable[..., None]):
        self._on_image_pull_back = func

    def on_running(self, func: Callable[..., None]):
        self._on_running = func

    def on_failed(self, func: Callable[..., None]):
        self._on_failed = func

    def _trace_pod(self, pod: V1Pod) -> bool:
        if pod.status.phase == "Pending":
            if not pod.status.container_statuses:
                self._on_waiting("Pending")
                return False

            for container_status in pod.status.container_statuses:
                if container_status.state.waiting:
                    reason = container_status.state.waiting.reason
                    message = container_status.state.waiting.message or reason
                    
                    if reason == "ContainerCreating":
                        self._on_container_creating(message)
                        return False

                    if reason in ["ImagePullBackOff", "ErrImagePull"]:
                        self._on_image_pull_back(message)
                        return False

                    if reason == "CrashLoopBackOff":
                        self._on_crash_loop_back(message)
                        return False

                    self._on_waiting(message)
                    return False
        
        if pod.status.phase == "Running":
            self._on_running("Running")
            return True

        if pod.status.phase == "Succeeded":
            return True

        if pod.status.phase == "Failed":
            if pod.status.container_statuses:
                for container_status in pod.status.container_statuses:
                    if container_status.state.terminated:
                        message = container_status.state.terminated.message or container_status.state.terminated.reason
                        self._on_failed(message)
                        return False

            self._on_failed("Unknown failure")
            return True
            
        return False

    def trace(self, name: str, namespace: str):
        timeout = 600
        start_time = time.time()

        while time.time() - start_time < timeout:
            pods = self.core_v1.list_namespaced_pod(namespace=namespace, label_selector=f"app={name}")
            if not pods.items:
                time.sleep(5)
                continue

            pod = sorted(pods.items, key=lambda p: p.metadata.creation_timestamp, reverse=True)[0]
            if self._trace_pod(pod):
                return

            time.sleep(5)

        raise Exception("Deployment timeout")
