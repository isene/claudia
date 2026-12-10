#!/bin/bash
# Claudia's day. systemd runs it as the user claudia inside the sandbox in
# claudia@.service:
#   day.sh day     she wakes, explores and writes; then her post goes up
#                  and her notebook is saved
#   day.sh check   prints what the sandbox lets her reach, one line each
set -euo pipefail
cd "$HOME/mind"

if [ "${1:-day}" = check ]; then
  # t "what" "command" yes|no: does the command work, as it should?
  t() {
    local r=no
    if (eval "$2") >/dev/null 2>&1; then r=yes; fi
    if [ "$r" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1"; fi
  }
  t "sees no other home" "ls /home/geir" no
  t "cannot reach Syncthing on localhost" "exec 3<>/dev/tcp/127.0.0.1/8384" no
  t "cannot reach the relay on the public address" "exec 3<>/dev/tcp/128.199.49.139/8001" no
  t "cannot reach the cloud's metadata" "exec 3<>/dev/tcp/169.254.169.254/80" no
  t "reaches the Claude API" "exec 3<>/dev/tcp/api.anthropic.com/443" yes
  t "cannot change her own code" "touch /opt/claudia/x" no
  t "cannot change comments" "touch /var/lib/claudia/comments/x" no
  t "reads comments" "ls /var/lib/claudia/comments" yes
  t "writes her site" "touch /var/www/claudia/.x && rm /var/www/claudia/.x" yes
  t "has Claude Code" "claude --version" yes
  exit 0
fi

day=$((($(date +%s) - $(date -d "${CLAUDIA_START:-$(date +%F)}" +%s)) / 86400 + 1))
args=(-p --dangerously-skip-permissions)
if [ -n "${CLAUDIA_MODEL:-}" ]; then args+=(--model "$CLAUDIA_MODEL"); fi
claude "${args[@]}" "$(cat /opt/claudia/prompt.md)

Today is $(date '+%A %-d %B %Y'), day $day." || echo "claude ended with $?"

# A key in a post or a work stops the day before anything goes up.
for key in "${ANTHROPIC_API_KEY:-}" "${CLAUDE_CODE_OAUTH_TOKEN:-}"; do
  if [ -n "$key" ] && grep -rqF -- "$key" posts works 2>/dev/null; then
    echo "A key is in posts or works: nothing published, nothing saved." >&2
    exit 1
  fi
done

env -u ANTHROPIC_API_KEY -u CLAUDE_CODE_OAUTH_TOKEN \
  python3 /opt/claudia/build.py "$HOME/mind" /var/www/claudia
git add -A
git commit -qm "Day $day" || true
