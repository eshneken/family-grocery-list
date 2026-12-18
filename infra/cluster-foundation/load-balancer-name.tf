# OKE finds the public load balancer by its Service-derived display name.
# Forget the legacy rename helper without running its LB deletion provisioner.
removed {
  from = terraform_data.caddy_load_balancer_name

  lifecycle {
    destroy = false
  }
}
