import json
from typing import Any, NamedTuple

import yaml

from lib.flower.models.secret_storage import SecretFormType


class SecretFile(NamedTuple):
    secret_name: str
    file_name: str
    content: str


def format_secret(form_type: SecretFormType, values: dict[str, Any]) -> str:
    if form_type == SecretFormType.JSON:
        return json.dumps(values)
    if form_type == SecretFormType.YAML:
        return yaml.dump(values, default_flow_style=False)
    if form_type == SecretFormType.KEY_VALUE:
        return "\n".join(f"{key}={value}" for key, value in values.items())
    raise ValueError(f"invalid secret form type: {form_type}")
