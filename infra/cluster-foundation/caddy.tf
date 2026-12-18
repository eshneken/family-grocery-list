resource "kubernetes_config_map_v1" "caddy" {
  metadata {
    name      = "caddy-config"
    namespace = kubernetes_namespace_v1.grocery.metadata[0].name
  }

  data = {
    "Caddyfile" = <<-CADDY
      {
        email ${var.caddy_acme_email}
      }

      ${var.app_hostname} {
        reverse_proxy grocery-app:3000
      }
    CADDY
  }
}

resource "kubernetes_deployment_v1" "caddy" {
  metadata {
    name      = "caddy"
    namespace = kubernetes_namespace_v1.grocery.metadata[0].name
    labels    = { app = "caddy" }
  }

  spec {
    replicas = 1
    strategy {
      type = "Recreate"
    }
    selector {
      match_labels = { app = "caddy" }
    }

    template {
      metadata {
        labels = { app = "caddy" }
      }
      spec {
        automount_service_account_token = false
        # CRI-O does not grant an effective bind capability to this non-root process.
        # Limit the port setting to Caddy's network namespace.
        security_context {
          sysctl {
            name  = "net.ipv4.ip_unprivileged_port_start"
            value = "80"
          }
        }
        init_container {
          name  = "init-caddy-directory"
          image = var.caddy_image
          security_context { run_as_user = 0 }
          command = ["sh", "-ec", "mkdir -p /shared/caddy; chmod 700 /shared/caddy; chown -R 1001:1001 /shared/caddy /config"]
          volume_mount {
            name       = "config-state"
            mount_path = "/config"
          }
          volume_mount {
            name       = "data"
            mount_path = "/shared"
          }
        }
        container {
          name  = "caddy"
          image = var.caddy_image
          security_context {
            run_as_non_root            = true
            run_as_user                = 1001
            run_as_group               = 1001
            allow_privilege_escalation = false
            capabilities {
              drop = ["ALL"]
            }
          }
          port {
            container_port = 80
          }
          port {
            container_port = 443
          }
          readiness_probe {
            tcp_socket { port = 443 }
            period_seconds = 5
          }
          args = ["caddy", "run", "--config", "/etc/caddy/Caddyfile", "--adapter", "caddyfile"]

          volume_mount {
            name       = "config"
            mount_path = "/etc/caddy"
            read_only  = true
          }
          volume_mount {
            name       = "data"
            mount_path = "/data"
            sub_path   = "caddy"
          }
          volume_mount {
            name       = "config-state"
            mount_path = "/config"
          }

          resources {
            requests = { cpu = "100m", memory = "128Mi" }
            limits   = { cpu = "500m", memory = "256Mi" }
          }
        }

        volume {
          name = "config"
          config_map {
            name = kubernetes_config_map_v1.caddy.metadata[0].name
          }
        }
        volume {
          name = "data"
          persistent_volume_claim {
            claim_name = kubernetes_persistent_volume_claim_v1.platform.metadata[0].name
          }
        }
        volume {
          name = "config-state"
          empty_dir {}
        }
      }
    }
  }

  lifecycle {
    # Allows an operator to force an immediate ACME retry without Terraform
    # subsequently rolling the Deployment solely to remove the timestamp.
    ignore_changes = [
      spec[0].template[0].metadata[0].annotations["kubectl.kubernetes.io/restartedAt"],
    ]
  }
}
