import json
from unittest.mock import Mock, patch

import pytest
from requests import Response

from lib.flower.apis.build import BuildJobApi

JOB = {
    "srl": 7, "applicationSrl": 10, "imageTag": "t1", "status": "PROGRESS", "step": "DOWNLOAD",
    "createdAt": "2026-01-01T00:00:00+09:00", "modifiedAt": "2026-01-01T00:00:00+09:00",
}


def poll_pending(body: bytes):
    response = Response()
    response.status_code = 200
    response._content = body
    api = BuildJobApi(Mock(base_url="http://flower"))
    with patch("lib.flower.request.requests.get", return_value=response) as get:
        job = api.poll_pending()
    assert get.call_args.kwargs["url"] == "http://flower/build/jobs/poll/pending"
    return job


def test_poll_pending_returns_the_claimed_job():
    job = poll_pending(json.dumps(JOB).encode())
    assert (job.srl, job.application_srl, job.image_tag) == (7, 10, "t1")


@pytest.mark.parametrize("body", [b"", b"null"])
def test_poll_pending_returns_none_without_a_job(body):
    assert poll_pending(body) is None


def test_get_rejects_an_empty_response():
    response = Response()
    response.status_code = 200
    response._content = b""
    api = BuildJobApi(Mock(base_url="http://flower"))
    with patch("lib.flower.request.requests.get", return_value=response):
        with pytest.raises(ValueError, match="response is empty"):
            api.get(7)
