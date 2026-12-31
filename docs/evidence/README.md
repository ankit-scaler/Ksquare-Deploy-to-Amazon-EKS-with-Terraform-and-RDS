# Evidence

Empty until the checks are run on a live cluster:

    ./scripts/collect-evidence.sh

It writes `00-environment.txt` to `08-autoscaling.txt` here. Also add, by hand:

- Task 1: `docker build` / `curl` output and a dashboard screenshot.
- Task 3.1: task lists from each v1 Pod, before and after a restart.
- Task 2 challenge: port 5432 reachable from a Pod, not from your laptop.
