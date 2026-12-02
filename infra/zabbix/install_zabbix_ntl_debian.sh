#!/usr/bin/env bash
# =============================================================================
# Installation automatisée clé en main — Zabbix 8.0 LTS + NTL-SysToolbox
# Cible : Debian 12 (Bookworm) / Debian 13 (Trixie) / Ubuntu 24.04 LTS
# Projet : MSPR E6.1 — NordTransit Logistics (SUPER-01)
#
# Usage en 1 commande sur la VM Debian (en root) :
#   curl -fsSL https://raw.githubusercontent.com/Bingo-fr/MSPR/feat/zabbix-ntl-supervision/infra/zabbix/install_zabbix_ntl_debian.sh | bash
# =============================================================================
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

ZBX_HTTP_PORT="${ZBX_HTTP_PORT:-80}"
ZBX_TIMEZONE="${ZBX_TIMEZONE:-Europe/Paris}"
NTL_INSTALL_DIR="${NTL_INSTALL_DIR:-/opt/ntl-systoolbox}"
NTL_GIT_REPO="${NTL_GIT_REPO:-https://github.com/Bingo-fr/MSPR.git}"
NTL_GIT_BRANCH="${NTL_GIT_BRANCH:-feat/zabbix-ntl-supervision}"
CRED_FILE="/root/.ntl_zabbix_credentials.txt"

if [[ $EUID -ne 0 ]]; then
  echo "[ERREUR] Ce script doit être exécuté en tant que root (sudo -i)." >&2
  exit 1
fi

source /etc/os-release
OS_ID="${ID:-debian}"
OS_VER="${VERSION_ID:-12}"
OS_CODENAME="${VERSION_CODENAME:-bookworm}"

echo "======================================================================"
echo " Installation Zabbix 8.0 LTS — Supervision NTL (MSPR E6.1)"
echo " Système détecté : ${PRETTY_NAME:-$OS_ID $OS_VER}"
echo "======================================================================"

# -----------------------------------------------------------------------------
# 1. Réparation propre des dépôts APT Debian (si install ISO avec CD-ROM seul)
# -----------------------------------------------------------------------------
if [[ "$OS_ID" == "debian" ]]; then
  echo "[1/8] Vérification et complétion des dépôts APT Debian (${OS_CODENAME})..."
  sed -i 's/^\s*deb\s\+cdrom:/# deb cdrom:/g' /etc/apt/sources.list 2>/dev/null || true
  if ! grep -q "${OS_CODENAME}-security" /etc/apt/sources.list 2>/dev/null; then
    cat > /etc/apt/sources.list <<EOF
deb http://deb.debian.org/debian ${OS_CODENAME} main contrib non-free-firmware
deb http://deb.debian.org/debian-security ${OS_CODENAME}-security main contrib non-free-firmware
deb http://deb.debian.org/debian ${OS_CODENAME}-updates main contrib non-free-firmware
EOF
  fi
else
  echo "[1/8] Système ${OS_ID} détecté — conservation des dépôts APT existants."
fi

# -----------------------------------------------------------------------------
# 2. Prérequis système, MariaDB, Nginx, outils réseau et locales FR/EN
# -----------------------------------------------------------------------------
echo "[2/8] Installation des prérequis (MariaDB, Nginx, Python3, SNMP, locales FR)..."
apt-get update -y
apt-get install -y \
  ca-certificates curl wget gnupg lsb-release openssl \
  locales jq git python3 snmp fping iproute2 \
  mariadb-server nginx

if [[ -f /etc/locale.gen ]]; then
  sed -i 's/^#\s*\(fr_FR\.UTF-8 UTF-8\)/\1/' /etc/locale.gen
  sed -i 's/^#\s*\(en_US\.UTF-8 UTF-8\)/\1/' /etc/locale.gen
  locale-gen >/dev/null 2>&1 || true
fi

systemctl enable --now mariadb

# -----------------------------------------------------------------------------
# 3. Ajout du dépôt officiel Zabbix 8.0 LTS et installation des paquets
# -----------------------------------------------------------------------------
echo "[3/8] Ajout du dépôt officiel Zabbix 8.0 LTS et installation des composants..."
ZBX_DEB="/tmp/zabbix-release_8.0.deb"
if [[ "$OS_ID" == "debian" ]]; then
  ZBX_REPO_URL="https://repo.zabbix.com/zabbix/8.0/release/debian/pool/main/z/zabbix-release/zabbix-release_latest_8.0+debian${OS_VER}_all.deb"
elif [[ "$OS_ID" == "ubuntu" ]]; then
  ZBX_REPO_URL="https://repo.zabbix.com/zabbix/8.0/release/ubuntu/pool/main/z/zabbix-release/zabbix-release_latest_8.0+ubuntu${OS_VER}_all.deb"
else
  echo "[ERREUR] Distribution non supportée automatiquement : ${OS_ID} ${OS_VER}" >&2
  exit 1
fi

curl -fsSL "$ZBX_REPO_URL" -o "$ZBX_DEB"
dpkg -i --force-confnew "$ZBX_DEB"
rm -f "$ZBX_DEB"

apt-get update -y
apt-get install -y \
  zabbix-server-mysql \
  zabbix-frontend-php \
  zabbix-nginx-conf \
  zabbix-sql-scripts \
  zabbix-agent2 \
  zabbix-get \
  zabbix-sender

# -----------------------------------------------------------------------------
# 4. Création et initialisation idempotente de la base MariaDB 'zabbix'
# -----------------------------------------------------------------------------
echo "[4/8] Configuration de la base de données MariaDB 'zabbix'..."
ZBX_DB_PASS=""
if [[ -f /etc/zabbix/zabbix_server.conf ]]; then
  EXISTING_PASS="$(awk -F= '/^DBPassword=/{print substr($0, index($0,$2))}' /etc/zabbix/zabbix_server.conf | tail -n1 || true)"
  if [[ -n "$EXISTING_PASS" ]]; then
    ZBX_DB_PASS="$EXISTING_PASS"
  fi
fi
if [[ -z "$ZBX_DB_PASS" ]]; then
  ZBX_DB_PASS="$(openssl rand -hex 16)"
fi

mariadb -u root <<SQL
CREATE DATABASE IF NOT EXISTS zabbix CHARACTER SET utf8mb4 COLLATE utf8mb4_bin;
CREATE USER IF NOT EXISTS 'zabbix'@'localhost' IDENTIFIED BY '${ZBX_DB_PASS}';
ALTER USER 'zabbix'@'localhost' IDENTIFIED BY '${ZBX_DB_PASS}';
GRANT ALL PRIVILEGES ON zabbix.* TO 'zabbix'@'localhost';
FLUSH PRIVILEGES;
SQL

TABLE_COUNT="$(mariadb -N -B -u root -e "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='zabbix';" || echo "0")"
if [[ "${TABLE_COUNT}" -eq 0 ]]; then
  echo "      Importation du schéma SQL initial Zabbix 8.0 (peut prendre 20 à 40s)..."
  SQL_GZ="/usr/share/zabbix/sql-scripts/mysql/server.sql.gz"
  if [[ ! -f "$SQL_GZ" ]]; then
    SQL_GZ="/usr/share/zabbix-sql-scripts/mysql/server.sql.gz"
  fi
  mariadb -u root -e "SET GLOBAL log_bin_trust_function_creators = 1;"
  zcat "$SQL_GZ" | mariadb --default-character-set=utf8mb4 -u zabbix -p"${ZBX_DB_PASS}" zabbix
  mariadb -u root -e "SET GLOBAL log_bin_trust_function_creators = 0;"
else
  echo "      Schéma Zabbix déjà présent (${TABLE_COUNT} tables) — import ignoré."
fi

# -----------------------------------------------------------------------------
# 5. Configuration de zabbix_server.conf (BDD + collecteurs VMware ESXi + Timeout)
# -----------------------------------------------------------------------------
echo "[5/8] Configuration du serveur Zabbix (DBPassword + collecteurs VMware ESXi)..."
ZBX_SRV_CONF="/etc/zabbix/zabbix_server.conf"
sed -i "s/^#\?\s*DBPassword=.*/DBPassword=${ZBX_DB_PASS}/" "$ZBX_SRV_CONF"
if ! grep -q "^DBPassword=" "$ZBX_SRV_CONF"; then
  echo "DBPassword=${ZBX_DB_PASS}" >> "$ZBX_SRV_CONF"
fi

sed -i "s/^#\?\s*StartVMwareCollectors=.*/StartVMwareCollectors=2/" "$ZBX_SRV_CONF"
sed -i "s/^#\?\s*VMwareCacheSize=.*/VMwareCacheSize=32M/" "$ZBX_SRV_CONF"
sed -i "s/^#\?\s*Timeout=.*/Timeout=15/" "$ZBX_SRV_CONF"

# -----------------------------------------------------------------------------
# 6. Configuration Nginx, PHP-FPM et pré-validation de l'interface Web Zabbix
# -----------------------------------------------------------------------------
echo "[6/8] Configuration de Nginx (port ${ZBX_HTTP_PORT}), PHP-FPM (${ZBX_TIMEZONE}) et Web UI..."
ZBX_NGINX_CONF="/etc/zabbix/nginx.conf"
sed -i "s/^#\?\s*listen\s\+[0-9]\+;/        listen          ${ZBX_HTTP_PORT};/" "$ZBX_NGINX_CONF"
sed -i "s/^#\?\s*server_name\s\+.*;/        server_name     _;/" "$ZBX_NGINX_CONF"

if [[ "$ZBX_HTTP_PORT" == "80" ]]; then
  rm -f /etc/nginx/sites-enabled/default
fi

ZBX_PHP_CONF="/etc/zabbix/php-fpm.conf"
if [[ -f "$ZBX_PHP_CONF" ]]; then
  sed -i "s|^;\?\s*php_value\[date\.timezone\]\s*=.*|php_value[date.timezone] = ${ZBX_TIMEZONE}|" "$ZBX_PHP_CONF"
  if ! grep -q "php_value\[date\.timezone\]" "$ZBX_PHP_CONF"; then
    echo "php_value[date.timezone] = ${ZBX_TIMEZONE}" >> "$ZBX_PHP_CONF"
  fi
fi

mkdir -p /etc/zabbix/web
cat > /etc/zabbix/web/zabbix.conf.php <<PHP
<?php
// Configuration générée automatiquement pour SUPER-01 (NordTransit Logistics)
\$DB['TYPE']                   = 'MYSQL';
\$DB['SERVER']                 = 'localhost';
\$DB['PORT']                   = '0';
\$DB['DATABASE']               = 'zabbix';
\$DB['USER']                   = 'zabbix';
\$DB['PASSWORD']               = '${ZBX_DB_PASS}';
\$DB['SCHEMA']                 = '';
\$DB['ENCRYPTION']             = false;
\$DB['KEY_FILE']               = '';
\$DB['CERT_FILE']              = '';
\$DB['CA_FILE']                = '';
\$DB['VERIFY_HOST']            = true;
\$DB['CIPHER_LIST']            = '';
\$DB['VAULT']                  = '';
\$DB['VAULT_URL']              = '';
\$DB['VAULT_PREFIX']           = '';
\$DB['VAULT_DB_PATH']          = '';
\$DB['VAULT_TOKEN']            = '';
\$DB['VAULT_CERT_FILE']        = '';
\$DB['VAULT_KEY_FILE']         = '';
\$DB['DOUBLE_IEEE754']         = true;

\$ZBX_SERVER                   = 'localhost';
\$ZBX_SERVER_PORT              = '10051';
\$ZBX_SERVER_NAME              = 'NTL — Supervision Services (SUPER-01)';

\$IMAGE_FORMAT_DEFAULT         = IMAGE_FORMAT_PNG;
PHP

chown www-data:www-data /etc/zabbix/web/zabbix.conf.php
chmod 640 /etc/zabbix/web/zabbix.conf.php

# -----------------------------------------------------------------------------
# 7. Déploiement de NTL-SysToolbox dans /opt/ntl-systoolbox + Agent 2
# -----------------------------------------------------------------------------
echo "[7/8] Déploiement de NTL-SysToolbox (${NTL_INSTALL_DIR}) et des sondes Agent 2..."
if [[ -n "${NTL_REPO_SOURCE:-}" && -d "${NTL_REPO_SOURCE}" ]]; then
  rm -rf "$NTL_INSTALL_DIR"
  mkdir -p "$NTL_INSTALL_DIR"
  cp -a "${NTL_REPO_SOURCE}/." "$NTL_INSTALL_DIR/"
elif [[ -d "${NTL_INSTALL_DIR}/.git" ]]; then
  git -C "$NTL_INSTALL_DIR" fetch --all --prune || true
  git -C "$NTL_INSTALL_DIR" checkout "$NTL_GIT_BRANCH" 2>/dev/null || true
  git -C "$NTL_INSTALL_DIR" pull --ff-only 2>/dev/null || true
else
  rm -rf "$NTL_INSTALL_DIR"
  if ! git clone --branch "$NTL_GIT_BRANCH" "$NTL_GIT_REPO" "$NTL_INSTALL_DIR" 2>/dev/null; then
    git clone --branch develop "$NTL_GIT_REPO" "$NTL_INSTALL_DIR" 2>/dev/null || \
      git clone "$NTL_GIT_REPO" "$NTL_INSTALL_DIR"
  fi
fi

mkdir -p "${NTL_INSTALL_DIR}/backups" "${NTL_INSTALL_DIR}/outputs"
if [[ ! -f "${NTL_INSTALL_DIR}/config/config.json" && -f "${NTL_INSTALL_DIR}/config/config.example.json" ]]; then
  cp "${NTL_INSTALL_DIR}/config/config.example.json" "${NTL_INSTALL_DIR}/config/config.json"
fi

# Crée une sauvegarde initiale vérifiable SHA-256 à partir du schéma WMS de référence
# si aucune sauvegarde n'est encore présente, pour valider toute la chaîne de supervision.
if ! compgen -G "${NTL_INSTALL_DIR}/backups/*.sql*" > /dev/null; then
  if [[ -f "${NTL_INSTALL_DIR}/infra/init_wms_db.sql" ]]; then
    DEMO_BKP="${NTL_INSTALL_DIR}/backups/ntl_wms_reference_$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
    gzip -c "${NTL_INSTALL_DIR}/infra/init_wms_db.sql" > "$DEMO_BKP"
    (cd "${NTL_INSTALL_DIR}/backups" && sha256sum "$(basename "$DEMO_BKP")" > "$(basename "$DEMO_BKP").sha256")
  fi
fi

chmod -R a+rX "$NTL_INSTALL_DIR"
chmod +x "${NTL_INSTALL_DIR}/infra/zabbix/ntl_zabbix_probe.py" \
         "${NTL_INSTALL_DIR}/infra/zabbix/provision_zabbix_ntl.py"

sed -i "s|^#\?\s*Timeout=.*|Timeout=15|" /etc/zabbix/zabbix_agent2.conf
cp "${NTL_INSTALL_DIR}/infra/zabbix/ntl_systoolbox.conf" /etc/zabbix/zabbix_agent2.d/ntl_systoolbox.conf
if [[ "$NTL_INSTALL_DIR" != "/opt/ntl-systoolbox" ]]; then
  sed -i "s|/opt/ntl-systoolbox|${NTL_INSTALL_DIR}|g" /etc/zabbix/zabbix_agent2.d/ntl_systoolbox.conf
fi

PHP_FPM_UNIT="$(systemctl list-unit-files 'php*-fpm.service' --no-legend 2>/dev/null | awk '{print $1}' | head -n1)"
if [[ -z "$PHP_FPM_UNIT" ]]; then
  echo "[ERREUR] Service php-fpm introuvable." >&2
  exit 1
fi

systemctl restart "$PHP_FPM_UNIT" nginx zabbix-server zabbix-agent2
systemctl enable "$PHP_FPM_UNIT" nginx zabbix-server zabbix-agent2

# -----------------------------------------------------------------------------
# 8. Provisionnement automatique NTL via l'API JSON-RPC Zabbix 8.0
# -----------------------------------------------------------------------------
echo "[8/8] Provisionnement de l'architecture NTL (Groupes, Template, SLA, Dashboard)..."
API_URL="http://127.0.0.1:${ZBX_HTTP_PORT}/api_jsonrpc.php"
if [[ "$ZBX_HTTP_PORT" == "80" ]]; then
  API_URL="http://127.0.0.1/api_jsonrpc.php"
fi

python3 "${NTL_INSTALL_DIR}/infra/zabbix/provision_zabbix_ntl.py" --api-url "$API_URL"
zabbix_server -R config_cache_reload >/dev/null 2>&1 || true

cat > "$CRED_FILE" <<CRED
# Identifiants générés localement pour SUPER-01 (ne jamais commiter)
ZABBIX_URL=http://$(hostname -I | awk '{print $1}')$( [[ "$ZBX_HTTP_PORT" != "80" ]] && echo ":${ZBX_HTTP_PORT}" || true )/
ZABBIX_WEB_USER=Admin
ZABBIX_WEB_INITIAL_PASS=zabbix
ZABBIX_DB_NAME=zabbix
ZABBIX_DB_USER=zabbix
ZABBIX_DB_PASS=${ZBX_DB_PASS}
NTL_TOOLBOX_DIR=${NTL_INSTALL_DIR}
CRED
chmod 600 "$CRED_FILE"

IP_ADDR="$(hostname -I | awk '{print $1}')"
URL_DISPLAY="http://${IP_ADDR}"
if [[ "$ZBX_HTTP_PORT" != "80" ]]; then
  URL_DISPLAY="http://${IP_ADDR}:${ZBX_HTTP_PORT}"
fi

echo ""
echo "======================================================================"
echo " [OK] Zabbix 8.0 LTS + Supervision Métier NTL opérationnels !"
echo "----------------------------------------------------------------------"
echo "  Interface Web     : ${URL_DISPLAY}/"
echo "  Compte initial    : Admin / zabbix  (à changer dès la 1re connexion)"
echo "  Dashboard créé    : Météo des Services NTL (MSPR E6.1)"
echo "  Outil déployé     : ${NTL_INSTALL_DIR}"
echo "  Secrets BDD locaux: ${CRED_FILE} (chmod 600)"
echo "----------------------------------------------------------------------"
echo "  Rappel sécurité après validation :"
echo "    rm -f /etc/ssh/sshd_config.d/00-root.conf && systemctl restart ssh"
echo "    passwd root && passwd user1"
echo "======================================================================"
