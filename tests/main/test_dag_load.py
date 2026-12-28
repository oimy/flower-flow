import importlib
from pathlib import Path

import pytest

DAGS_DIR = Path(__file__).parents[2] / "dags"
DAG_MODULES = sorted(
    ".".join(path.relative_to(DAGS_DIR).with_suffix("").parts)
    for path in (DAGS_DIR / "main").rglob("*.py")
    if path.name != "__init__.py"
)


@pytest.mark.parametrize("module", DAG_MODULES)
def test_dag_file_loads(module):
    importlib.import_module(module)
