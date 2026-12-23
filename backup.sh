#!/bin/sh
# Saves the database, the private files and the configuration to backups/<time>, or to the folder given.
# Kredenz pauses meanwhile, so that database and files agree. The backup contains the database password.
set -eu
cd "$(dirname "$0")"

fail() { echo "$*" >&2; exit 1; }

[ -f .env ] || fail "No .env here. Run this in the folder of your Kredenz installation."
target=${1:-backups/$(date +%Y%m%d-%H%M%S)}
[ ! -e "$target" ] || fail "$target already exists."
umask 077
mkdir -p "$target"

running=$(docker compose ps --status running --services)
resume() {
  status=$?
  trap - EXIT
  case "
$running
" in *"
web
"*) docker compose start web >/dev/null 2>&1 || echo "Kredenz did not start again. Run: docker compose up -d" >&2 ;; esac
  [ $status -eq 0 ] || echo "The backup in $target is incomplete. Do not use it." >&2
  exit $status
}
trap resume EXIT
trap 'exit 130' INT TERM

echo "Backing up to $target"
docker compose stop web >/dev/null 2>&1
docker compose up -d --wait db >/dev/null 2>&1 || fail "The database does not start. See: docker compose logs db"
docker compose exec -T db pg_dump -U mise -d mise -Fc > "$target/mise.dump"
docker compose exec -T db pg_restore --list < "$target/mise.dump" >/dev/null
docker compose run --rm --no-deps -T --entrypoint tar web -cz -C /data . > "$target/media.tgz"
tar -tzf "$target/media.tgz" >/dev/null
cp .env docker-compose.yml "$target/"
echo "Backup complete."
