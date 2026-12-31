# Solution

## Layout

| Path | Content |
|---|---|
| `devops-task-board/` | App, now backed by PostgreSQL |
| `v1/`, `Dockerfile.v1` | Original in-memory app (image `v1`) |
| `Dockerfile`, `.dockerignore` | Image `v2` |
| `terraform/bootstrap/` | S3 state bucket |
| `terraform/` | VPC, EKS, RDS, ECR |
| `k8s/` | Manifests |
| `scripts/` | Build, deploy, evidence |
| `docs/` | Architecture, answers, evidence |

## Prerequisites

AWS CLI v2, Terraform 1.10+, Docker, kubectl. Set an AWS Budget alert first.
EKS, NAT, EC2 and RDS bill while they exist.

## 1. Local check

```bash
docker build -t devops-task-board:v2 .
docker network create tb
docker run -d --name pg --network tb -e POSTGRES_PASSWORD=localonly -e POSTGRES_DB=taskboard postgres:17
docker run -d --name task-board --network tb -p 8080:8080 \
  -e DB_HOST=pg -e DB_PASSWORD=localonly -e DB_SSLMODE=disable devops-task-board:v2
curl http://localhost:8080/readyz
curl http://localhost:8080/api/tasks
docker rm -f task-board pg && docker network rm tb
```

## 2. Infrastructure

```bash
cd terraform/bootstrap
terraform init
terraform apply -var="state_bucket_name=<unique-name>"

cd ..
cp backend.hcl.example backend.hcl            # set bucket and region
cp terraform.tfvars.example terraform.tfvars  # set your IP
terraform init -backend-config=backend.hcl
terraform fmt -check && terraform validate
terraform apply                               # about 20 minutes
cd ..
```

Commit both `.terraform.lock.hcl` files created by `init`.

## 3. Images and deployment

```bash
./scripts/build-push.sh
./scripts/deploy.sh
kubectl port-forward -n task-board svc/task-board 8080:80
```

## 4. Task 3.1 demonstration (v1)

```bash
REPO=$(terraform -chdir=terraform output -raw ecr_repository_url)
sed "s|REPLACE_IMAGE_V1|$REPO:v1|" k8s/demo-v1/deployment.yaml | kubectl apply -f -
kubectl get pods -l app=task-board-v1
kubectl port-forward pod/<pod-1> 8081:8080   # second terminal: <pod-2> 8082:8080
curl -X POST -d '{"title":"only-on-pod-1"}' http://localhost:8081/api/tasks
curl http://localhost:8081/api/tasks
curl http://localhost:8082/api/tasks
kubectl rollout restart deployment/task-board-v1
kubectl delete deployment task-board-v1
```

## 5. RDS reachability challenge

```bash
HOST=$(terraform -chdir=terraform output -raw rds_endpoint)
kubectl run pgcheck --rm -i --restart=Never --image=postgres:17 -- pg_isready -h $HOST -p 5432 -t 5
nc -vz -w 5 $HOST 5432    # from your laptop: must time out
```

## 6. Verification

```bash
./scripts/collect-evidence.sh
```

## Troubleshooting

| Symptom | Check |
|---|---|
| Nodes not joining | Private route table has `0.0.0.0/0` to NAT |
| `ImagePullBackOff` | Images pushed, tag is `v1`/`v2` |
| Pods not ready | `kubectl logs`, RDS security group, egress CIDRs, ConfigMap |
| HPA shows `<unknown>` | `kubectl top pods`, Metrics Server add-on |
| Policies not enforced | `enableNetworkPolicy` on the VPC CNI add-on |
| `kubectl` times out | Your IP changed: update `api_allowed_cidrs` |

## Teardown

```bash
kubectl delete -f k8s/tools/load-generator.yaml --ignore-not-found
terraform -chdir=terraform destroy
```

Confirm in the console that EKS, EC2, NAT, Elastic IP and RDS are gone. Delete the
state bucket last (empty all object versions first).
