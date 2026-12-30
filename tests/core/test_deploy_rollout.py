import pytest
from kubernetes import client

from core.deployment.deploy.application.rollout import judge_rollout
from lib.flower.models.deploy_job import DeployStep


def make_deployment(replicas=2, updated=2, available=2, total=2, observed=5, conditions=None):
    return client.V1Deployment(
        metadata=client.V1ObjectMeta(generation=5),
        spec=client.V1DeploymentSpec(
            replicas=replicas,
            selector=client.V1LabelSelector(match_labels={"app": "a"}),
            template=client.V1PodTemplateSpec(),
        ),
        status=client.V1DeploymentStatus(
            observed_generation=observed, updated_replicas=updated, available_replicas=available,
            replicas=total, conditions=conditions,
        ),
    )


def make_pod(reason: str, restarts: int = 0, phase: str = "Pending"):
    return client.V1Pod(status=client.V1PodStatus(phase=phase, container_statuses=[
        client.V1ContainerStatus(
            name="a", image="a", image_id="", ready=False, restart_count=restarts,
            state=client.V1ContainerState(waiting=client.V1ContainerStateWaiting(reason=reason)),
        ),
    ]))


def test_is_done_when_every_replica_is_updated_and_available():
    status = judge_rollout(make_deployment(), [])
    assert (status.step, status.done, status.failed) == (DeployStep.RUNNING, True, False)


@pytest.mark.parametrize("deployment", [
    make_deployment(observed=4),
    make_deployment(updated=1),
    make_deployment(available=1),
    make_deployment(total=3),
    make_deployment(updated=None, available=None, total=None),
], ids=["not-observed", "not-updated", "not-available", "old-pod-remains", "empty-status"])
def test_waits_until_the_rollout_completes(deployment):
    status = judge_rollout(deployment, [])
    assert (status.step, status.done, status.failed) == (DeployStep.WAITING, False, False)


@pytest.mark.parametrize(("pod", "step", "failed"), [
    (make_pod("ContainerCreating"), DeployStep.CONTAINER_CREATING, False),
    (make_pod("ErrImagePull"), DeployStep.WAITING, False),
    (make_pod("ImagePullBackOff"), DeployStep.IMAGE_PULL_BACK_OFF, True),
    (make_pod("CrashLoopBackOff", restarts=1, phase="Running"), DeployStep.CRASH_LOOP_BACK_OFF, False),
    (make_pod("CrashLoopBackOff", restarts=3, phase="Running"), DeployStep.CRASH_LOOP_BACK_OFF, True),
], ids=["creating", "first-pull-error", "pull-back-off", "first-crash", "repeated-crash"])
def test_reports_the_pod_problem(pod, step, failed):
    status = judge_rollout(make_deployment(available=0), [pod])
    assert (status.step, status.done, status.failed) == (step, False, failed)


def test_fails_when_an_init_container_keeps_crashing():
    pod = make_pod("CrashLoopBackOff", restarts=3)
    pod.status.init_container_statuses = pod.status.container_statuses
    pod.status.container_statuses = make_pod("PodInitializing").status.container_statuses

    status = judge_rollout(make_deployment(available=0), [pod])
    assert (status.step, status.failed) == (DeployStep.CRASH_LOOP_BACK_OFF, True)


def test_a_failed_pod_wins_over_a_waiting_pod():
    pods = [make_pod("ContainerCreating"), make_pod("ImagePullBackOff")]
    assert judge_rollout(make_deployment(available=0), pods).failed


def test_keeps_waiting_on_other_conditions():
    condition = client.V1DeploymentCondition(type="Available", status="False", reason="MinimumReplicasUnavailable")
    status = judge_rollout(make_deployment(available=0, conditions=[condition]), [])
    assert (status.step, status.message, status.failed) == (
        DeployStep.WAITING, "0/2 replicas are available", False
    )


def test_fails_when_the_progress_deadline_is_exceeded():
    condition = client.V1DeploymentCondition(
        type="Progressing", status="False", reason="ProgressDeadlineExceeded", message="timed out progressing"
    )
    status = judge_rollout(make_deployment(available=0, conditions=[condition]), [make_pod("ContainerCreating")])
    assert (status.step, status.failed, status.message) == (DeployStep.FAILED, True, "timed out progressing")
