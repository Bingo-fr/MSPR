#!/usr/bin/env bash
# =============================================================================
# Script de provisionnement de la VM WMS-DB (Ubuntu 20.04 — 192.168.10.21)
# Usage :
#   export NTL_DB_PASSWORD='votre_mot_de_passe_maquette'
#   sudo -E bash setup_wms_db_ubuntu.sh
# =============================================================================
set -euo pipefail

DB_NAME="${NTL_MYSQL_DATABASE:-${NTL_DB_NAME:-ntl_wms}}"
DB_USER="${NTL_MYSQL_USER:-${NTL_DB_USER:-ntl_toolbox}}"
DB_PASS="${NTL_MYSQL_PASSWORD:-${NTL_DB_PASSWORD:-}}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $EUID -ne 0 ]]; then
  echo "[ERREUR] Ce script doit être exécuté avec sudo (root)." >&2
  exit 1
fi

if [[ -z "$DB_PASS" ]]; then
  read -r -s -p "Mot de passe à définir pour l'utilisateur MySQL '${DB_USER}' : " DB_PASS
  echo ""
fi

if [[ -z "$DB_PASS" ]]; then
  echo "[ERREUR] Mot de passe vide interdit." >&2
  exit 1
fi

DB_PASS_ESC="${DB_PASS//\'/\'\'}"

echo "[1/5] Mise à jour des paquets et installation de MySQL + OpenSSH + UFW..."
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y mysql-server openssh-server ufw

echo "[2/5] Configuration de MySQL (bind-address = 0.0.0.0 pour accès depuis le réseau 192.168.10.0/24)..."
MYSQL_CNF="/etc/mysql/mysql.conf.d/mysqld.cnf"
if [[ -f "$MYSQL_CNF" ]]; then
  sed -i 's/^\s*bind-address\s*=.*/bind-address = 0.0.0.0/' "$MYSQL_CNF"
fi
systemctl enable --now mysql
systemctl restart mysql

echo "[3/5] Import du schéma et des données métier WMS (${DB_NAME})..."
mysql < "${SCRIPT_DIR}/init_wms_db.sql"

echo "[4/5] Création du compte applicatif dédié '${DB_USER}' (principe de moindre privilège)..."
mysql <<SQL
CREATE USER IF NOT EXISTS '${DB_USER}'@'192.168.10.%' IDENTIFIED BY '${DB_PASS_ESC}';
CREATE USER IF NOT EXISTS '${DB_USER}'@'localhost'    IDENTIFIED BY '${DB_PASS_ESC}';
ALTER USER '${DB_USER}'@'192.168.10.%' IDENTIFIED BY '${DB_PASS_ESC}';
ALTER USER '${DB_USER}'@'localhost'    IDENTIFIED BY '${DB_PASS_ESC}';
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON \`${DB_NAME}\`.* TO '${DB_USER}'@'192.168.10.%';
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON \`${DB_NAME}\`.* TO '${DB_USER}'@'localhost';
GRANT PROCESS ON *.* TO '${DB_USER}'@'192.168.10.%';
GRANT PROCESS ON *.* TO '${DB_USER}'@'localhost';
FLUSH PRIVILEGES;
SQL

echo "[5/5] Activation d'OpenSSH et filtrage pare-feu UFW..."
systemctl enable --now ssh
ufw allow from 192.168.10.0/24 to any port 22 proto tcp comment 'SSH admin NTL'
ufw allow from 192.168.10.0/24 to any port 3306 proto tcp comment 'MySQL WMS NTL'
ufw --force enable

echo "==================================================================="
echo "[OK] WMS-DB est prêt !"
echo "  - Base : ${DB_NAME} | Compte : ${DB_USER}"
echo "  - Écoute MySQL : $(ss -tlnp | grep 3306 || true)"
echo "  - Test rapide  : mysql -u ${DB_USER} -p -e 'USE ${DB_NAME}; SHOW TABLES;'"
echo "==================================================================="
