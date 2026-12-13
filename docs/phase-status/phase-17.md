# Phase 17 staging and launch gate

**Status** Staging package prepared. Container, TLS and host rehearsal pending.

## Implemented

- Separate Compose stacks for local demo and isolated staging. Staging has file-based secrets, internal networks, health checks, and immutable release image references.
- A multi-stage backend build with a non-root runtime, pinned Python dependencies and a patched pip. The staging Nginx template handles TLS, static compression, and a home-page-only hero preload. Access logs use paths without query strings.
- Operator commands for configuration checks, migrations, start, smoke, read-only integrity monitoring, reservation expiry, notification processing and a database-and-media backup bundle. The [staging and recovery runbook](../staging.md) records rollout and rollback steps.

## Evidence

| Check | Result |
| --- | --- |
| Local and staging Compose configuration against Compose schema | Passed |
| Staging shell syntax and configuration preflight fixtures | Passed |
| Production Django settings with staging flags and generated fixture key | Passed for HTTPS origin, secure cookies, proxy setup, and forced mock-off. The deployment check retained HSTS subdomain and preload policy warnings. |
| Local MySQL restore of synthetic data | Passed in a separate database with eight matching table counts |
| Stage Docker build, startup, TLS smoke, and combined database-and-media recovery | Pending. Docker is unavailable on this workstation. |

## Release decisions still open

Provide the isolated staging host, approved hostname and TLS files, immutable release images, and deployment secrets. Run the host smoke test and recovery rehearsal before staging approval. Staff acceptance, approved business policies, verified merchant sandbox behavior, and owner release approval remain separate gates for production launch.
