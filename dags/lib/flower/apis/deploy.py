from lib.flower.api import FlowerApi
from lib.flower.models.deploy_job import DeployJobModel, DeployStep


class DeployJobApi(FlowerApi):
    def poll_pending(self) -> DeployJobModel | None:
        path = "/deploy/jobs/poll/pending"

        return self._get(path, model=DeployJobModel).validate_or_none()

    def get_pendings(self) -> list[DeployJobModel]:
        path = "/deploy/jobs/pending"

        return self._get(path, model=DeployJobModel).validate_all()

    def get_progress_jobs(self) -> list[DeployJobModel]:
        path = "/deploy/jobs/progress"

        return self._get(path, model=DeployJobModel).validate_all()

    def create(self, build_job_srl: int, application_srl: int):
        path = "/deploy/jobs"
        body = {"applicationSrl": application_srl, "buildJobSrl": build_job_srl}

        self._post(path, body=body).execute().raise_for_status()

    def start(self, job_srl: int):
        path = f"/deploy/jobs/{job_srl}/start"

        self._patch(path).execute().raise_for_status()

    def progress(self, job_srl: int, step: DeployStep, message: str | None):
        path = f"/deploy/jobs/{job_srl}/progress"
        body = {"step": step, "message": message}

        self._patch(path, body=body).execute().raise_for_status()

    def success(self, job_srl: int):
        path = f"/deploy/jobs/{job_srl}/success"

        self._patch(path).execute().raise_for_status()

    def fail(self, job_srl: int, reason: str):
        path = f"/deploy/jobs/{job_srl}/fail"
        body = {"reason": reason}

        self._patch(path, body=body).execute().raise_for_status()
