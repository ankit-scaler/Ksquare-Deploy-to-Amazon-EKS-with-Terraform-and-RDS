#!/usr/bin/env bash
# Run the Task 5 checks against a live cluster and save real output to docs/evidence/.
set -uo pipefail
cd "$(dirname "$0")/.."
OUT=docs/evidence
NS=task-board
URL=http://task-board.task-board.svc.cluster.local

run() { echo; echo "\$ $*"; "$@" 2>&1; echo "[exit $?]"; }
rollout() { run kubectl rollout status deployment/task-board -n $NS --timeout=3m; }
client() { kubectl exec -n tools client -- curl -s --max-time 10 "$@"; }
pods() { kubectl get pods -n $NS -l app=task-board -o jsonpath='{.items[*].metadata.name}'; }

{
  run kubectl get nodes
  run kubectl top nodes
  run kubectl get pods,svc,hpa,networkpolicy -n $NS
  run terraform -chdir=terraform state list
} | tee $OUT/00-environment.txt

{
  run client -X POST -d '{"title":"persist-me"}' $URL/api/tasks
  run kubectl rollout restart deployment/task-board -n $NS
  rollout
  run client $URL/api/tasks
} | tee $OUT/01-persistence.txt

{
  for p in $(pods); do
    run kubectl exec -n $NS "$p" -- python -c "import urllib.request as u; print(u.urlopen('http://127.0.0.1:8080/api/tasks').read().decode())"
  done
} | tee $OUT/02-consistency.txt

{
  GOOD=$(kubectl get cm task-board-config -n $NS -o jsonpath='{.data.DB_HOST}')
  run kubectl patch cm task-board-config -n $NS --type merge -p '{"data":{"DB_HOST":"wrong-host.invalid"}}'
  run kubectl rollout restart deployment/task-board -n $NS
  sleep 60
  run kubectl get pods -n $NS
  run client $URL/api/tasks
  run kubectl patch cm task-board-config -n $NS --type merge -p "{\"data\":{\"DB_HOST\":\"$GOOD\"}}"
  run kubectl rollout restart deployment/task-board -n $NS
  rollout
} | tee $OUT/03-failed-rollout.txt

{
  run client -i $URL/api/tasks
} | tee $OUT/04-netpol-allowed.txt

{
  run kubectl run blocked -n default --rm -i --restart=Never --image=curlimages/curl:8.11.1 -- curl -sS --max-time 10 $URL/api/tasks
} | tee $OUT/05-netpol-blocked.txt

{
  P=$(pods | awk '{print $1}')
  run kubectl exec -n $NS "$P" -- python -c "import urllib.request as u; u.urlopen('https://example.com', timeout=10)"
} | tee $OUT/06-egress-blocked.txt

{
  run kubectl delete networkpolicy allow-database -n $NS
  sleep 60
  run kubectl get pods -n $NS
  run kubectl apply -f k8s/networkpolicy.yaml
  sleep 45
  run kubectl get pods -n $NS
} | tee $OUT/07-readiness.txt

{
  run kubectl apply -f k8s/tools/load-generator.yaml
  for i in $(seq 1 8); do sleep 30; run kubectl get hpa,pods -n $NS; done
  run kubectl delete -f k8s/tools/load-generator.yaml
  for i in $(seq 1 16); do sleep 30; run kubectl get hpa -n $NS; done
} | tee $OUT/08-autoscaling.txt
