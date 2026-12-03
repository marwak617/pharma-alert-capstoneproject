variable "project_id" {
  type        = string
  description = "ID de TON projet Google Cloud (pas le nom)"
}

variable "region" {
  type    = string
  default = "europe-west1"
}

variable "bq_location" {
  type        = string
  default     = "US"
  description = "Doit rester US : le dataset public bigquery-public-data.fda_drug est en US"
}

variable "dataset_id" {
  type    = string
  default = "pharmacovigilance"
}
