#!/bin/sh
# Runs once, as the postgres superuser, when the postgres_data volume is first
# initialised. Creates the isolated gateway database (separate DB, no ledger
# tables/credentials shared with it). Safe if re-executed by hand.
set -eu

GATEWAY_DB="${PVC_FO_GATEWAY_DB_NAME:-pvcfo_gateway}"

if ! psql --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" -tAc \
    "SELECT 1 FROM pg_database WHERE datname='${GATEWAY_DB}'" | grep -q 1; then
    psql --username "${POSTGRES_USER}" --dbname "${POSTGRES_DB}" -v ON_ERROR_STOP=1 \
        -c "CREATE DATABASE \"${GATEWAY_DB}\" OWNER \"${POSTGRES_USER}\""
    echo "created database ${GATEWAY_DB}"
else
    echo "database ${GATEWAY_DB} already exists"
fi
