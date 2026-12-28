from main.deployment import build_application_v2


def test_runs_claim_build_and_push_in_order():
    dag = build_application_v2.task_claim.operator.dag

    assert dag.dag_id == "build_application_v2"
    assert set(dag.task_ids) == {"claim", "build", "push"}
    assert dag.get_task("build").upstream_task_ids == {"claim"}
    assert "build" in dag.get_task("push").upstream_task_ids
