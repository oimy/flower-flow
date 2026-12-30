import json
from unittest.mock import Mock, patch

import pytest
from requests import Response

from lib.flower.apis.deploy import DeployJobApi

JOB = {
    "srl": 7, "buildJobSrl": 3, "applicationSrl": 10, "status": "PROGRESS", "step": "WAITING",
    "roleId": "role", "secretId": "wrapped", "modifiedAt": "2026-01-01T00:00:00+09:00",
}


def poll_pending(body: bytes):
    response = Response()
    response.status_code = 200
    response._content = body
    api = DeployJobApi(Mock(base_url="http://flower"))
    with patch("lib.flower.request.requests.get", return_value=response) as get:
        job = api.poll_pending()
    assert get.call_args.kwargs["url"] == "http://flower/deploy/jobs/poll/pending"
    return job


def test_poll_pending_returns_the_claimed_job():
    job = poll_pending(json.dumps(JOB).encode())
    assert (job.srl, job.build_job_srl, job.application_srl) == (7, 3, 10)


@pytest.mark.parametrize("body", [b"", b"null"])
def test_poll_pending_returns_none_without_a_job(body):
    assert poll_pending(body) is None
