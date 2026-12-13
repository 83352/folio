#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
archive=${1:?Pass the encrypted backup path}
project=${2:?Pass a NEW compose project name for the restored volumes}
[[ "$project" =~ ^[a-z0-9][a-z0-9_-]*$ ]] || exit 2
if [[ -n "$(docker volume ls -q --filter "label=com.docker.compose.project=$project")" ]]; then
  echo "Project already owns volumes. Pick a fresh project name." >&2; exit 1
fi
gpg --decrypt "$archive" |
  docker compose -p "$project" run --rm -T --no-deps --entrypoint python capture -m app.archive restore
echo "Restored and checked SQLite integrity in project $project. Services are stopped."
