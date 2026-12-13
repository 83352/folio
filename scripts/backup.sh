#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
: "${BACKUP_RECIPIENT:?Set the GPG public key fingerprint}"
out=${1:?Pass an unused backup path}
[[ ! -e "$out" ]] || { echo "Backup already exists" >&2; exit 1; }
tmp=$(mktemp "${out}.XXXXXX")
mapfile -t running < <(docker compose ps --services --status running)
cleanup() {
  rm -f "$tmp"
  if ((${#running[@]})); then docker compose start "${running[@]}" >&2; fi
}
trap cleanup EXIT
docker compose stop >/dev/null
docker compose run --rm -T --no-deps --entrypoint python capture -m app.archive pack |
  gpg --batch --yes --encrypt --recipient "$BACKUP_RECIPIENT" --output "$tmp"
ln "$tmp" "$out"
