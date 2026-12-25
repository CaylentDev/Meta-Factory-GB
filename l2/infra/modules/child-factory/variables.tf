variable "factory_name" {
  type        = string
  description = "Child factory identifier (e.g., claims-analytics)"
}

variable "domain_profile" {
  type        = string
  description = "Blueprint profile: batch-elt | rag-agent"
}

variable "data_classification" {
  type        = string
  description = "public | internal | confidential | regulated"
}

variable "staging_data_mode" {
  type        = string
  default     = "synthetic"
}

variable "staging_namespace" {
  type        = string
  default     = "staging-factories"
}

variable "production_namespaces" {
  type        = list(string)
  default     = ["prod", "production", "prod-data"]
}

variable "production_cidrs" {
  type        = list(string)
  default     = ["10.200.0.0/16", "10.201.0.0/16"]
}
