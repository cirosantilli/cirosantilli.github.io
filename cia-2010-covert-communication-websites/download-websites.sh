#!/usr/bin/env bash
# Apply the historical dump's per-domain date windows to the Python downloader.
set -euo pipefail

if (( $# > 2 )); then
  echo "Usage: $0 [DOMAINS_FILE [OUTPUT_DIRECTORY]]" >&2
  exit 2
fi
script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if (( $# )); then
  domain_list=$(cat -- "$1")
else
  domain_list=$(jq -r '.[].host' "$script_dir/../../media/cia-2010-covert-communication-websites/hits.json")
fi

domains=()
while IFS= read -r domain; do
  domain=${domain%$'\r'}
  [[ -z $domain || $domain == \#* ]] && continue
  if [[ ! $domain =~ ^([[:alnum:]]([[:alnum:]-]*[[:alnum:]])?\.)+[[:alnum:]]([[:alnum:]-]*[[:alnum:]])?$ ]]; then
    echo "Invalid domain: $domain" >&2
    exit 2
  fi
  domains+=("${domain,,}")
done <<< "$domain_list"
if (( ${#domains[@]} == 0 )); then
  echo 'No domains found' >&2
  exit 2
fi

failures=0
for index in "${!domains[@]}"; do
  domain=${domains[index]}
  printf 'DOMAIN: %s (%d/%d)\n' "$domain" "$((index + 1))" "${#domains[@]}"
  if "$script_dir/../bin/wayback-machine-download" --output "${2:-.}" \
      --from 20030101000000 --to 20140101000000 \
      --skip-file "$script_dir/../../cia-2010-websites-dump/skip.json" "$domain"; then
    continue
  else
    status=$?
    if (( status >= 128 )); then exit "$status"; fi
    printf 'FAILED: %s (exit %d)\n' "$domain" "$status" >&2
    failures=1
  fi
done
exit "$failures"
