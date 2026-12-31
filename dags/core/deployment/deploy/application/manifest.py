from kubernetes import client

from core.deployment.deploy.application.secret import SecretFile
from lib.docker.auth import DockerAuth
from lib.docker.image import DOCKER_HUB_REGISTRY
from lib.flower.models.application import ApplicationModel
from lib.flower.models.deployment import ContainerModel
from lib.flower.models.label import LabelLocationType
from lib.kubernetes import KubernetesMaker
from lib.kubernetes.container import ImagePullPolicy, KubernetesContainerPort, KubernetesEnvironment, KubernetesProbe, \
    KubernetesResourceRequirements, KubernetesVolumeMount
from lib.kubernetes.spec import RollingUpdateStrategy
from lib.kubernetes.volume import KubernetesVolumeType

DEPLOY_JOB_LABEL = "flower-flow/deploy-job-srl"

IMAGE_PULL_SECRET = "docker-hub"


def pod_labels(application_name: str, job_srl: int) -> dict[str, str]:
    """이 배포 작업이 만든 파드만 가리키는 라벨입니다."""
    return {"app": application_name, DEPLOY_JOB_LABEL: str(job_srl)}


def make_services(maker: KubernetesMaker, application: ApplicationModel) -> list[client.V1Service]:
    services = []
    for model in application.services:
        service = maker.services.make(
            name=model.name,
            namespace=application.namespace,
            service_type=model.service_type,
            protocol=model.protocol_type,
            port=model.port,
            target_port=model.target_port,
            node_port=model.node_port,
        )
        # 파드의 app 라벨은 애플리케이션 이름이므로, 서비스 이름이 달라도 연결되게 합니다.
        service.spec.selector = {"app": application.name}
        services.append(service)
    return services


def make_secrets(
    maker: KubernetesMaker, application: ApplicationModel, secret_files: list[SecretFile]
) -> list[client.V1Secret]:
    secrets: dict[str, client.V1Secret] = {}
    for file in secret_files:
        if file.secret_name in secrets:
            secrets[file.secret_name].string_data[file.file_name] = file.content
            continue
        secrets[file.secret_name] = maker.secrets.make(
            application_name=application.name,
            name=file.secret_name,
            namespace=application.namespace,
            field=file.file_name,
            value=file.content,
        )
    return list(secrets.values())


def make_image_pull_secret(
    maker: KubernetesMaker, application: ApplicationModel, docker_auth: DockerAuth
) -> client.V1Secret:
    return maker.secrets.make_docker_registry(
        name=IMAGE_PULL_SECRET,
        namespace=application.namespace,
        registry=DOCKER_HUB_REGISTRY,
        username=docker_auth.username,
        password=docker_auth.access_token,
    )


def make_deployment(
    maker: KubernetesMaker, application: ApplicationModel, image_tag: str, job_srl: int
) -> client.V1Deployment:
    model = application.deployment
    images = _resolve_images(application, image_tag)

    init_containers = []
    containers = []
    for container_model, image in zip(model.containers, images):
        container = _make_container(maker, application, container_model, image)
        (init_containers if container_model.initialized else containers).append(container)

    spec = maker.specs.make(
        name=application.name,
        replicas=model.replicas,
        node_selector=model.etc_map.get("nodeSelector", {}),
        selector_labels=maker.labels.make_all(application.labels, LabelLocationType.SELECTOR),
        template_labels={
            **maker.labels.make_all(application.labels, LabelLocationType.TEMPLATE),
            **pod_labels(application.name, job_srl),
        },
        strategy=RollingUpdateStrategy.from_dict(model.etc_map.get("strategy")),
        init_containers=init_containers,
        containers=containers,
        volumes=[
            maker.volumes.make(
                name=volume.name,
                volume_type=KubernetesVolumeType.from_name(volume.source_type),
                secret_name=volume.source_name,
                secret_item_key=volume.source_key,
                secret_item_path=volume.source_key,
            )
            for volume in application.volumes
        ],
        image_pull_secrets=[IMAGE_PULL_SECRET],
    )
    spec.template.spec.termination_grace_period_seconds = model.termination_grace_period_seconds

    return maker.deployments.make(
        name=application.name,
        namespace=application.namespace,
        metadata_labels=maker.labels.make_all(application.labels, LabelLocationType.DEPLOYMENT),
        spec=spec,
    )


def _make_container(
    maker: KubernetesMaker, application: ApplicationModel, container: ContainerModel, image: str
) -> client.V1Container:
    settings = dict(
        name=container.name,
        image=image,
        image_pull_policy=ImagePullPolicy.from_name(container.image_pull_policy),
        command=container.entrypoints,
        args=container.args,
        ports=KubernetesContainerPort.from_ports(container.etc_map.get("ports", [])),
        env=KubernetesEnvironment.from_models(application.environments),
        volume_mounts=KubernetesVolumeMount.from_models(application.volumes, container_srl=container.srl),
        resources=KubernetesResourceRequirements.from_dict(container.resource_map),
    )
    if container.initialized:
        # Kubernetes는 초기화 컨테이너에 프로브가 있으면 배포를 거부합니다.
        return maker.containers.make_init(**settings)

    return maker.containers.make(
        **settings,
        startup_probe=KubernetesProbe.from_dict(container.probe_map.get("startupProbe")),
        liveness_probe=KubernetesProbe.from_dict(container.probe_map.get("livenessProbe")),
        readiness_probe=KubernetesProbe.from_dict(container.probe_map.get("readinessProbe")),
    )


def _resolve_images(application: ApplicationModel, image_tag: str) -> list[str]:
    """빌드한 이미지를 쓰는 컨테이너에만 이번 빌드의 태그를 붙입니다."""
    # build_application_v2가 푸시하는 이미지 이름과 같아야 합니다.
    built_repository = f"oimd/{application.project.name}"

    images = [
        f"{built_repository}:{image_tag}"
        if _repository_of(container.image) in (built_repository, application.project.name)
        else container.image
        for container in application.deployment.containers
    ]
    if f"{built_repository}:{image_tag}" not in images:
        raise ValueError(f"no container uses the built image: {built_repository}")
    return images


def _repository_of(image: str) -> str:
    repository = image.removeprefix("docker.io/").split("@")[0]
    directory, separator, name = repository.rpartition("/")
    return f"{directory}{separator}{name.split(':')[0]}"
