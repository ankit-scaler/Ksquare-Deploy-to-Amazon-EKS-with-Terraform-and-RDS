#!/usr/bin/env bash
# Deploy v2 to EKS using values from Terraform outputs.
set -euo pipefail
cd "$(dirname "$0")/.."

tf() { terraform -chdir=terraform output -raw "$1"; }

aws eks update-kubeconfig --region "$(tf region)" --name "$(tf cluster_name)"

kubectl apply -f k8s/namespaces.yaml

kubectl create secret generic task-board-db -n task-board \
  --from-literal=DB_USER="$(tf db_username)" \
  --from-literal=DB_PASSWORD="$(tf db_password)" \
  --dry-run=client -o yaml | kubectl apply -f -

sed "s|REPLACE_DB_HOST|$(tf rds_endpoint)|" k8s/configmap.yaml | kubectl apply -f -
kubectl apply -f k8s/networkpolicy.yaml -f k8s/service.yaml
sed "s|REPLACE_IMAGE|$(tf ecr_repository_url):v2|" k8s/deployment.yaml | kubectl apply -f -
kubectl apply -f k8s/hpa.yaml -f k8s/tools/client.yaml

kubectl rollout status deployment/task-board -n task-board --timeout=5m
