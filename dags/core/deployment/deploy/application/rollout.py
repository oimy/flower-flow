from dataclasses import dataclass

from kubernetes import client

from lib.flower.models.deploy_job import DeployStep

# 시작할 때 한두 번 재시작하고 회복하는 앱을 실패로 보지 않습니다.
MAX_RESTARTS = 3


@dataclass(frozen=True)
class RolloutStatus:
    step: DeployStep
    message: str
    done: bool = False
    failed: bool = False


def judge_rollout(deployment: client.V1Deployment, pods: list[client.V1Pod]) -> RolloutStatus:
    """Deployment와 이번 배포가 만든 파드로 상태를 판정합니다. 완료 조건은 kubectl rollout status와 같습니다."""
    status = deployment.status
    if (status.observed_generation or 0) < deployment.metadata.generation:
        return RolloutStatus(DeployStep.WAITING, "waiting for the rollout to start")

    desired = deployment.spec.replicas
    updated = status.updated_replicas or 0
    available = status.available_replicas or 0
    if updated >= desired and (status.replicas or 0) <= updated and available >= updated:
        return RolloutStatus(DeployStep.RUNNING, f"{available}/{desired} replicas are available", done=True)

    problem = _find_pod_problem(pods)
    if problem and problem.failed:
        return problem

    for condition in status.conditions or []:
        if condition.type == "Progressing" and condition.reason == "ProgressDeadlineExceeded":
            return RolloutStatus(DeployStep.FAILED, condition.message or condition.reason, failed=True)

    return problem or RolloutStatus(DeployStep.WAITING, f"{available}/{desired} replicas are available")


def _find_pod_problem(pods: list[client.V1Pod]) -> RolloutStatus | None:
    problems = [
        _judge_waiting_container(container)
        for pod in pods
        for container in (pod.status.init_container_statuses or []) + (pod.status.container_statuses or [])
        if container.state and container.state.waiting
    ]
    return next((problem for problem in problems if problem.failed), problems[0] if problems else None)


def _judge_waiting_container(container: client.V1ContainerStatus) -> RolloutStatus:
    reason = container.state.waiting.reason
    message = container.state.waiting.message or reason or "waiting"

    if reason == "ImagePullBackOff":
        return RolloutStatus(DeployStep.IMAGE_PULL_BACK_OFF, message, failed=True)
    if reason == "CrashLoopBackOff":
        failed = container.restart_count >= MAX_RESTARTS
        return RolloutStatus(DeployStep.CRASH_LOOP_BACK_OFF, message, failed=failed)
    if reason == "ContainerCreating":
        return RolloutStatus(DeployStep.CONTAINER_CREATING, message)
    return RolloutStatus(DeployStep.WAITING, message)
