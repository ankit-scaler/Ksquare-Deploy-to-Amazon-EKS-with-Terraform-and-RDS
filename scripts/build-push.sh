#!/usr/bin/env bash
# Build v1 (in-memory) and v2 (PostgreSQL) and push both to ECR.
set -euo pipefail
cd "$(dirname "$0")/.."

REGION=$(terraform -chdir=terraform output -raw region)
REPO=$(terraform -chdir=terraform output -raw ecr_repository_url)

aws ecr get-login-password --region "$REGION" |
  docker login --username AWS --password-stdin "${REPO%/*}"

docker build --platform linux/amd64 -f Dockerfile.v1 -t "$REPO:v1" .
docker build --platform linux/amd64 -t "$REPO:v2" .
docker push "$REPO:v1"
docker push "$REPO:v2"
