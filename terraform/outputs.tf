output "service_url" {
  description = "Deployed Cloud Run HTTPS endpoint for Voyager Concierge."
  value       = google_cloud_run_v2_service.voyager_concierge.uri
}

output "service_account_email" {
  description = "Least-privilege runtime Service Account email."
  value       = google_service_account.agent_runtime.email
}

output "artifact_registry_repository" {
  description = "Artifact Registry Docker repository ID."
  value       = google_artifact_registry_repository.agent_repo.id
}
