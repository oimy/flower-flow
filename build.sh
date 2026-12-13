#!/bin/bash
set -eo pipefail

IMAGE_NAME="oimd/flower-flow"

TIMESTAMP=$(date +%Y%m%d%H%M%S)
RANDOM_NUM=$(printf "%08d" $(( (RANDOM * 32768 + RANDOM) % 100000000 )))
IMAGE_TAG="${TIMESTAMP}${RANDOM_NUM}"

echo "==> Building Docker image: ${IMAGE_NAME}:${IMAGE_TAG}"
docker build -t "${IMAGE_NAME}:${IMAGE_TAG}" .

echo "==> Pushing Docker image: ${IMAGE_NAME}:${IMAGE_TAG}"
docker push "${IMAGE_NAME}:${IMAGE_TAG}"

echo "==> Successfully built and pushed"