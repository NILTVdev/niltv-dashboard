#!/usr/bin/env bash
# Keeps the dashboard's server rendering warm (run from cron every 5 minutes).
#
# The dashboard runs on Amplify's compute, which shuts an instance down after a
# few idle minutes; the next click then waits ~1.2 s for a new one to start.
# With a handful of staff users most clicks paid that. Two requests at once
# keep two instances alive, so a page and its prefetches usually find one warm.
#
# /api/health is public, renders on the same compute as every page and makes
# one cheap keyed call to the API. Costs about 5 cents a month in Amplify time.
set -u
URL="${KEEP_WARM_URL:-https://dashboard.niltv.com/api/health}"
for _ in 1 2; do
  curl -s -o /dev/null --max-time 15 "$URL" &
done
wait
