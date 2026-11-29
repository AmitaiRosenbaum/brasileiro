#!/usr/bin/env bash
set -euo pipefail

# Conservatively collect the public supplementary material linked from Beto
# Chedid's MQA YouTube series. Metadata and downloads are separate on purpose:
# retrying a file host must never result in another request to YouTube.

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
data_root="${MQA_DATA_ROOT:-$repo_root/data/mqa}"
metadata_dir="$data_root/metadata"
materials_dir="$data_root/materials"
logs_dir="$data_root/logs"
channel_url="https://www.youtube.com/@BetoChedid/videos"

mkdir -p "$metadata_dir" "$materials_dir" "$logs_dir"

usage() {
  echo "Usage: $0 metadata|manifest|download [options]"
  echo
  echo "  metadata  Fetch the 345 public MQA descriptions slowly and resumably"
  echo "  manifest  Extract supplementary-material URLs into manifest.csv"
  echo "  download  Download pending manifest entries slowly and resumably"
}

case "${1:-}" in
  metadata)
    # The archive is the checkpoint. --no-overwrites also protects already
    # captured descriptions if a run is interrupted between file and archive.
    # The channel intersperses non-MQA uploads, so the first 345 channel
    # items do not contain all 345 numbered MQA episodes.
    exec uvx --from yt-dlp yt-dlp \
      --skip-download \
      --write-description \
      --no-overwrites \
      --download-archive "$metadata_dir/youtube.archive" \
      --force-write-archive \
      --playlist-end 400 \
      --match-title '(?i)^MQA\s*#\s*[0-9]+' \
      --extractor-args 'youtube:skip=hls,dash' \
      --sleep-requests 0.75 \
      --sleep-interval 4 \
      --max-sleep-interval 9 \
      --retries 5 \
      --retry-sleep 'http:exp=15:180' \
      --retry-sleep 'extractor:exp=15:180' \
      --print-to-file \
        '%(.{id,title,upload_date,webpage_url})j' \
        "$metadata_dir/videos.jsonl" \
      -o "$metadata_dir/%(id)s.%(ext)s" \
      "$channel_url"
    ;;
  manifest)
    exec python3 "$repo_root/scripts/mqa_manifest.py" \
      --metadata-dir "$metadata_dir" \
      --output "$data_root/manifest.csv"
    ;;
  download)
    shift
    exec python3 "$repo_root/scripts/mqa_download.py" \
      --manifest "$data_root/manifest.csv" \
      --output-dir "$materials_dir" \
      --log "$logs_dir/downloads.jsonl" \
      "$@"
    ;;
  *)
    usage
    exit 2
    ;;
esac
