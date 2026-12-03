output "dataset" {
  value = "${var.project_id}.${google_bigquery_dataset.pharma.dataset_id}"
}

output "service_account" {
  value = google_service_account.agent.email
}
