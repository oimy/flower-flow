from lib.flower.api import FlowerApi
from lib.flower.models.build_job import BuildJobModel, BuildStep


class BuildJobApi(FlowerApi):
    def poll_pending(self) -> BuildJobModel | None:
        path = "/build/jobs/poll/pending"

        return self._get(path, model=BuildJobModel).validate_or_none()

    def get_pendings(self) -> list[BuildJobModel]:
        path = "/build/jobs/pending"

        return self._get(path, model=BuildJobModel).validate_all()

    def get(self, srl: int) -> BuildJobModel:
        path = f"/build/jobs/{srl}"

        return self._get(path, model=BuildJobModel).validate()

    def create(self, application_srl: int, image_tag: str):
        path = "/build/jobs"
        body = {"applicationSrl": application_srl, "imageTag": image_tag}

        self._post(path, body=body).execute().raise_for_status()

    def start(self, job_srl: int):
        path = f"/build/jobs/{job_srl}/start"

        self._patch(path).execute().raise_for_status()

    def progress(self, job_srl: int, step: BuildStep, message: str | None):
        path = f"/build/jobs/{job_srl}/progress"
        body = {"step": step, "message": message}

        self._patch(path, body=body).execute().raise_for_status()

    def success(self, job_srl: int):
        path = f"/build/jobs/{job_srl}/success"

        self._patch(path).execute().raise_for_status()

    def fail(self, job_srl: int, reason: str):
        path = f"/build/jobs/{job_srl}/fail"
        body = {"reason": reason}

        self._patch(path, body=body).execute().raise_for_status()
