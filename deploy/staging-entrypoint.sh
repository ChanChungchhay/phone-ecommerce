#!/bin/sh
set -eu

DJANGO_SECRET_KEY=$(cat /run/secrets/django_secret_key)
DB_PASSWORD=$(cat /run/secrets/mysql_app_password)
export DJANGO_SECRET_KEY DB_PASSWORD

exec "$@"
