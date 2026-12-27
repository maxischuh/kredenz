#!/bin/sh
# Writes .env: asks for the address and the port and creates a random database password.
# Without a terminal the suggested values are used; WEB_PORT, KREDENZ_ADDRESS and KREDENZ_UPDATER answer in advance.
set -eu
# Synology keeps Docker here, outside the usual path.
PATH=$PATH:/usr/local/bin
cd "$(dirname "$0")"

fail() { echo "$*" >&2; exit 1; }

ask() { # question, suggestion
  answer=
  if [ -t 0 ]; then
    printf '%s [%s]: ' "$1" "$2" >&2
    read -r answer || true
  fi
  printf '%s\n' "${answer:-$2}"
}

local_address() {
  address=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' | head -n 1)
  [ -n "$address" ] || address=$(ipconfig getifaddr en0 2>/dev/null) || address=127.0.0.1
  printf '%s\n' "$address"
}

[ ! -e .env ] || fail ".env already exists and stays as it is. Edit it to change a setting, then run: docker compose up -d"
[ -f .env.example ] || fail ".env.example is missing. Unpack the release again."
volume=${COMPOSE_PROJECT_NAME:-mise}_pgdata
if docker volume inspect "$volume" >/dev/null 2>&1; then
  fail "The volume $volume already holds a Kredenz database, which keeps its old password. Put its .env back here instead of creating a new one."
fi

port=${WEB_PORT:-$(ask 'Port on this server' 8080)}
case $port in ''|0*|*[!0-9]*|??????*) fail "Not a port: $port" ;; esac
[ "$port" -le 65535 ] || fail "Not a port: $port"

address=${KREDENZ_ADDRESS:-$(ask 'Address people will open in the browser' "http://$(local_address):$port")}
# The browser sends its address in lower case, without a path and without the standard port.
address=$(printf '%s' "$address" | tr '[:upper:]' '[:lower:]')
case $address in http://*|https://*) ;; *://*) fail "Use an address with http or https." ;; *) address=http://$address ;; esac
scheme=${address%%://*}
host=${address#*://}
host=${host%%/*}
case $host in ''|:*|*[!a-z0-9.:_-]*) fail "Not an address: $address" ;; esac
if [ "$scheme" = https ]; then
  secure=true
  host=${host%:443}
  origins="\"https://$host\""
else
  secure=false
  case $host in *:*) ;; *) host=$host:$port ;; esac
  host=${host%:80}
  origins="\"http://$host\""
  for own in "127.0.0.1:$port" "localhost:$port"; do
    own=${own%:80}
    [ "$own" = "$host" ] || origins="$origins,\"http://$own\""
  done
fi

updater=${KREDENZ_UPDATER:-$(ask 'Install updates with a button in Kredenz? Adds a container that controls Docker (yes or no)' no)}
case $updater in [Yy]|[Yy][Ee][Ss]) updater=updater ;; [Nn]|[Nn][Oo]) updater= ;; *) fail "Answer yes or no: $updater" ;; esac

password=$(od -An -N24 -tx1 /dev/urandom | tr -d ' \n')
[ ${#password} -eq 48 ] || fail "Could not create a random password."

umask 077
trap 'rm -f .env.new' EXIT
sed -e "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=$password|" \
    -e "s|^WEB_PORT=.*|WEB_PORT=$port|" \
    -e "s|^COMPOSE_PROFILES=.*|COMPOSE_PROFILES=$updater|" \
    -e "s|^KREDENZ_ALLOWED_ORIGINS=.*|KREDENZ_ALLOWED_ORIGINS=[$origins]|" \
    -e "s|^KREDENZ_COOKIE_SECURE=.*|KREDENZ_COOKIE_SECURE=$secure|" .env.example > .env.new
mv .env.new .env
# Shared folders on a Synology ignore umask.
chmod 600 .env

echo "Wrote .env. Start Kredenz with: docker compose up -d"
echo "Then open $scheme://$host"
