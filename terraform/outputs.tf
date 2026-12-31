output "region" {
  value = var.region
}

output "cluster_name" {
  value = module.eks.cluster_name
}

output "ecr_repository_url" {
  value = aws_ecr_repository.app.repository_url
}

output "rds_endpoint" {
  description = "Hostname without the port"
  value       = aws_db_instance.this.address
}

output "db_name" {
  value = aws_db_instance.this.db_name
}

output "db_username" {
  value     = aws_db_instance.this.username
  sensitive = true
}

output "db_password" {
  value     = random_password.db.result
  sensitive = true
}
