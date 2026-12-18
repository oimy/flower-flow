from enum import Enum

from lib.flower.models import CamelBaseModel


class BuildStep(str, Enum):
    PENDING = 'PENDING'
    DOWNLOAD = 'DOWNLOAD'
    BUILD = 'BUILD'
    PUSH = 'PUSH'
    DONE = 'DONE'
    ERROR = 'ERROR'


class JobStatus(str, Enum):
    PENDING = 'PENDING'
    PROGRESS = 'PROGRESS'
    SUCCESS = 'SUCCESS'
    FAIL = 'FAIL'


class BuildJobModel(CamelBaseModel):
    srl: int
    application_srl: int
    image_tag: str
    status: JobStatus
    reason: str | None = None
    step: BuildStep
    message: str | None = None
    started_at: str | None = None
    ended_at: str | None = None
    created_at: str
    modified_at: str
