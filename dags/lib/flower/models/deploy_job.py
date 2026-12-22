from enum import Enum

from lib.flower.models import CamelBaseModel


class DeployStep(str, Enum):
    WAITING = 'WAITING'
    RUNNING = 'RUNNING'
    FAILED = 'FAILED'
    UNKNOWN = 'UNKNOWN'
    CONTAINER_CREATING = 'CONTAINER_CREATING'
    CRASH_LOOP_BACK_OFF = 'CRASH_LOOP_BACK_OFF'
    IMAGE_PULL_BACK_OFF = 'IMAGE_PULL_BACK_OFF'


class JobStatus(str, Enum):
    PENDING = 'PENDING'
    PROGRESS = 'PROGRESS'
    SUCCESS = 'SUCCESS'
    FAIL = 'FAIL'


class DeployJobModel(CamelBaseModel):
    srl: int
    build_job_srl: int
    application_srl: int
    status: JobStatus
    reason: str | None = None
    step: DeployStep
    message: str | None = None
    role_id: str
    secret_id: str
    modified_at: str | None = None # temporary
