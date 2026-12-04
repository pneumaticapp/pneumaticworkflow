#!/usr/bin/env bash
set -euo pipefail

root=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
real_docker=$(command -v docker)
mkdir "$work/bin"
printf '#!/bin/sh\nexit 0\n' > "$work/bin/docker"
chmod +x "$work/bin/docker"

unset LOGS_OTLP_EXPORT_AUTH LOGS_OTLP_EXPORT_ENDPOINT
unset LOGS_ELASTICSEARCH_API_KEY LOGS_ELASTICSEARCH_USER LOGS_ELASTICSEARCH_PASSWORD

run_startup() {
    local name="$1"
    shift
    mkdir "$work/$name"
    cp "$root/start.sh" "$work/$name/"
    mkdir -p "$work/$name/scripts"
    cp -r "$root/scripts/includes" "$work/$name/scripts/"
    printf 'MCP_ENABLE=no\n# LOGS_OTLP_EXPORT_AUTH=\n# LOGS_ELASTICSEARCH_PASSWORD=\n' > "$work/$name/.env"
    printf '%s\n' "$@" | PATH="$work/bin:$PATH" bash "$work/$name/start.sh" > "$work/$name/output"
}

check_value() {
    local name="$1" key="$2" expected="$3"
    "$real_docker" compose --env-file "$work/$name/.env" -f "$root/docker-compose.yml" config --environment |
        grep -Fx "$key=$expected" > /dev/null
}

secret=$'demo $UNSET_VAR ${HOME} # literal \' " | & \\n \\'
otlp_url='http://[::1]:3100/otlp?name=$literal&mode=push'
run_startup otlp y 1 '' 'receiver:3100/otlp' 'https:///otlp' "$otlp_url" "Bearer $secret" 3
[[ $(grep -c 'Enter a valid http:// or https:// receiver URL with a host' "$work/otlp/output") == 3 ]]
check_value otlp LOGS_OTLP_EXPORT_ENDPOINT "$otlp_url"
check_value otlp LOGS_OTLP_EXPORT_AUTH "Bearer $secret"
check_value otlp COMPOSE_PROFILES logs-otlp

if run_startup incomplete y 1 'not-a-url' || grep -Eq '^(LOGS_ENABLE|COMPOSE_PROFILES)=' "$work/incomplete/.env"; then
    printf '%s\n' 'Expected startup to fail without saving an invalid URL' >&2
    exit 1
fi

run_startup elasticsearch-password y 2 https://es.example:9200 2 collector "$secret" 3
check_value elasticsearch-password LOGS_ELASTICSEARCH_PASSWORD "$secret"
check_value elasticsearch-password LOGS_ELASTICSEARCH_API_KEY ''

run_startup elasticsearch-key y 2 https://es.example:9200 1 "$secret" 3
check_value elasticsearch-key LOGS_ELASTICSEARCH_API_KEY "$secret"
check_value elasticsearch-key LOGS_ELASTICSEARCH_PASSWORD ''

printf '%s\n' 'Startup logging regression tests passed.'
