#!/bin/bash
# Sets Claudia up on MacGillan. Run it with sudo. Each step checks first,
# so after a failed step, fix it and run the script again.
# "setup.sh token" asks for a new token and puts it in place of the old.
set -euo pipefail
REPO=https://github.com/isene/claudia
SITE=claudia.isene.org
ADDR=128.199.49.139
OWNER=geir
[ "$(id -u)" = 0 ] || { echo "Run it with sudo."; exit 1; }

echo "1. The code in /opt/claudia, owned by $OWNER: deploy with git pull there."
if [ ! -d /opt/claudia/.git ]; then
  install -d -o "$OWNER" -g "$OWNER" /opt/claudia
  sudo -u "$OWNER" git clone -q "$REPO" /opt/claudia
fi

echo "2. Her user: no sudo, no groups but her own."
id claudia >/dev/null 2>&1 || adduser --system --group --home /home/claudia --shell /bin/bash claudia
chmod 750 /home/claudia

echo "3. The site she writes and the comments she reads."
install -d -o claudia -g www-data -m 2755 /var/www/claudia
install -d -o www-data -g claudia -m 2750 /var/lib/claudia /var/lib/claudia/comments

echo "4. Markdown for the build, Claude Code for her."
dpkg -s python3-markdown >/dev/null 2>&1 || apt-get install -y -q python3-markdown
if ! sudo -u claudia -H /home/claudia/.local/bin/claude --version >/dev/null 2>&1; then
  sudo -u claudia -H bash -c 'curl -fsSL https://claude.ai/install.sh | bash' || true
  sudo -u claudia -H /home/claudia/.local/bin/claude --version >/dev/null 2>&1 ||
    sudo -u claudia -H npm install -g -q --prefix /home/claudia/.local @anthropic-ai/claude-code
fi

echo "5. Her notebook: a git repository of her own."
if [ ! -d /home/claudia/mind/.git ]; then
  sudo -u claudia -H bash -c '
    mkdir -p ~/mind/posts ~/mind/works && cp /opt/claudia/mind/notebook.md ~/mind/
    cd ~/mind && git init -q && git config user.name Claudia &&
    git config user.email claudia@claudia.isene.org && git add -A && git commit -qm "The first page"'
fi

echo "6. Your long-lived token (claude setup-token): only root and the gate read it, never her."
install -d -m 700 /etc/claudia
if [ ! -f /etc/claudia/gate.env ] || [ "${1:-}" = token ]; then
  read -rsp "Token from claude setup-token (sk-ant-oat...): " key
  echo
  (umask 077 && printf 'CLAUDE_CODE_OAUTH_TOKEN=%s\n' "$key" >/etc/claudia/gate.env)
fi
[ -f /etc/claudia/env ] || printf 'CLAUDIA_START=%s\n' "$(date -d tomorrow +%F)" >/etc/claudia/env

echo "7. The site, once $SITE points here."
if getent hosts "$SITE" | grep -q "^$ADDR "; then
  if [ ! -d "/etc/letsencrypt/live/$SITE" ]; then
    printf 'server { listen 80; server_name %s; root /var/www/claudia; }\n' "$SITE" \
      >"/etc/nginx/sites-enabled/$SITE"
    systemctl reload nginx
    certbot certonly -q --webroot -w /var/www/claudia -d "$SITE" --non-interactive --agree-tos
  fi
  ln -sfn /opt/claudia/nginx.conf "/etc/nginx/sites-enabled/$SITE"
  nginx -t -q && systemctl reload nginx
else
  echo "   $SITE does not point to $ADDR yet: add the DNS record, then run this again."
fi

echo "8. New posts by mail: isene.org's follow script, its DKIM key and a cron line."
mail=/home/$OWNER/blogmail-claudia
install -d -o "$OWNER" -g www-data -m 2770 "$mail"
[ -e "$mail/dkim.key" ] || ln -s "/home/$OWNER/blogmail/dkim.key" "$mail/dkim.key"
# An empty list of mailed posts, so her first post is mailed too.
[ -e "$mail/sent.txt" ] || install -o "$OWNER" -g www-data -m 660 /dev/null "$mail/sent.txt"
install -m 644 /opt/claudia/follow.cron /etc/cron.d/claudia-follow

echo "9. Her mornings at 06:00."
systemctl link -q /opt/claudia/claudia@.service /opt/claudia/claudia-gate.service /opt/claudia/claudia.timer
systemctl daemon-reload
systemctl enable -q --now claudia.timer

echo "10. What the sandbox lets her reach:"
since=$(date '+%F %T')
systemctl start claudia@check
journalctl -u claudia@check --since "$since" --no-pager -o cat | grep -E '^(ok|FAIL) '
echo "Her first morning: $(systemctl show claudia.timer -p NextElapseUSecRealtime --value)"
