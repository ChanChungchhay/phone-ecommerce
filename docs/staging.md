# SMCS staging and recovery

The staging stack is separate from the local demo. It uses isolated database storage, HTTPS, immutable release image references, and production Django settings. The backend and database stay on internal networks. The host exposes Nginx on ports 80 and 443. Demo KHQR and outbound notifications are disabled in this configuration.

## Prepare the staging host

Use a Linux host with Docker Engine, Compose v2 with `up --wait`, Bash, Python 3, and curl. Configure an isolated DNS hostname and a TLS certificate trusted by the staff devices. Copy `.env.staging.example` to `.env.staging` and set the hostname, database name and three image references by digest. Use the same verified image digests for the rehearsal and rollback.

Build the backend and web images from the verified source with `deploy/backend.Dockerfile` and `deploy/frontend.Dockerfile`. Resolve and record the selected base image digests for `PYTHON_IMAGE`, `NODE_IMAGE`, and `NGINX_IMAGE` at build time. Record the resulting backend and web image digests and the selected MySQL 8.4 digest in the environment file.

Keep the Django key, two database passwords, and TLS chain and private key in a restricted host directory outside the source archive. Assign file access so the backend UID `10001`, the database entrypoint, and the Nginx entrypoint can read only the files they need. The environment file contains paths to the files. The production Django configuration requires a generated secret and an HTTPS storefront origin.

## Install or update staging

On an existing staging release, pause its job schedule and stop `web` and `backend` before creating a backup or running migrations. Retain the previous image references with the backup. `bash deploy/staging.sh backup NEW_DIRECTORY` captures a consistent MySQL and media bundle while the application is idle. Start the staging database first on a new host.

```bash
bash deploy/staging.sh preflight
bash deploy/staging.sh migrate
bash deploy/staging.sh up
bash deploy/staging.sh smoke
bash deploy/staging.sh status
```

The smoke script checks HTTPS, the readiness response, the catalog and static files, anonymous inventory access, mock payment configuration and aggregate integrity. Bootstrap the first administrator with Django `createsuperuser` and set the Commerce user role to Owner through `/django-admin/` so the account can open the SPA administration console. Staging starts with an empty catalog and no demo users.

## Run jobs and monitor queues

Use the host scheduler to invoke `bash deploy/staging.sh expire` at the approved reservation interval. `bash deploy/staging.sh notifications` consumes the outbox when an environment has approved destinations and outbound delivery enabled. Configure the scheduler to log exit status and avoid overlapping runs. During a release or recovery, pause both schedules.

`bash deploy/staging.sh status` shows aggregate serialized balance and allocation checks, verified receipt integrity, expired holds, payment and notification exceptions, and unreviewed cash discrepancies. Review queue counts against the shift and job schedule. Investigate receipt or stock integrity failures before resuming sales. For uncertain payment or delivery outcomes use the relevant review queue and retain the original event reference.

## Rehearse restoration and rollback

Run backup restoration on a disposable staging project and fresh volumes. Keep the original bundle and the failed release available for investigation. Verify all entries with `sha256sum -c SHA256SUMS`. Start the fresh MySQL service and import `database.sql.gz` with the application database account. Extract `media.tar.gz` into the fresh backend media volume. Reuse the image versions recorded with the backup. Run the migration, integrity and smoke checks before resuming jobs.

A code-only rollback is appropriate when the previous application image is compatible with the current schema and persisted data. For an incompatible schema, restore the last verified database and media backup into fresh volumes and reconcile transactions accepted after that backup before any controlled cutover. Keep the release paused until the owner has reviewed the evidence.

Host checks and approval status are tracked in the [Phase 17 gate](phase-status/phase-17.md).
