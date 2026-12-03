terraform {
  required_version = ">= 1.5"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 6.0"
    }
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}

# --- APIs nécessaires -------------------------------------------------------
resource "google_project_service" "apis" {
  for_each = toset([
    "bigquery.googleapis.com",
    "aiplatform.googleapis.com",   # Gemini via Vertex AI
    "iam.googleapis.com",
    "serviceusage.googleapis.com",
  ])
  service            = each.key
  disable_on_destroy = false
}

# --- Dataset BigQuery (même localisation que le dataset public FDA : US) ----
resource "google_bigquery_dataset" "pharma" {
  dataset_id                 = var.dataset_id
  location                   = var.bq_location
  description                = "Pharmacovigilance : table de correspondance + FAERS aplati"
  delete_contents_on_destroy = true
  labels                     = { projet = "alerte-pharmacovigilance" }
  depends_on                 = [google_project_service.apis]
}

# --- Compte de service (utile pour un déploiement ultérieur, pas en local) --
resource "google_service_account" "agent" {
  account_id   = "pharmaco-agent"
  display_name = "Agents pharmacovigilance (ADK + MCP)"
  depends_on   = [google_project_service.apis]
}

resource "google_project_iam_member" "agent_roles" {
  for_each = toset(["roles/bigquery.jobUser", "roles/aiplatform.user"])
  project  = var.project_id
  role     = each.key
  member   = "serviceAccount:${google_service_account.agent.email}"
}

resource "google_bigquery_dataset_iam_member" "agent_read" {
  dataset_id = google_bigquery_dataset.pharma.dataset_id
  role       = "roles/bigquery.dataViewer"
  member     = "serviceAccount:${google_service_account.agent.email}"
}
