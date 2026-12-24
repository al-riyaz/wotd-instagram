#!/usr/bin/env bash
# Works out what is still to be posted for one day, so a later run posts only what is missing.
# Every run saves a small list ("posted-DAY" artifact) of the places it posted to; this reads those lists.
# Usage: posted.sh DAY      Needs env GH_TOKEN and WANT (places that are set up, e.g. "instagram facebook youtube").
# Optional env: ONLY (limit this run to these places), REPOST=true (post again even if already posted),
#   ALWAYS=true (never skip the run), SINCE + WORKFLOW [+ FALLBACK_EVENT] (scheduled runs with no list saved:
#   a successful run after SINCE counts as "everything posted").
# Result: posted.txt, DONE (places to skip) for the next steps, and the output go=true/false.
set -euo pipefail
DAY=$1; R="repos/$GITHUB_REPOSITORY/actions/artifacts"; LISTS=0
: > posted.txt
if IDS=$(gh api "$R?name=posted-$DAY&per_page=100" --jq '.artifacts[] | select(.expired | not) | .id'); then
  for ID in $IDS; do
    if gh api "$R/$ID/zip" > posted.zip && unzip -p posted.zip posted.txt >> posted.txt; then LISTS=1
    else echo "::warning::Could not read one list of earlier posts; something may be posted twice"; fi
  done
  if [ "$LISTS" = 0 ] && [ -z "$IDS" ] && [ "$GITHUB_EVENT_NAME" = schedule ] && [ -n "${SINCE:-}" ]; then
    N=$(gh run list -R "$GITHUB_REPOSITORY" --workflow "$WORKFLOW" --created ">=$SINCE" ${FALLBACK_EVENT:+--event "$FALLBACK_EVENT"} \
        --json databaseId,conclusion --jq "[.[] | select(.databaseId != $GITHUB_RUN_ID and .conclusion == \"success\")] | length") || N=0
    if [ "$N" -gt 0 ]; then echo "An earlier run already succeeded"; tr ' ' '\n' <<< "$WANT" > posted.txt; fi
  fi
else echo "::warning::Could not check earlier posts; something may be posted twice"; fi
sort -u posted.txt | sed '/^$/d' > posted.tmp; mv posted.tmp posted.txt; rm -f posted.zip
has(){ [[ " $1 " == *" $2 "* ]]; }
POSTED=$(xargs < posted.txt); ONLY=$(tr ',' ' ' <<< "${ONLY:-}" | tr 'A-Z' 'a-z' | xargs); DONE=""; LEFT=""
for P in $ONLY; do has "$WANT" "$P" || { echo "::error::'$P' is not one of: $WANT"; exit 1; }; done
for P in $WANT; do
  if { [ -n "$ONLY" ] && ! has "$ONLY" "$P"; } || { [ "${REPOST:-}" != true ] && has "$POSTED" "$P"; }; then DONE="$DONE $P"; else LEFT="$LEFT $P"; fi
done
echo "Day $DAY. Already posted: ${POSTED:-nothing}. To post now:${LEFT:- nothing}"
GO=true; if [ -z "$LEFT" ] && [ "${ALWAYS:-}" != true ]; then GO=false; echo "::notice::Nothing left to post for $DAY."; fi
echo "DONE=$(xargs <<< "$DONE")" >> "$GITHUB_ENV"
echo "go=$GO" >> "$GITHUB_OUTPUT"
