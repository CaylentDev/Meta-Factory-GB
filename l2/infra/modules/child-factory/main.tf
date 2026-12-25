# Cloud-agnostic OpenTofu module for provisioning an L1 Child Factory (Section 4.3, 5.2)
# Local Phase 1 note: rendered statically to JSON by l2/infra/render.py for OPA validation (no tofu CLI installed).

terraform {
  required_version = ">= 1.8.0"
}

locals {
  repo_name = "factory-${var.factory_name}"
  oidc_roles = [
    "factory-test-author[bot]",
    "factory-builder[bot]",
    "factory-deployer[bot]",
    "factory-reviewer[bot]",
  ]
}

resource "meta_factory_repository" "child" {
  name                 = local.repo_name
  default_branch       = "main"
  ruleset_ref          = "meta-factory-policy/child-factory-protected-paths"
  enforce_codeowners   = true
  allow_auto_merge     = false
}

resource "meta_factory_environment" "staging" {
  repository         = local.repo_name
  name               = "staging"
  human_gate         = false
  staging_data_mode  = var.staging_data_mode
  network_isolation  = "default-deny-egress-no-prod"
}

resource "meta_factory_environment" "production" {
  repository         = local.repo_name
  name               = "production"
  human_gate         = true
  required_reviewers = ["release_manager"]
}
