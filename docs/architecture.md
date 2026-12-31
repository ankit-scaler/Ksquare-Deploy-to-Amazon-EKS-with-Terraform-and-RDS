# Architecture

```mermaid
flowchart TB
  internet((Internet))
  subgraph VPC["VPC 10.0.0.0/16 (2 AZs)"]
    subgraph public["Public subnet"]
      nat[NAT gateway]
    end
    subgraph nodes["Private node subnets x2: EKS task-board-eks"]
      subgraph tools["ns: tools"]
        client[Client / load generator]
      end
      subgraph app["ns: task-board"]
        svc[Service ClusterIP :80]
        pods[Pods :8080]
        hpa[HPA 2 to 5]
        cfg[ConfigMap + Secret]
      end
    end
    subgraph db["Private DB subnets x2, no internet route"]
      rds[(RDS PostgreSQL)]
    end
  end
  ecr[(ECR)]
  s3[(S3 Terraform state)]

  client --> svc --> pods
  hpa -.-> pods
  cfg -.-> pods
  pods -->|5432, TLS| rds
  nodes --> nat --> internet
  nat -->|image pull| ecr
```
