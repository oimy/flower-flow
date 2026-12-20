DIND_EXECUTOR_CONFIG = {
    "pod_override": {
        "spec": {
            "containers": [
                {
                    "name": "base",
                    "env": [
                        {"name": "DOCKER_HOST", "value": "tcp://localhost:2375"},
                    ],
                },
                {
                    "name": "dind",
                    "image": "docker:27-dind",
                    "env": [
                        {"name": "DOCKER_TLS_CERTDIR", "value": ""},
                    ],
                    "securityContext": {
                        "privileged": True,
                    },
                    "resources": {
                        "requests": {"cpu": "250m", "memory": "512Mi"},
                        "limits": {"cpu": "1500m", "memory": "2Gi"},
                    },
                },
            ]
        }
    }
}
