#!/usr/bin/env bash
# Deploy FirstPR for free on one Ubuntu server (an Oracle Cloud Always Free VM, or any VPS).
#
# On the server, as the default user (ubuntu):
#
#   curl -fsSL https://raw.githubusercontent.com/MuskanScripts/IssueRadar/main/scripts/deploy-free.sh -o deploy-free.sh
#   bash deploy-free.sh
#
# First run: installs Docker, opens ports 80 and 443, clones the repo, asks for your domain and
# GitHub App values, makes every other secret itself, starts everything and schedules a daily
# backup. Later runs: pull the newest code and restart (your settings are kept).
# Full guide: docs/deploy-free.md.
set -euo pipefail

REPO_URL="${REPO_URL:-https://github.com/MuskanScripts/IssueRadar.git}"
DIR="${DIR:-$HOME/IssueRadar}"
ENV_FILE="$DIR/infra/compose/.env"
COMPOSE="docker compose -f infra/compose/compose.prod.yaml --env-file infra/compose/.env"

say() { printf '\n\033[1;35m==> %s\033[0m\n' "$*"; }
ask() { # ask VAR "question" [secret]
  local __v
  if [ "${3:-}" = secret ]; then read -rsp "$2: " __v; echo; else read -rp "$2: " __v; fi
  printf -v "$1" '%s' "$__v"
}
rand() { openssl rand -hex "$(( ${1:-40} / 2 ))"; }

# 1. Docker, git and a firewall that survives reboots.
if ! command -v docker >/dev/null 2>&1; then
  say "Installing Docker"
  sudo apt-get update -y
  sudo apt-get install -y ca-certificates curl git openssl
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
DOCKER="docker"
docker info >/dev/null 2>&1 || DOCKER="sudo docker"
COMPOSE="${COMPOSE/docker/$DOCKER}"

# Small servers (AWS t3.small / t4g.small have 2 GB) need swap to build the website.
if [ "$(awk '/MemTotal/{print $2}' /proc/meminfo)" -lt 4000000 ] && ! swapon --show | grep -q .; then
  say "Adding 4 GB of swap (this server has under 4 GB of memory)"
  sudo fallocate -l 4G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile >/dev/null
  sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

# 2. Oracle's Ubuntu images block everything but SSH in iptables; open 80 and 443.
if ! sudo iptables -C INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT 2>/dev/null; then
  say "Opening ports 80 and 443"
  sudo iptables -I INPUT 1 -p tcp -m multiport --dports 80,443 -j ACCEPT
  sudo iptables -I INPUT 1 -p udp --dport 443 -j ACCEPT
  sudo DEBIAN_FRONTEND=noninteractive apt-get install -y iptables-persistent
  sudo netfilter-persistent save
fi

# 3. The code.
if [ -d "$DIR/.git" ]; then
  say "Updating the code"
  git -C "$DIR" pull --ff-only
else
  say "Downloading the code"
  git clone "$REPO_URL" "$DIR"
fi
cd "$DIR"

# 4. Settings, asked once. Secrets you don't have to choose are generated.
if [ ! -f "$ENV_FILE" ]; then
  say "Settings (asked once; saved in infra/compose/.env, readable only by you)"
  echo "Your domain, without https:// (a free one from duckdns.org works, e.g. firstpr.duckdns.org)."
  ask DOMAIN "Domain"
  echo
  echo "Create the GitHub App now if you haven't (docs/deploy.md, section 1) with these URLs:"
  echo "  Homepage URL  https://$DOMAIN"
  echo "  Callback URL  https://$DOMAIN/api/v1/auth/github/callback"
  echo "  Setup URL     https://$DOMAIN/api/v1/github/installed   (tick Redirect on update)"
  echo "  Webhook URL   https://$DOMAIN/api/v1/webhooks/github"
  WEBHOOK_SECRET="$(rand 40)"
  echo "  Webhook secret (paste this into the app):  $WEBHOOK_SECRET"
  echo
  ask APP_ID "GitHub App ID (a number, on the app's page)"
  ask APP_SLUG "GitHub App URL name (github.com/apps/<this part>)"
  ask CLIENT_ID "GitHub App client ID"
  ask CLIENT_SECRET "GitHub App client secret" secret
  echo "Copy the app's private key (.pem) to this server first, e.g. with scp."
  ask KEY_PATH "Path to the private key file on this server"
  while [ ! -f "$KEY_PATH" ]; do ask KEY_PATH "Not found. Path to the .pem file"; done
  ask ADMIN "Your GitHub login (for /admin)"
  ask INVITE "Invite-only for now? Only you and the logins you list can sign in (y/n)"

  PRIVATE_KEY="$(awk '{printf "%s\\n", $0}' "$KEY_PATH")"
  INVITE_ONLY=false
  case "$INVITE" in [yY]*) INVITE_ONLY=true ;; esac
  # A Fernet key: 32 random bytes, URL-safe base64.
  TOKEN_KEYS="$(openssl rand -base64 32 | tr '+/' '-_')"

  umask 077
  cat > "$ENV_FILE" <<EOF
# Made by scripts/deploy-free.sh. Keep this file private; back it up somewhere safe.
DOMAIN=$DOMAIN
POSTGRES_PASSWORD=$(rand 32)
ENVIRONMENT=production

FIRSTPR_GITHUB_CLIENT_ID=$CLIENT_ID
FIRSTPR_GITHUB_CLIENT_SECRET=$CLIENT_SECRET
FIRSTPR_TOKEN_KEYS=$TOKEN_KEYS
FIRSTPR_GITHUB_APP_ID=$APP_ID
FIRSTPR_GITHUB_APP_PRIVATE_KEY="$PRIVATE_KEY"
FIRSTPR_GITHUB_APP_SLUG=$APP_SLUG
FIRSTPR_GITHUB_WEBHOOK_SECRET=$WEBHOOK_SECRET
FIRSTPR_ADMIN_LOGINS=$ADMIN
FIRSTPR_INVITE_ONLY=$INVITE_ONLY
FIRSTPR_INVITE_LOGINS=$ADMIN
FIRSTPR_METRICS_TOKEN=$(rand 40)

# Optional, empty means off: email (Resend), analytics (PostHog), error reports (Sentry).
FIRSTPR_RESEND_API_KEY=
FIRSTPR_EMAIL_FROM=
FIRSTPR_POSTHOG_KEY=
FIRSTPR_SENTRY_DSN=
FIRSTPR_PRACTICE_REPO=
FIRSTPR_WAITLIST_URL=
FEEDBACK_URL=

FIRSTPR_TRENDING_CATALOGUE_PER_DAY=5
FIRSTPR_TRENDING_CATALOGUE_CAP=50
EOF
  umask 022
  echo "Saved $ENV_FILE"
fi
DOMAIN="$(grep -E '^DOMAIN=' "$ENV_FILE" | cut -d= -f2-)"

# 5. Check the domain points here before Caddy asks for a certificate.
MY_IP="$(curl -fsS4 https://api.ipify.org || true)"
DNS_IP="$(getent ahostsv4 "$DOMAIN" | awk 'NR==1{print $1}' || true)"
if [ -n "$MY_IP" ] && [ "$MY_IP" != "$DNS_IP" ]; then
  echo
  echo "Warning: $DOMAIN points to '${DNS_IP:-nothing}', but this server is $MY_IP."
  echo "Point it here first (on duckdns.org, set the IP to $MY_IP), or HTTPS will not work."
  ask GO "Continue anyway? (y/n)"
  case "$GO" in [yY]*) ;; *) exit 1 ;; esac
fi

# 6. Build and start. The API applies database migrations as it starts.
say "Building and starting (the first build takes 10-20 minutes)"
$COMPOSE up -d --build --remove-orphans
$DOCKER image prune -f >/dev/null

# 7. A daily backup at 03:30, keeping 14 days, in ~/IssueRadar/backups.
CRON="30 3 * * * cd $DIR && COMPOSE='$COMPOSE' sh scripts/backup.sh >> backups/backup.log 2>&1"
mkdir -p "$DIR/backups"
( crontab -l 2>/dev/null | grep -v 'scripts/backup.sh' || true; echo "$CRON" ) | crontab -

say "Done"
$COMPOSE ps
echo
echo "Open https://$DOMAIN (the certificate can take a minute on the first start)."
echo "Logs:    cd $DIR && $COMPOSE logs -f"
echo "Update:  bash ~/deploy-free.sh"
echo "Copy the backups folder and infra/compose/.env off this server now and then."
