#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."
stage_env=${SMCS_STAGING_ENV_FILE:-.env.staging}
stage_project=${SMCS_STAGING_PROJECT:-smcs-staging}

compose() {
    docker compose --project-name "$stage_project" --env-file "$stage_env" -f compose.staging.yaml "$@"
}

stage_host() {
    compose config --format json | python3 deploy/check_staging_config.py
}

smoke() {
    local host origin redirect permissions
    host=$(stage_host)
    origin="https://$host"
    redirect=$(curl --fail --silent --show-error --max-time 10 --output /dev/null \
        --write-out '%{http_code} %{redirect_url}' "http://$host/health/")
    [[ "$redirect" == "308 $origin/health/" ]] || { printf '%s\n' 'Staging HTTP redirect failed.' >&2; return 1; }
    curl --fail --silent --show-error --max-time 10 --dump-header - --output /dev/null "$origin/" \
        | awk 'tolower($1) == "strict-transport-security:" && $2 ~ /^max-age=[1-9]/ { passed=1 } END { exit !passed }'
    curl --fail --silent --show-error --max-time 10 "$origin/health/" \
        | python3 -c 'import json, sys; assert json.load(sys.stdin)["status"] == "ok"'
    curl --fail --silent --show-error --max-time 10 "$origin/api/v1/catalog/products/" \
        | python3 -c 'import json, sys; data=json.load(sys.stdin); assert isinstance(data["count"], int) and isinstance(data["results"], list)'
    curl --fail --silent --show-error --max-time 10 "$origin/api/v1/capabilities/" \
        | python3 -c 'import json, sys; assert json.load(sys.stdin)["mock_khqr_enabled"] is False'
    curl --fail --silent --show-error --max-time 10 --output /dev/null "$origin/static/admin/css/base.css"
    permissions=$(curl --silent --show-error --max-time 10 --output /dev/null --write-out '%{http_code}' "$origin/api/v1/admin/inventory/")
    [[ "$permissions" == 401 ]] || { printf '%s\n' 'Anonymous access check failed.' >&2; return 1; }
    compose exec -T backend python manage.py smcs_ops_status --strict
    printf '%s\n' 'Staging HTTPS, readiness, catalog, static files, inventory authorization, payment configuration and integrity passed.'
}

backup() {
    local destination=${1:?Supply a new directory for the backup bundle}
    stage_host >/dev/null
    require_idle_app
    umask 077
    mkdir -- "$destination"
    compose config --images > "$destination/release-images.txt"
    date -u +'%Y-%m-%dT%H:%M:%SZ' > "$destination/captured-at-utc.txt"
    compose exec -T db sh -ec '
        MYSQL_PWD=$(cat /run/secrets/mysql_app_password)
        export MYSQL_PWD
        exec mysqldump --protocol=TCP -h 127.0.0.1 -u "$MYSQL_USER" --single-transaction \
            --no-tablespaces --set-gtid-purged=OFF --hex-blob "$MYSQL_DATABASE"
    ' | gzip > "$destination/database.sql.gz"
    compose run --no-deps --rm -T backend tar -czf - -C /app/media . > "$destination/media.tar.gz"
    (cd "$destination" && sha256sum release-images.txt captured-at-utc.txt database.sql.gz media.tar.gz > SHA256SUMS)
    printf 'Backup complete: %s\n' "$destination"
}

require_idle_app() {
    local running
    running=$(compose --profile jobs --profile ops ps --all --status running --services)
    if grep -Eq '^(backend|web|expire-reservations|deliver-notifications|migrate)$' <<< "$running"; then
        printf '%s\n' 'Pause scheduled jobs and stop web and backend before proceeding.' >&2
        return 1
    fi
}

require_fresh_restore_project() {
    local containers networks volumes owned_networks owned_volumes resource
    local project_label="label=com.docker.compose.project=$stage_project"
    containers=$(docker ps -a --quiet --filter "$project_label")
    owned_networks=$(docker network ls --quiet --filter "$project_label")
    owned_volumes=$(docker volume ls --quiet --filter "$project_label")
    networks=$(docker network ls --format '{{.Name}}')
    volumes=$(docker volume ls --quiet)
    if [[ -n "$containers$owned_networks$owned_volumes" ]]; then
        printf 'Restore project %s already has Docker resources. Select a fresh project.\n' "$stage_project" >&2
        return 1
    fi
    for resource in ingress app data; do
        if grep -Fxq -- "${stage_project}_${resource}" <<< "$networks"; then
            printf '%s\n' 'Restore project network already exists. Select a fresh project.' >&2
            return 1
        fi
    done
    for resource in mysql_data django_static django_media; do
        if grep -Fxq -- "${stage_project}_${resource}" <<< "$volumes"; then
            printf '%s\n' 'Restore project volume already exists. Select a fresh project.' >&2
            return 1
        fi
    done
}

restore() (
    local bundle=${1:?Supply a backup bundle directory}
    local scratch name tables restoring=0
    local -a files=(SHA256SUMS captured-at-utc.txt release-images.txt database.sql.gz media.tar.gz)
    if [[ ! ${SMCS_STAGING_PROJECT:-} =~ ^smcs-staging-restore-[a-z0-9][a-z0-9_-]*$ ]]; then
        printf '%s\n' 'Set SMCS_STAGING_PROJECT to an explicit new smcs-staging-restore-<identifier>.' >&2
        return 1
    fi
    umask 077
    scratch=$(mktemp -d "${TMPDIR:-/tmp}/smcs-restore.XXXXXXXX")
    cleanup_restore() {
        local result=$? file
        for file in "${files[@]}"; do rm -f -- "$scratch/$file"; done
        rmdir -- "$scratch"
        if [[ $result != 0 && $restoring == 1 ]]; then
            printf 'Restore stopped. Inspect isolated project %s and use a fresh project for any new attempt.\n' "$stage_project" >&2
        fi
        exit "$result"
    }
    trap cleanup_restore EXIT
    for name in "${files[@]}"; do
        if [[ ! -f "$bundle/$name" || -L "$bundle/$name" ]]; then
            printf 'Expected a regular backup file named %s.\n' "$name" >&2
            return 1
        fi
        cp --reflink=auto -- "$bundle/$name" "$scratch/$name"
    done
    compose config --format json | python3 deploy/check_staging_config.py \
        --restore-project "$stage_project" --backup "$scratch" >/dev/null

    mkdir -p .runtime/staging-locks
    exec 9>".runtime/staging-locks/${stage_project}.lock"
    flock -n 9 || { printf '%s\n' 'Another restore is using this project name.' >&2; return 1; }
    require_fresh_restore_project
    restoring=1
    compose up -d --wait db
    tables=$(compose exec -T db sh -ec '
        MYSQL_PWD=$(cat /run/secrets/mysql_app_password)
        export MYSQL_PWD
        exec mysql --protocol=TCP -h 127.0.0.1 -u "$MYSQL_USER" --database="$MYSQL_DATABASE" --batch --skip-column-names \
            --execute="SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()"
    ')
    if [[ "$tables" != 0 ]]; then
        printf '%s\n' 'The restore database is not empty. Select a fresh project.' >&2
        return 1
    fi
    compose run --no-deps --rm -T backend python -c '
from pathlib import Path
if any(Path("/app/media").iterdir()):
    raise SystemExit("The restore media volume is not empty.")
'
    gzip -dc -- "$scratch/database.sql.gz" | compose exec -T db sh -ec '
        MYSQL_PWD=$(cat /run/secrets/mysql_app_password)
        export MYSQL_PWD
        exec mysql --protocol=TCP -h 127.0.0.1 -u "$MYSQL_USER" --database="$MYSQL_DATABASE" --binary-mode --local-infile=0
    '
    compose run --no-deps --rm -T backend python -c '
import sys
import tarfile
from pathlib import Path
media = Path("/app/media")
if any(media.iterdir()):
    raise SystemExit("The restore media volume is not empty.")
with tarfile.open(fileobj=sys.stdin.buffer, mode="r|gz") as archive:
    archive.extractall(path=media, filter="data")
' < "$scratch/media.tar.gz"
    compose run --no-deps --rm -T backend sh -ec 'python manage.py migrate --check && python manage.py smcs_ops_status --strict'
    printf 'Restored and verified isolated project %s. Collect static files before HTTPS startup.\n' "$stage_project"
)

case ${1:-} in
    preflight)
        host=$(stage_host)
        printf 'Validated staging configuration for %s.\n' "$host"
        ;;
    migrate)
        stage_host >/dev/null
        require_idle_app
        compose up -d --wait db
        compose run --rm --no-deps -T migrate
        ;;
    up)
        stage_host >/dev/null
        compose up -d --wait db backend web
        ;;
    smoke)
        smoke
        ;;
    expire)
        compose run --rm --no-deps -T expire-reservations
        ;;
    notifications)
        compose run --rm --no-deps -T deliver-notifications
        ;;
    status)
        compose exec -T backend python manage.py smcs_ops_status --strict
        ;;
    backup)
        backup "${2:-}"
        ;;
    restore)
        restore "${2:-}"
        ;;
    *)
        printf '%s\n' 'Usage: bash deploy/staging.sh preflight|migrate|up|smoke|expire|notifications|status|backup NEW_DIRECTORY|restore BUNDLE' >&2
        exit 2
        ;;
esac
