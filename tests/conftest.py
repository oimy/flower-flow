import os
import tempfile

# Airflow는 import할 때 AIRFLOW_HOME에 파일을 만드므로, 개발 환경과 분리합니다.
os.environ["AIRFLOW_HOME"] = tempfile.mkdtemp(prefix="airflow-test-")
