# Always Free cluster foundation

Uses the configured production state and a short-lived target kubeconfig. Creates PostgreSQL 16 with verified TLS, runtime/migration/backup Secrets, PostgreSQL CA ConfigMap, Caddy, one retained 50 GiB `platform-data` claim, one 10/10 Mbps TCP flexible LB and the daily backup CronJob.

Both PostgreSQL and Caddy use the same ReadWriteOnce claim, with separate `postgres` and `caddy` subdirectories. Init containers create/own only their own directory; no shared pod-level fsGroup recursively changes the disk. Never replace the shared PVC to roll out an application.

The official PostgreSQL Bookworm and Caddy image indexes are pinned by digest and include ARM64. The database uses `UTF8` / `C.UTF-8`. A future restore must still verify encoding, locale/collation and extensions before proceeding; reindex restored indexes as required by the restore path. Do not infer compatibility from the major version alone.

The backup image is built by **Application Always Free deployment**, operation `build-backup-only` and pinned by the `backup_image` default in `variables.tf`. Set an external age public recipient with private target configuration (`backup_age_recipient`). Keep its private key outside OCI/GitHub. `backups_enabled=false` is the installation default. After encrypted backup/restore and instance-principal permission checks, set `OCI_BACKUPS_ENABLED=true`. Preserve `backups_enabled=true` for local updates and verify the schedule remains enabled.

Use authenticated `kubectl --kubeconfig "$OPERATOR_KUBECONFIG" --context "$OPERATOR_KUBE_CONTEXT" -n grocery port-forward service/postgres 5433:5432` for administration. The certificate name is `postgres.grocery.svc.cluster.local`; with local libpq set `PGHOST` to that name and `PGHOSTADDR=127.0.0.1`, `PGPORT=5433`,  plus the exported CA and your separately retrieved administrator/owner password. Never expose port 5432 publicly.

See the [operator runbook](../../docs/oci-operations.md) and [setup guide](../../docs/oci-setup.md).
