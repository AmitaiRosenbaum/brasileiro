#!/usr/bin/env bash

set -euo pipefail

repo_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
deploy_host="${DEPLOY_HOST:-oracle}"
remote_dir="${DEPLOY_REMOTE_DIR:-/home/ubuntu/brasileiro}"
image_repository="${BACKEND_IMAGE:-ghcr.io/amitairosenbaum/brasileiro-django}"
release="${1:-$(git -C "$repo_dir" rev-parse --short=7 HEAD)}"
image="${image_repository}:${release}"
image_archive="$(mktemp "/tmp/brasileiro-backend-${release}.XXXXXX.tar.gz")"
remote_archive="/tmp/brasileiro-backend-${release}.tar.gz"

cleanup() {
  rm -f "$image_archive"
}
trap cleanup EXIT

if ! git -C "$repo_dir" diff --quiet || ! git -C "$repo_dir" diff --cached --quiet; then
  echo "Tracked files have uncommitted changes. Commit and test them before deploying." >&2
  exit 1
fi

if ! git -C "$repo_dir" merge-base --is-ancestor HEAD origin/main; then
  echo "The current commit is not on origin/main. Push it before deploying." >&2
  exit 1
fi

echo "Building backend image ${image}"
docker build --tag "$image" "$repo_dir/back-end"

echo "Compressing backend image"
docker save "$image" | gzip > "$image_archive"
echo "Transferring $(du -h "$image_archive" | cut -f1) image archive to ${deploy_host}"
rsync \
  --partial \
  --info=progress2 \
  -e "ssh -o ServerAliveInterval=30 -o ServerAliveCountMax=6" \
  "$image_archive" \
  "${deploy_host}:${remote_archive}"

echo "Loading backend image on ${deploy_host}"
ssh \
  -o ServerAliveInterval=30 \
  -o ServerAliveCountMax=6 \
  "$deploy_host" \
  bash -s -- "$remote_archive" <<'REMOTE_LOAD'
set -euo pipefail

archive="$1"
exec 9>/tmp/brasileiro-docker-load.lock
flock -w 300 9
gunzip -c "$archive" | docker load
rm -f "$archive"
REMOTE_LOAD

echo "Backing up, migrating, and switching the backend"
ssh "$deploy_host" bash -s -- "$remote_dir" "$image" "$release" <<'REMOTE_SCRIPT'
set -euo pipefail

remote_dir="$1"
image="$2"
release="$3"
cd "$remote_dir"

mkdir -p backups
docker compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
  </dev/null > "backups/pre-${release}.dump"
cp docker-compose.yml "docker-compose.yml.pre-${release}"
sed -i -E "s#image: ghcr.io/amitairosenbaum/brasileiro-django:[^[:space:]]+#image: ${image}#" docker-compose.yml
docker compose run -T --rm backend python manage.py migrate --noinput </dev/null
docker compose up -d --no-deps backend
docker compose ps backend
running_image="$(docker inspect brasileiro-backend-1 --format '{{.Config.Image}}')"
if [[ "$running_image" != "$image" ]]; then
  echo "Expected ${image}, but production is running ${running_image}." >&2
  exit 1
fi
REMOTE_SCRIPT

echo "Waiting for the public API"
for attempt in $(seq 1 12); do
  if curl --fail --silent --show-error \
    --output /dev/null https://api.musicbrasileiro.com/auth/csrf/; then
    echo "Backend ${release} is live and healthy."
    echo "Deploy the frontend separately with ./scripts/deploy-frontend.sh <pages-project>."
    exit 0
  fi
  if [[ "$attempt" -eq 12 ]]; then
    echo "The backend did not pass its health check. Inspect with:" >&2
    echo "  ssh ${deploy_host} 'cd ${remote_dir} && docker compose logs --tail=100 backend'" >&2
    exit 1
  fi
  sleep 5
done
