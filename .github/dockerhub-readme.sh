#!/bin/sh
# Prints README.md for the Docker Hub page: .github/dockerhub-readme.sh <version>
# Docker Hub knows neither the repository's relative links nor <picture>.
set -eu
cd "$(dirname "$0")/.."
repository=maxischuh/kredenz
files=https://github.com/$repository/blob/v$1
images=https://raw.githubusercontent.com/$repository/v$1
sed -E -e '/^<\/?picture>$/d' -e '/^ *<source /d' \
  -e "s#^ *<img src=\"([^\"]*)\" alt=\"([^\"]*)\".*#![\2]($images/\1)#" \
  -e "/^!\[/!s#\]\(#]($files/#g" -e "s@\]\($files/(https?:|\#)@](\1@g" README.md
