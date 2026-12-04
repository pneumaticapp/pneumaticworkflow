#!/bin/bash
# Reading and writing the Compose .env file for the setup scripts. Sourced, not executed.
# The caller sets ENV_FILE to the path of the .env file before calling these functions.

# Prints a random password made of [A-Za-z0-9], safe to write to .env unquoted.
#
# Arguments:  $1 - random bytes to draw, default 32
#             $2 - maximum length of the result, default 25
# Output:     the password and a newline on stdout
# Example:
#   gen_password          # stdout: 25 characters, e.g. kQ3vR9xLm2TzA7bW1nYcE5hJd
#   gen_password 24 20    # stdout: 20 characters, e.g. 8jLq0ZrT4mKvX2bN6pWs
gen_password() {
    openssl rand -base64 "${1:-32}" | tr -d "=+/" | cut -c1-"${2:-25}"
}

# Writes NAME="VALUE" to $ENV_FILE, replacing an existing or commented-out
# NAME= line, otherwise appending one. The value is double-quoted with \, "
# and $ escaped, so Compose reads it back literally.
#
# Arguments:  $1 - variable name, $2 - value (any single line)
# Globals:    ENV_FILE (read)
# Side effects: edits $ENV_FILE in place
# Example:
#   set_env_var LOGS_OTLP_EXPORT_AUTH 'Bearer a$b #c'
#   # .env:  LOGS_OTLP_EXPORT_AUTH="Bearer a\$b #c"
#   # Compose sees: Bearer a$b #c
set_env_var() {
    local name="$1" value="$2" line escaped
    # Unquoted, Compose interpolates $ and cuts at " #"; single quotes cannot hold a trailing backslash
    line="${name}=\"$(printf '%s' "$value" | sed 's/[\\"$]/\\&/g')\""
    if grep -qE "^#?\s*${name}=" "$ENV_FILE"; then
        # Values typed by the user may contain characters special to the sed replacement
        escaped=$(printf '%s' "$line" | sed 's/[\\|&]/\\&/g')
        sed -i "s|^#\?\s*${name}=.*|${escaped}|" "$ENV_FILE"
    else
        [ -z "$(tail -c1 "$ENV_FILE")" ] || echo "" >> "$ENV_FILE"
        printf '%s\n' "$line" >> "$ENV_FILE"
    fi
}

# Removes every active NAME= line from $ENV_FILE; commented-out "# NAME=" lines are kept.
#
# Arguments:  $1 - variable name
# Globals:    ENV_FILE (read)
# Side effects: edits $ENV_FILE in place
# Example:
#   # .env:  SETUP_INCOMPLETE="yes"
#   delete_env_var SETUP_INCOMPLETE
#   # .env:  (line removed)
delete_env_var() {
    sed -i "/^\s*$1=/d" "$ENV_FILE"
}

# Applies NAME=VALUE pairs to a copy of .env and replaces .env in one mv,
# so an interrupted run leaves .env either untouched or fully updated.
# Each pair is split at the first "=" and written with set_env_var.
#
# Arguments:  $@ - NAME=VALUE pairs; the value may contain "=" and spaces
# Globals:    ENV_FILE (read), _env_tmp (set to the temporary file path)
# Side effects: replaces $ENV_FILE; sets and then clears the EXIT trap,
#               which overrides any EXIT trap the caller has set
# Example:
#   write_env_vars "LOGS_ENABLE=yes" "LOGS_OTLP_EXPORT_AUTH=Bearer a=b"
#   # .env:  LOGS_ENABLE="yes"
#   #        LOGS_OTLP_EXPORT_AUTH="Bearer a=b"
write_env_vars() {
    local target="$ENV_FILE" pair
    _env_tmp="$target.tmp.$$"
    trap 'rm -f "$_env_tmp"' EXIT
    cp -p "$target" "$_env_tmp"
    local ENV_FILE="$_env_tmp"
    for pair in "$@"; do
        set_env_var "${pair%%=*}" "${pair#*=}"
    done
    mv "$_env_tmp" "$target"
    trap - EXIT
}

# Prints the value of the last active NAME= line of $ENV_FILE the way Compose
# reads it, or nothing if there is none; spaces around "=" are allowed:
#   "..."  up to the closing quote, with \\, \" and \$ unescaped (as written by set_env_var);
#          other escapes such as \n are not decoded, unlike Compose, so a value edited
#          by hand must not use them
#   '...'  up to the closing quote, literally
#   bare   up to " #" (an inline comment), trailing whitespace trimmed
#
# Arguments:  $1 - variable name
# Globals:    ENV_FILE (read)
# Output:     the value on stdout, no trailing newline
# Example:
#   # .env:  LOGS_ENABLE="yes"  # answered by start.sh
#   #        POSTGRES_PASSWORD="a\$b #c"
#   #        FRONTEND_URL=http://localhost # local
#   read_env_value LOGS_ENABLE        # stdout: yes
#   read_env_value POSTGRES_PASSWORD  # stdout: a$b #c
#   read_env_value FRONTEND_URL       # stdout: http://localhost
#   read_env_value MISSING_NAME       # stdout: (empty)
read_env_value() {
    local value
    value=$(grep -E "^\s*$1\s*=" "$ENV_FILE" 2>/dev/null | tail -1) || true
    value="${value#*=}"
    value="${value#"${value%%[![:space:]]*}"}"
    case "$value" in
        \"*) value=$(printf '%s' "${value#\"}" | sed -E 's/^((\\.|[^"\\])*)".*/\1/; s/\\(.)/\1/g') ;;
        \'*) value="${value#\'}"; value="${value%%\'*}" ;;
        *)   value=$(printf '%s' "$value" | sed -E 's/[[:space:]]+#.*//; s/[[:space:]]+$//') ;;
    esac
    printf '%s' "$value"
}
