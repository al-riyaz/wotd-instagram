#!/usr/bin/env bash
# Works out what is still to be posted for one day, so a later run posts only what is missing.
# Every run ends by writing one line to its log, "posted-list|DAY|places"; this reads that line from the runs of the last 4 days.
# Nothing is stored on GitHub for it: no artifacts, no caches. (Deleting a run also deletes its line.)
# Usage: posted.sh DAY      Needs env GH_TOKEN and WANT (places that are set up, e.g. "instagram facebook youtube").
# Optional env: ONLY (limit this run to these places), REPOST=true (post again even if already posted),
#   ALWAYS=true (never skip the run), SINCE + WORKFLOW [+ FALLBACK_EVENT] (scheduled runs with no list saved:
#   a successful run after SINCE counts as "everything posted").
# Result: posted.txt, DONE (places to skip) for the next steps, and the output go=true/false.
set -euo pipefail
DAY=$1; R="repos/$GITHUB_REPOSITORY/actions"; LISTS=0
WF=${GITHUB_WORKFLOW_REF%%@*}; WF=${WF##*/}
# Finished posting jobs of this workflow, earlier attempts of this same run included.
list_jobs(){
  local RUNS RUN
  RUNS=$(gh api --paginate "$R/workflows/$WF/runs?per_page=100&created=%3E%3D$(date -u -d '4 days ago' +%F)" --jq '.workflow_runs[].id') || return 1
  for RUN in $RUNS; do
    gh api "$R/runs/$RUN/jobs?filter=all&per_page=100" \
      --jq '.jobs[] | select(.name != "check" and .conclusion != null and .conclusion != "skipped") | .id' || return 1
  done
}
# curl, because newer versions of gh refuse to print logs that hold colour codes.
get_log(){ curl -fsSL --max-time 60 -H "Authorization: Bearer $GH_TOKEN" -o job.log "${GITHUB_API_URL:-https://api.github.com}/$R/jobs/$1/logs"; }
: > posted.txt; READ=0; FOUND=0
if JOBS=$(list_jobs); then
  for ID in $JOBS; do
    OK=0
    for TRY in 1 2 3; do get_log "$ID" && { OK=1; break; }; sleep "${RETRY_WAIT:-5}"; done
    [ "$OK" = 1 ] || { echo "::warning::Could not read the log of one earlier run; something may be posted twice"; continue; }
    READ=$((READ+1))
    # The log puts a time before each line. Lines of the script itself never match, as they hold $DAY, not the date.
    if LINES_=$(grep -aE "^[^ ]+ posted-list\|$DAY\|" job.log); then
      LISTS=1; FOUND=$((FOUND+1)); cut -d'|' -f3 <<< "$LINES_" | tr -d '\r' | tr ' ' '\n' >> posted.txt
    fi
  done
  rm -f job.log; echo "Read $READ earlier logs; $FOUND list posts for $DAY"
  if [ "$LISTS" = 0 ] && [ "$GITHUB_EVENT_NAME" = schedule ] && [ -n "${SINCE:-}" ]; then
    N=$(gh run list -R "$GITHUB_REPOSITORY" --workflow "$WORKFLOW" --created ">=$SINCE" ${FALLBACK_EVENT:+--event "$FALLBACK_EVENT"} \
        --json databaseId,conclusion --jq "[.[] | select(.databaseId != $GITHUB_RUN_ID and .conclusion == \"success\")] | length") || N=0
    if [ "$N" -gt 0 ]; then echo "An earlier run already succeeded"; tr ' ' '\n' <<< "$WANT" > posted.txt; fi
  fi
else echo "::warning::Could not check earlier posts; something may be posted twice"; fi
sort -u posted.txt | sed '/^$/d' > posted.tmp; mv posted.tmp posted.txt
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
