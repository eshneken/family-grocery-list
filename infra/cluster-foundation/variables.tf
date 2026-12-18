variable "approved_target" {
  description = "Reviewed target identity from private operator/environment configuration."
  type        = object({ tenancy_ocid = string, compartment_ocid = string, region = string })
  sensitive   = true
}

variable "tenancy_ocid" {
  validation {
    condition     = var.tenancy_ocid == var.approved_target.tenancy_ocid
    error_message = "Inputs must match the approved private target; do not reuse state from another target."
  }
  type      = string
  sensitive = true
}

variable "region" {
  validation {
    condition     = var.region == "us-ashburn-1"
    error_message = "Inputs must match the approved private target; do not reuse state from another target."
  }
  type = string
}

variable "oci_auth" {
  description = "OCI provider and remote-state authentication mode. GitHub Actions uses SecurityToken; local runs default to ApiKey."
  type        = string
  default     = "ApiKey"
}

variable "compartment_ocid" {
  validation {
    condition     = var.compartment_ocid == var.approved_target.compartment_ocid
    error_message = "Inputs must match the approved private target; do not reuse state from another target."
  }
  description = "Compartment containing the CCM-created public load balancer."
  type        = string
  sensitive   = true
}

variable "state_bucket_name" {
  description = "Object Storage bucket created by infra/bootstrap."
  type        = string
}

variable "state_namespace" {
  description = "Object Storage namespace created by infra/bootstrap."
  type        = string
}

variable "production_state_key" {
  description = "OCI backend key for the production root state."
  type        = string
  default     = "production/terraform.tfstate"
}

variable "kubeconfig_path" {
  description = "Path to a short-lived OKE kubeconfig generated locally or by CI."
  type        = string
  default     = null
  nullable    = true
}

variable "namespace" {
  type    = string
  default = "grocery"
}

variable "app_hostname" {
  type = string
}

variable "caddy_image" {
  description = "Pinned ARM64 Caddy image with updated Go dependencies."
  type        = string
  default     = "ghcr.io/eshneken/family-grocery-list@sha256:f0e037e81e323f0849dd35cb5ce4b4972b2adbc85256c71d19e091e5f8ad91d9"
}

variable "caddy_acme_email" {
  description = "Email address registered with Let's Encrypt."
  type        = string
}

variable "load_balancer_display_name" {
  description = "Friendly OCI display name assigned to the CCM-created public load balancer."
  type        = string
  default     = "lb-grocery"
}

variable "oci_config_profile" {
  description = "Explicit operator or short-lived federation profile; supplied privately."
  type        = string
}

variable "load_balancer_min_mbps" {
  type    = number
  default = 10
  validation {
    condition     = var.load_balancer_min_mbps == 10
    error_message = "Always Free load balancer bandwidth must be fixed at 10 Mbps."
  }
}

variable "load_balancer_max_mbps" {
  type    = number
  default = 10
  validation {
    condition     = var.load_balancer_max_mbps == 10
    error_message = "Always Free load balancer bandwidth must be fixed at 10 Mbps."
  }
}

variable "postgres_image" {
  type    = string
  default = "ghcr.io/eshneken/family-grocery-list@sha256:950a5772e6d6055cad67ba05ceb029b2620a9f45e9cab9cf0cee73c8ae3be934"
}
variable "backup_image" {
  default     = "ghcr.io/eshneken/family-grocery-list@sha256:a236298e505c2f0704b55174a77b6a0efa18fc723f2f9320219cf8110c231e88"
  description = "Immutable ARM-capable GHCR backup image; build before foundation apply."
  type        = string
  validation {
    condition     = can(regex("^ghcr.io/.+@sha256:[a-f0-9]{64}$", var.backup_image))
    error_message = "Supply a verified immutable backup image digest."
  }
}
variable "backup_age_recipient" {
  description = "Public age recipient only; private recovery key stays outside OCI."
  type        = string
  validation {
    condition     = can(regex("^age1[a-z0-9]+$", var.backup_age_recipient))
    error_message = "An age public recipient is required."
  }
}
variable "backups_enabled" {
  type    = bool
  default = false
}

variable "backup_bucket_name" {
  description = "Private encrypted-backup bucket name."
  type        = string
}
