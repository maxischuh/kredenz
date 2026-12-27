#!/bin/sh
# Updates an installation from the published images: backs up, then replaces the release files and starts them.
#   ./update.sh            newest release
#   ./update.sh --check    only say whether there is one
#   ./update.sh 0.2.0      a certain release
# Needs only Docker: the image asks GitHub for the newest release, and every image carries its own release files.
# Your own Compose changes belong in docker-compose.override.yml; docker-compose.yml is replaced.
set -eu
# Synology keeps Docker here, outside the usual path.
PATH=$PATH:/usr/local/bin

repository=${KREDENZ_REPOSITORY:-https://github.com/maxischuh/kredenz}
releases=${KREDENZ_RELEASES:-https://api.github.com/repos/maxischuh/kredenz/releases}

fail() { echo "$*" >&2; exit 1; }

# The newer of two versions. A beta comes before its release: 0.2.0-beta.1 < 0.2.0-beta.2 < 0.2.0.
newer() {
  printf '%s\n%s\n' "$1" "$2" | awk '
    function key(version, main, parts, n, i, out) {
      n = split(version, main, "-"); split(main[1], parts, ".")
      out = sprintf("%06d%06d%06d", parts[1], parts[2], parts[3])
      if (n < 2) return out "z"
      n = split(substr(version, index(version, "-") + 1), parts, ".")
      for (i = 1; i <= n; i++) out = out (parts[i] ~ /^[0-9]+$/ ? sprintf(".%06d", parts[i]) : "." parts[i])
      return out
    }
    { k = key($0); if (NR == 1 || k > best) { best = k; version = $0 } } END { print version }'
}

# Everything is read before anything is replaced, this script included.
main() {
  cd "$(dirname "$0")"
  [ -f .env ] || fail "No .env here. Run this in the folder of your Kredenz installation."
  image=$(sed -n 's|^ *image: *\([^ ]*/kredenz:[^ ]*\) *$|\1|p' docker-compose.yml | head -n 1)
  current=${image##*:}
  [ -n "$current" ] || fail "This installation is built from source. Update it with: git pull && ./backup.sh && docker compose up --build -d --remove-orphans"

  check=false wanted=
  case ${1:-} in
    --check) check=true ;;
    -*) fail "Usage: ./update.sh [--check | version]" ;;
    *) wanted=${1:-}; wanted=${wanted#v} ;;
  esac
  if [ -z "$wanted" ]; then
    list=$(docker run --rm "$image" /app/.venv/bin/python -c 'import json, sys, urllib.request; sys.tracebacklimit = 0; print(*(release["tag_name"] for release in json.load(urllib.request.urlopen(sys.argv[1], timeout=30))), sep="\n")' "$releases") || fail "Could not ask GitHub for the newest release."
    # Betas are offered only to those who already run one.
    case $current in *-*) skip='^$' ;; *) skip='-' ;; esac
    wanted=$current
    for version in $(printf '%s\n' "$list" | sed -n 's/^v\([0-9][0-9A-Za-z.-]*\)$/\1/p' | grep -v -e "$skip"); do
      wanted=$(newer "$wanted" "$version")
    done
  fi
  case $wanted in *[!0-9A-Za-z.-]*) fail "Not a version: $wanted" ;; esac
  if [ "$wanted" = "$current" ]; then echo "Kredenz $current is up to date."; exit 0; fi
  [ "$(newer "$current" "$wanted")" = "$wanted" ] || fail "$wanted is older than $current, and an older release cannot read a newer database. See docs/OPERATIONS.md, Roll back."
  echo "Kredenz $wanted is available, $current is installed: $repository/releases/tag/v$wanted"
  if $check; then exit 0; fi

  new=.update-$wanted
  rm -rf "$new"
  mkdir "$new"
  trap 'rm -rf "$new"' EXIT
  trap 'exit 130' INT TERM
  docker pull --quiet "${image%:*}:$wanted" >/dev/null || fail "Could not download Kredenz $wanted. Nothing was changed."
  # Copied, not streamed: on some servers the end of a stream gets lost.
  container=$(docker create "${image%:*}:$wanted")
  docker cp "$container:/app/setup/kredenz.tar.gz" "$new/" >/dev/null || { docker rm "$container" >/dev/null; fail "Kredenz $wanted has no setup files. Nothing was changed."; }
  docker rm "$container" >/dev/null
  tar -xzof "$new/kredenz.tar.gz" -C "$new"
  new_files=$new/kredenz
  # Download everything first, so Kredenz pauses only briefly.
  docker compose --project-directory . --env-file .env -f "$new_files/docker-compose.yml" pull --quiet || fail "Could not download the images. Nothing was changed."

  backup=backups/$(date +%Y%m%d-%H%M%S)-$current
  ./backup.sh "$backup"
  for file in docker-compose.yml .env.example generate_config.sh backup.sh update.sh; do
    [ -z "${SUDO_USER:-}" ] || chown "$SUDO_USER" "$new_files/$file"
    mv "$new_files/$file" "$file"
  done
  docker compose up -d --wait --remove-orphans || fail "Kredenz $wanted did not start. See: docker compose logs migrate web. Your data from before is in $backup; docs/OPERATIONS.md, Roll back, explains the way back."
  echo "Kredenz $wanted is running. The backup from before is in $backup."
}

main "$@"
