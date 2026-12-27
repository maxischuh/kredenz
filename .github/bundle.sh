#!/bin/sh
# Collects what an installation from the published images needs: .github/bundle.sh <namespace> <version> <folder>
set -eu
cd "$(dirname "$0")/.."
namespace=$1 version=$2 target=$3
mkdir -p "$target/kredenz"
sed "s|KREDENZ_NAMESPACE|$namespace|; s|KREDENZ_VERSION|$version|" .github/docker-compose.images.yml > "$target/images.yml"
# Without fixed names, a restore rehearsal in another project gets its own volumes and networks.
POSTGRES_PASSWORD=unused docker compose -p mise --profile updater --project-directory . -f docker-compose.yml -f "$target/images.yml" config --no-interpolate --no-path-resolution > "$target/config.yml"
grep -v '^    name: mise_' "$target/config.yml" > "$target/docker-compose.yml"
cp "$target/docker-compose.yml" .env.example generate_config.sh backup.sh update.sh "$target/kredenz/"
tar -czf "$target/kredenz.tar.gz" -C "$target" kredenz
cp .env.example "$target/env.example"
rm -r "$target/kredenz" "$target/images.yml" "$target/config.yml"
