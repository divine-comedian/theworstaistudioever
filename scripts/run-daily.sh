#!/usr/bin/env bash
# Daily cron entrypoint for theworstaistudioever.
# - Single-instance lock
# - Pulls latest
# - Runs the generator selected in pipelines/engine (Codex by default)
# - Regenerates machine fixtures (sitemap.xml, robots.txt, llms.txt, feed.json, latest.json) via build-seo.sh
# - Wrapper does git (agent never has push perms)
# - Notifies success/failure to Telegram (reuses aurevon-outreach bot creds)
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$REPO_ROOT"

# --- PATH hardening -------------------------------------------------------
# cron runs this job with a bare PATH (/usr/bin:/bin). The claude CLI lives in
# ~/.local/bin, and the crontab's only PATH= line is tagged for another project
# and sits *below* this entry, so it never applied here — which silently broke
# every run from 2026-08-09 to 2026-08-27. Resolve our own tools instead of
# depending on crontab line ordering.
export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"

PUBLISH_EXISTING=""
NO_NOTIFY=0
PREFLIGHT=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --preflight) PREFLIGHT=1; shift ;;
    --no-notify) NO_NOTIFY=1; shift ;;
    --publish-existing)
      [[ $# -ge 2 && "$2" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]] || { echo "--publish-existing requires an entry slug" >&2; exit 2; }
      PUBLISH_EXISTING="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

# Load .env before choosing the engine, including during dependency preflight.
if [[ -f .env ]]; then
  set -a
  # shellcheck disable=SC1091
  source .env
  set +a
fi
PIPELINE_ENGINE="${PIPELINE_ENGINE:-$(cat pipelines/engine)}"
case "$PIPELINE_ENGINE" in
  codex|claude) ;;
  *) echo "unsupported pipeline engine: $PIPELINE_ENGINE" >&2; exit 2 ;;
esac
REQUIRED_BINS=("$PIPELINE_ENGINE" git jq curl flock comm python3)
[[ "$PIPELINE_ENGINE" != "codex" ]] || REQUIRED_BINS+=(node diff)

check_deps() { # prints "<bin> -> <path|MISSING>" per dep; returns 1 if any missing
  local b p missing=0
  for b in "${REQUIRED_BINS[@]}"; do
    if p="$(command -v "$b" 2>/dev/null)"; then
      echo "  $b -> $p"
    else
      echo "  $b -> MISSING"
      missing=1
    fi
  done
  return "$missing"
}

# Dependency-only smoke check: no lock, no log file, no notifications.
if [[ "$PREFLIGHT" == "1" ]]; then
  echo "preflight: PATH=$PATH"
  if check_deps; then
    python3 scripts/run-pipeline-agent.py --engine "$PIPELINE_ENGINE" --workspace "$REPO_ROOT" --preflight || exit 1
    echo "preflight: OK"
    exit 0
  fi
  echo "preflight: FAILED — missing dependencies"
  exit 1
fi

# Telegram notifications reuse the aurevon-outreach bot token + chat id.
# Creds are read at runtime from that project's .env (never committed in this
# public repo); this repo's own .env may override them if set.
AUREVON_ENV="${AUREVON_ENV:-$HOME/github/aurevon-outreach/.env}"
_read_env_var() { # _read_env_var KEY FILE -> value with surrounding quotes stripped
  local key="$1" file="$2" val
  [[ -f "$file" ]] || return 0
  val="$(grep -E "^${key}=" "$file" 2>/dev/null | head -1 | cut -d= -f2- || true)"
  val="${val%\"}"; val="${val#\"}"; val="${val%\'}"; val="${val#\'}"
  printf '%s' "$val"
}
TELEGRAM_BOT_TOKEN="${TELEGRAM_BOT_TOKEN:-$(_read_env_var TELEGRAM_BOT_TOKEN "$AUREVON_ENV")}"
TELEGRAM_USER_ID="${TELEGRAM_USER_ID:-$(_read_env_var TELEGRAM_USER_ID "$AUREVON_ENV")}"

DATE_UTC="$(date -u +%F)"
LOG="state/runs/${DATE_UTC}.log"
mkdir -p "$(dirname "$LOG")"

# Single-instance lock — if another invocation is running, exit cleanly
exec 9>".run.lock"
if ! flock -n 9; then
  echo "[$(date -u)] another run in progress — exiting" >> "$LOG"
  exit 0
fi

log() { echo "[$(date -u +%FT%TZ)] $*" | tee -a "$LOG"; }

_html_escape() { local s="$1"; s="${s//&/&amp;}"; s="${s//</\&lt;}"; s="${s//>/\&gt;}"; printf '%s' "$s"; }

tg_send() { # tg_send <html-message>
  [[ "$NO_NOTIFY" == "1" ]] && return 0
  if [[ -z "${TELEGRAM_BOT_TOKEN:-}" || -z "${TELEGRAM_USER_ID:-}" ]]; then
    log "telegram creds missing — skipping notification"
    return 0
  fi
  curl -fsSL --connect-timeout 5 --max-time 20 -X POST \
    "https://api.telegram.org/bot${TELEGRAM_BOT_TOKEN}/sendMessage" \
    -H "Content-Type: application/json" \
    --data "$(jq -n --arg chat "$TELEGRAM_USER_ID" --arg text "$1" \
              '{chat_id:$chat, text:$text, parse_mode:"HTML"}')" \
    >/dev/null 2>&1 || log "telegram send failed"
}

notify_fail() {
  tg_send "❌ <b>theworstaistudioever</b> daily run failed
$(_html_escape "$1")
See ${LOG}"
}

notify_pushed() { # notify_pushed <tagline> <product_name> <url>
  tg_send "✅ <b>theworstaistudioever</b> pushed a new startup to GitHub
<b>$(_html_escape "$1")</b> — $(_html_escape "$2")
Entry URL after deployment: <a href=\"$3\">$3</a>
<a href=\"https://github.com/divine-comedian/theworstaistudioever/actions/workflows/pages.yml\">GitHub Pages deployment status</a>"
}

log "=== daily run start ==="

# Fail loudly on a missing binary rather than emitting a bare
# "command not found" 80 lines later.
if ! DEPS="$(check_deps)"; then
  log "RUN FAILED: missing dependencies"
  log "$DEPS"
  notify_fail "missing dependencies on PATH:
$DEPS"
  exit 1
fi

# A failed sync must stop before generation or publication on a stale catalogue.
trap 'status=$?; log "RUN FAILED at wrapper line $LINENO (exit $status)"; notify_fail "Wrapper failed at line $LINENO (exit $status)"; exit "$status"' ERR
if ! git pull --ff-only >> "$LOG" 2>&1; then
  log "RUN FAILED: git pull failed; catalogue could not be synchronized"
  notify_fail "git pull failed before generation"
  exit 1
fi

push_entry() {
  local attempt
  for attempt in 1 2 3; do
    if git push >> "$LOG" 2>&1; then
      log "pushed"
      return 0
    fi
    if [[ "$attempt" != 3 ]]; then
      log "push attempt $attempt failed; retrying"
      sleep $((attempt * 5))
    fi
  done
  log "RUN FAILED: push failed after 3 attempts"
  notify_fail "git push failed after 3 attempts"
  exit 1
}

finish_publish() {
  local TAGLINE PRODUCT_NAME DOMAIN PAGE_URL
  TAGLINE=$(jq -r '.tagline' "site/entries/$NEW_SLUG/concept.json")
  PRODUCT_NAME=$(jq -r '.product_name // .company // .tagline' "site/entries/$NEW_SLUG/concept.json")
  DOMAIN=$(cat site/CNAME 2>/dev/null || echo "theworstaistudioever.com")
  PAGE_URL="https://${DOMAIN}/entries/${NEW_SLUG}/"

  notify_pushed "$TAGLINE" "$PRODUCT_NAME" "$PAGE_URL"
  log "=== daily run complete: pushed $TAGLINE for Pages deployment → $PAGE_URL ==="
}

if [[ -z "$PUBLISH_EXISTING" ]]; then
  today_slug=$(jq -er --arg date "$DATE_UTC" '
    [.[] | select(.date == $date) | .slug] | unique |
    if length == 0 then "" elif length == 1 then .[0]
    else error("multiple entries for today in history") end' state/history.json)
  if [[ -n "$today_slug" ]]; then
    [[ "$today_slug" =~ ^[a-z0-9]+(-[a-z0-9]+)*$ ]]
    concept="site/entries/$today_slug/concept.json"
    jq -e --arg date "$DATE_UTC" --arg slug "$today_slug" '.date == $date and .slug == $slug' "$concept" >/dev/null
    if git cat-file -e "@{upstream}:$concept" 2>/dev/null; then
      log "today's entry is already on the upstream branch: $today_slug"
      exit 0
    fi
    if git cat-file -e "HEAD:$concept" 2>/dev/null; then
      # A previous push failed after the wrapper committed this entry.
      [[ "$(git rev-list --count '@{upstream}..HEAD')" == 1 ]]
      [[ "$(git log -1 --format=%s)" == "feat: $(jq -r '.tagline' "$concept")" ]]
      log "retrying push of today's committed entry: $today_slug"
      push_entry
      NEW_SLUG="$today_slug"
      finish_publish
      exit 0
    else
      # A prior attempt stopped after the local build. Verify it before publishing.
      PUBLISH_EXISTING="$today_slug"
    fi
  fi
fi

# Snapshot the entries directory before the run, so we know which slug got created
if [[ -z "$PUBLISH_EXISTING" ]]; then
  BEFORE_ENTRIES=$(ls site/entries 2>/dev/null | sort || true)

  # Run the agent
  log "invoking $PIPELINE_ENGINE generator"
  if ! python3 scripts/run-pipeline-agent.py --engine "$PIPELINE_ENGINE" --workspace "$REPO_ROOT" >> "$LOG" 2>&1; then
    log "RUN FAILED: $PIPELINE_ENGINE generator exited non-zero"
    notify_fail "$PIPELINE_ENGINE generator exited non-zero"
    exit 1
  fi

  # RUN_COMPLETE sentinel is informational only — the authoritative signals are
  # "new slug appeared in site/entries/" + "validate-entry.sh passed" (checked below).
  if ! grep -q "^RUN_COMPLETE:" "$LOG"; then
    log "WARN: agent did not print RUN_COMPLETE marker — falling through to slug+validate checks"
  fi

  # Figure out which slug got created
  AFTER_ENTRIES=$(ls site/entries 2>/dev/null | sort || true)
  NEW_ENTRIES=$(comm -13 <(printf '%s\n' "$BEFORE_ENTRIES") <(printf '%s\n' "$AFTER_ENTRIES"))
  if [[ "$NEW_ENTRIES" == *$'\n'* ]]; then
    log "RUN FAILED: generator created multiple entries"
    notify_fail "generator created multiple entries"
    exit 1
  fi
  NEW_SLUG="$NEW_ENTRIES"
else
  NEW_SLUG="$PUBLISH_EXISTING"
  if ! jq -e --arg slug "$NEW_SLUG" '.slug == $slug' "site/entries/$NEW_SLUG/concept.json" >/dev/null; then
    log "RUN FAILED: existing entry is missing or has the wrong slug: $NEW_SLUG"
    exit 1
  fi
  log "publishing validated existing entry: $NEW_SLUG (generation skipped)"
  if [[ "$PIPELINE_ENGINE" == "codex" ]]; then
    if ! python3 scripts/run-pipeline-agent.py --engine codex --workspace "$REPO_ROOT" --qa-existing "$NEW_SLUG" >> "$LOG" 2>&1; then
      log "RUN FAILED: QA rejected existing entry: $NEW_SLUG"
      notify_fail "QA rejected existing entry: $NEW_SLUG"
      exit 1
    fi
  fi
fi

if [[ -z "$NEW_SLUG" ]]; then
  log "RUN FAILED: no new entry directory created"
  notify_fail "no new entry produced"
  exit 1
fi

log "new entry: $NEW_SLUG"

# Finalize static sharing tags even if the agent skipped the metadata checkpoint.
if ! python3 scripts/build-entry-metadata.py site "$NEW_SLUG" >> "$LOG" 2>&1; then
  log "RUN FAILED: entry metadata generation rejected $NEW_SLUG"
  notify_fail "sharing metadata generation failed for $NEW_SLUG"
  exit 1
fi

# Validate the new entry
if ! ./scripts/validate-entry.sh site "$NEW_SLUG" >> "$LOG" 2>&1; then
  log "RUN FAILED: validate-entry rejected $NEW_SLUG"
  notify_fail "validation failed for $NEW_SLUG"
  exit 1
fi

# Regenerate machine fixtures (sitemap.xml, robots.txt, llms.txt, feed.json,
# latest.json) from all entries. Wrapper-side + deterministic, so it never
# depends on the agent remembering to.
if ! ./scripts/build-seo.sh site >> "$LOG" 2>&1; then
  log "RUN FAILED: build-seo rejected the site"
  notify_fail "SEO fixture generation failed"
  exit 1
fi

# Commit + push (wrapper, not agent)
TAGLINE=$(jq -r '.tagline' "site/entries/$NEW_SLUG/concept.json")
log "committing: $TAGLINE"

publish_paths=("site/entries/$NEW_SLUG" site/index.html state/history.json
               site/sitemap.xml site/robots.txt site/llms.txt site/feed.json site/latest.json "$LOG")
if [[ -f "state/runs/${DATE_UTC}.imagegen" ]]; then
  publish_paths+=("state/runs/${DATE_UTC}.imagegen")
fi
git add -- "${publish_paths[@]}" >> "$LOG" 2>&1

# If nothing actually changed in tracked files, log + bail
if git diff --cached --quiet -- "${publish_paths[@]}"; then
  log "nothing staged — exiting cleanly"
  exit 0
fi

git commit -m "feat: ${TAGLINE}" --only -- "${publish_paths[@]}" >> "$LOG" 2>&1

push_entry
finish_publish
