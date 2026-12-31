# Answers

## Task 2: What can go wrong without state locking?

Two `apply` runs read the same state and both write it back. The last write wins, so
resources created by the other run drop out of state (orphaned but still billed), the
same resource may be created twice or fail with name conflicts, and the state file can
be left inconsistent. Locking makes the second run wait or fail.

## Task 4: Is base64 encryption? Who can read a Secret?

No. Base64 is encoding and anyone can decode it. A Secret can be read by any identity
whose RBAC allows get/list on Secrets in that namespace (including cluster admins),
anyone allowed to create Pods in that namespace (they can mount it), and anyone with
root on a node running a Pod that uses it. EKS encrypts etcd data at rest, which does
not restrict API reads. The same password is also in Terraform state, so the state
bucket needs restricted access.

## Task 4: What does the egress NetworkPolicy add if RDS has a security group?

The security group controls who may reach the database, at node level: every Pod on a
worker node passes it. The egress policy controls what the app Pods may reach. It
limits them to DNS and the database subnets, so a compromised Pod cannot call external
hosts or other services. It is a second, Pod-level layer. Other Pods on the nodes can
still reach RDS unless they have their own egress policies.

## Task 3.1: Why do tasks differ and disappear with v1?

Each Pod keeps tasks in its own process memory. A write reaches only the Pod that
served it, so replicas diverge, and a restart starts a new process with only the
three built-in tasks.
