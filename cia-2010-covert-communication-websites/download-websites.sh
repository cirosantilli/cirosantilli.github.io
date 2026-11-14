#!/usr/bin/env bash
# Pass a domain list and optional output directory for a separate review dump.
# For bounded downloads from a full domain/DNS list, including Tor support,
# use the adjacent download-websites.py instead (see --help).
set -euo pipefail

download_site() {
  local url=$1 domain f t
  shift
  domain="${url#http*://}"
  domain="${domain%/}"
  f=20030101000000
  t=20140101000000
  # These have some large legit websites on the selected timerange which
  # we'd rather exclude to speed things up and reduce noise.
  case "$domain" in
    altworldnews.com) f=20090101000000 ;;
    azerinews.org) t=20120101000000 ;;
    bcenews.com) f=20050101000000 ;;
    globaltourist.net) t=20120401000000 ;;
    inside-vc.com) f=20050101000000 ;;
    inews-today.com) t=20130601000000 ;;
    www.cultura-digital.net) f=20060101000000 ;;
    www.headlines2day.com) t=20120101000000 ;;
  esac
  wayback_machine_downloader -s -f "$f" -t "$t" "$@" "$url"
}

if (( $# > 2 )); then
  echo "Usage: $0 [DOMAINS_FILE [OUTPUT_DIRECTORY]]" >&2
  exit 2
fi

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
if (( $# )); then
  output=${2:-websites-review}
  domains=()
  while IFS= read -r domain || [ -n "$domain" ]; do
    domain=${domain%$'\r'}
    [[ -z $domain || $domain == \#* ]] && continue
    if [[ ! $domain =~ ^([[:alnum:]]([[:alnum:]-]*[[:alnum:]])?\.)+[[:alnum:]]([[:alnum:]-]*[[:alnum:]])?$ ]]; then
      echo "Invalid domain in $1: $domain" >&2
      exit 2
    fi
    domains+=("${domain,,}")
  done < "$1"
  if (( ${#domains[@]} == 0 )); then
    echo "No domains found in $1" >&2
    exit 2
  fi
  failures=0
  for index in "${!domains[@]}"; do
    domain=${domains[index]}
    printf 'DOMAIN: %s (%d/%d)\n' "$domain" "$((index + 1))" "${#domains[@]}"
    if RUBYLIB="$script_dir${RUBYLIB:+:$RUBYLIB}" \
       RUBYOPT="${RUBYOPT:+$RUBYOPT }-rdownload-websites-cdx" \
       download_site "http://$domain/" --directory "$output/$domain"; then
      continue
    else
      status=$?
      if (( status >= 128 )); then
        exit "$status"
      fi
      printf 'FAILED: %s (exit %d)\n' "$domain" "$status" >&2
      failures=1
    fi
  done
  exit "$failures"
else
  jq -r '.[].archive' < "$script_dir/../../media/cia-2010-covert-communication-websites/hits.json" |
    grep web.archive.org |
    cut -c 44- |
    while IFS= read -r url; do
      domain="${url#http*://}"
      domain="${domain%/}"
      if [ ! -d "websites/$domain" ]; then
        download_site "$url"
      fi
    done
fi
