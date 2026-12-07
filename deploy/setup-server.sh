#!/usr/bin/env bash
# One-time setup of CareerPilot on a fresh Ubuntu server (22.04/24.04, x86 or ARM).
#   bash <(curl -fsSL https://raw.githubusercontent.com/vedantdubey2407/careerpilot-ai/main/deploy/setup-server.sh)
# Installs Docker, clones the repo, writes .env.production with secrets generated here, opens ports 80/443,
# and starts docker-compose.prod.yml. Safe to re-run: an existing .env.production is kept.
set -euo pipefail

REPO="https://github.com/vedantdubey2407/careerpilot-ai.git"
DIR="$HOME/careerpilot-ai"

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

if ! command -v docker >/dev/null 2>&1; then
  say "Installing Docker"
  curl -fsSL https://get.docker.com | sudo sh
  sudo usermod -aG docker "$USER"
fi
DOCKER="sudo docker"

if ! command -v git >/dev/null 2>&1; then sudo apt-get update -qq && sudo apt-get install -y -qq git; fi
if [ -d "$DIR/.git" ]; then git -C "$DIR" pull -q; else git clone -q "$REPO" "$DIR"; fi
cd "$DIR"

# Small machines: add swap so image builds don't run out of memory.
if [ "$(free -m | awk '/^Mem:/{print $2}')" -lt 4000 ] && ! swapon --show | grep -q .; then
  say "Adding 4 GB swap"
  sudo fallocate -l 4G /swapfile && sudo chmod 600 /swapfile && sudo mkswap -q /swapfile && sudo swapon /swapfile
  echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi

# Some cloud images (Oracle's Ubuntu) block incoming traffic with iptables rules besides the cloud firewall.
if sudo iptables -S INPUT 2>/dev/null | grep -q -- "-j REJECT"; then
  say "Opening ports 80 and 443 in the server firewall"
  for port in 80 443; do
    sudo iptables -C INPUT -p tcp --dport "$port" -j ACCEPT 2>/dev/null ||
      sudo iptables -I INPUT 5 -p tcp --dport "$port" -j ACCEPT
  done
  sudo iptables -C INPUT -p udp --dport 443 -j ACCEPT 2>/dev/null || sudo iptables -I INPUT 5 -p udp --dport 443 -j ACCEPT
  if command -v netfilter-persistent >/dev/null 2>&1; then sudo netfilter-persistent save >/dev/null; fi
fi

if [ ! -f .env.production ]; then
  say "Creating .env.production"
  ip="$(curl -fsS https://api.ipify.org)"
  default_domain="${ip}.sslip.io"
  read -rp "Domain [${default_domain}] (press Enter for a free address that points at this server): " domain
  domain="${domain:-$default_domain}"
  read -rp "Admin email (the account you'll register with): " admin
  read -rsp "OpenRouter API key (input hidden; Enter to skip): " llm_key; echo
  read -rp "LLM model [nvidia/nemotron-3-ultra-550b-a55b:free]: " model
  model="${model:-nvidia/nemotron-3-ultra-550b-a55b:free}"
  secret() { openssl rand -base64 48 | tr -d '/+=\n' | cut -c1-60; }

  cp .env.production.example .env.production
  chmod 600 .env.production
  set_var() { # replace KEY=... (and any inline comment) with KEY=value
    local key="$1" value="$2"
    value="${value//\\/\\\\}"; value="${value//&/\\&}"; value="${value//|/\\|}"
    sed -i "s|^${key}=.*|${key}=${value}|" .env.production
  }
  set_var DOMAIN "$domain"
  set_var FRONTEND_URL "https://$domain"
  set_var CORS_ORIGINS "https://$domain"
  for k in SECRET_KEY JWT_SECRET_KEY POSTGRES_PASSWORD REDIS_PASSWORD; do set_var "$k" "$(secret)"; done
  set_var ADMIN_EMAILS "$admin"
  set_var OPENROUTER_API_KEY "$llm_key"
  set_var LLM_MODEL "$model"
  set_var REMOTIVE_ENABLED true
  set_var ARBEITNOW_ENABLED true
  set_var GREENHOUSE_BOARDS "groww,rubrik,databricks,stripe,gitlab,anthropic,airbnb,coinbase"
  set_var LEVER_COMPANIES "cred,meesho,zeta,paytm"
  # Drop the remaining inline comments so no value carries trailing text.
  sed -i -E 's/^([A-Z_]+=)[[:space:]]+#.*$/\1/; s/^([A-Z_]+=[^#[:space:]]*)[[:space:]]+#.*$/\1/' .env.production
else
  say "Keeping the existing .env.production"
fi

say "Building and starting (first build takes several minutes)"
$DOCKER compose -f docker-compose.prod.yml --env-file .env.production up -d --build

domain="$(grep '^DOMAIN=' .env.production | cut -d= -f2)"
say "Done. Open https://${domain}"
echo "The worker is loading job postings now. Follow it with:"
echo "  cd $DIR && sudo docker compose -f docker-compose.prod.yml --env-file .env.production logs -f worker"
