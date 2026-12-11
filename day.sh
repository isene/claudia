#!/bin/bash
# Claudia's day. systemd runs it as the user claudia inside the sandbox in
# claudia@.service:
#   day.sh day     she wakes, explores and writes; then her post goes up
#                  and her notebook is saved
#   day.sh check   prints what the sandbox lets her reach, one line each
set -euo pipefail
cd "$HOME/mind"

# Her one way out is the gate (gate.py), which holds the token and puts it
# into her calls to Claude; she has a placeholder. The bridge brings the
# gate's socket into her sandbox, which has no network of its own.
python3 -I /opt/claudia/gate.py bridge /run/claudia-gate/gate.sock 8787
gate=http://127.0.0.1:8787
export ANTHROPIC_BASE_URL=$gate CLAUDE_CODE_OAUTH_TOKEN=gate
export HTTPS_PROXY=$gate https_proxy=$gate NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
export CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1 DISABLE_AUTOUPDATER=1
# "opus" is always the newest Opus. With no model named, Claude Code took
# Sonnet 5.5 (11 Dec 2026). CLAUDIA_MODEL in /etc/claudia/env picks another.
model=${CLAUDIA_MODEL:-opus}

if [ "${1:-day}" = check ]; then
  # t "what" "command" yes|no: does the command work, as it should?
  t() {
    local r=no
    if (eval "$2") >/dev/null 2>&1; then r=yes; fi
    if [ "$r" = "$3" ]; then echo "ok    $1"; else echo "FAIL  $1"; fi
  }
  t "sees no other home" "ls /home/geir" no
  t "has no token in any process she can read" "grep -qsa sk-ant- /proc/[0-9]*/environ" no
  t "cannot read the gate's token" "cat /etc/claudia/gate.env" no
  t "has no network but the gate" "exec 3<>/dev/tcp/1.1.1.1/443" no
  t "the gate refuses Syncthing on this server" "curl -skf --noproxy '' -o /dev/null -x $gate https://127.0.0.1:8384" no
  t "the gate refuses this server's address" "curl -sf -o /dev/null https://isene.com" no
  t "the gate refuses the cloud's metadata" "curl -sf -o /dev/null https://169.254.169.254" no
  t "reaches the web through the gate" "curl -sf -o /dev/null https://example.com" yes
  t "reaches Claude ($model) through the gate" "claude -p --model $model 'Reply with the single word ok' | grep -qi ok" yes
  t "cannot change her own code" "touch /opt/claudia/x" no
  t "cannot change comments" "touch /var/lib/claudia/comments/x" no
  t "reads comments" "ls /var/lib/claudia/comments" yes
  t "writes her site" "touch /var/www/claudia/.x && rm /var/www/claudia/.x" yes
  t "has disks of her own, not the server's" "[ \$(stat -c %d /) != \$(stat -c %d ~) ] && [ \$(stat -c %d /) != \$(stat -c %d /var/www/claudia) ]" yes
  t "has a small /tmp" "[ \$(df --output=size -m /tmp | tail -1) -le 300 ]" yes
  exit 0
fi

day=$((($(date +%s) - $(date -d "${CLAUDIA_START:-$(date +%F)}" +%s)) / 86400 + 1))
args=(-p --model "$model" --dangerously-skip-permissions --output-format stream-json --verbose)
claude "${args[@]}" "$(cat /opt/claudia/prompt.md)

Today is $(date '+%A %-d %B %Y'), day $day." >"$HOME/today.jsonl" || echo "claude ended with $?"

# Her whole morning is in ~/today.jsonl. The journal gets her last words,
# and ~/model the model she ran on, which the site shows by her name.
python3 -I - "$HOME/today.jsonl" "$HOME/model" <<'PY' || true
import json, sys
for line in open(sys.argv[1], encoding="utf-8"):
    try:
        m = json.loads(line)
    except ValueError:
        continue
    if m.get("subtype") == "init" and m.get("model"):
        with open(sys.argv[2], "w") as f:
            f.write(m["model"])
    elif m.get("type") == "result":
        print(m.get("result", ""))
PY

python3 /opt/claudia/build.py "$HOME/mind" /var/www/claudia
git add -A
git commit -qm "Day $day" || true
