#!/bin/sh
# Saves the database, the private files and the configuration to backups/<time>, or to the folder given.
# Kredenz pauses meanwhile, so that database and files agree. The backup contains the database password.
set -eu
# Synology keeps Docker here, outside the usual path.
PATH=$PATH:/usr/local/bin
cd "$(dirname "$0")"

fail() { echo "$*" >&2; exit 1; }

[ -f .env ] || fail "No .env here. Run this in the folder of your Kredenz installation."
target=${1:-backups/$(date +%Y%m%d-%H%M%S)}
[ ! -e "$target" ] || fail "$target already exists."
if [ ! -d "$(dirname "$target")" ]; then
  mkdir -p "$(dirname "$target")"
  [ -z "${SUDO_USER:-}" ] || chown "$SUDO_USER" "$(dirname "$target")"
fi
umask 077
mkdir "$target"
# Shared folders on a Synology ignore umask.
chmod 700 "$target"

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
# Copied, not printed by a container: what a container prints also goes to Docker's log, and on Synology the
# end of a large archive was lost there.
web=$(docker compose ps -aq web | head -n 1)
[ -n "$web" ] || { docker compose create web >/dev/null 2>&1; web=$(docker compose ps -aq web | head -n 1); }
docker cp "$web:/data" - > "$target/media.tar"
tar -tf "$target/media.tar" >/dev/null
gzip -c "$target/media.tar" > "$target/media.tgz"
rm "$target/media.tar"
cp .env docker-compose.yml "$target/"
[ -z "${SUDO_USER:-}" ] || chown -R "$SUDO_USER" "$target"
echo "Backup complete."
