#!/usr/bin/env bash
# =============================================================================
# Script de provisionnement de la VM WMS-DB (Ubuntu 20.04 — MariaDB compatible MySQL)
# Base : wms (6 tables, 2 509 lignes) | Comptes : ntl_backup + ntl_diag (moindre privilège)
#
# Usage :
#   export NTL_DB_BACKUP_PASSWORD='mot_de_passe_backup'
#   export NTL_DB_DIAG_PASSWORD='mot_de_passe_diag'
#   sudo -E bash setup_wms_db_ubuntu.sh
# =============================================================================
set -euo pipefail

DB_NAME="${NTL_MYSQL_DATABASE:-${NTL_DB_NAME:-wms}}"
BACKUP_USER="${NTL_DB_BACKUP_USER:-${NTL_MYSQL_USER:-${NTL_DB_USER:-ntl_backup}}}"
BACKUP_PASS="${NTL_DB_BACKUP_PASSWORD:-${NTL_MYSQL_PASSWORD:-${NTL_DB_PASSWORD:-}}}"
DIAG_USER="${NTL_DB_DIAG_USER:-ntl_diag}"
DIAG_PASS="${NTL_DB_DIAG_PASSWORD:-}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [[ $EUID -ne 0 ]]; then
  echo "[ERREUR] Ce script doit être exécuté avec sudo (root)." >&2
  exit 1
fi

if [[ -z "$BACKUP_PASS" ]]; then
  read -r -s -p "Mot de passe à définir pour le compte sauvegarde '${BACKUP_USER}' : " BACKUP_PASS
  echo ""
fi
if [[ -z "$DIAG_PASS" ]]; then
  read -r -s -p "Mot de passe à définir pour le compte diagnostic '${DIAG_USER}' : " DIAG_PASS
  echo ""
fi
if [[ -z "$BACKUP_PASS" || -z "$DIAG_PASS" ]]; then
  echo "[ERREUR] Les mots de passe vides sont interdits." >&2
  exit 1
fi

BACKUP_PASS_ESC="${BACKUP_PASS//\'/\'\'}"
DIAG_PASS_ESC="${DIAG_PASS//\'/\'\'}"

echo "[1/5] Installation de MariaDB (compatible MySQL), OpenSSH et UFW..."
apt-get update -y
DEBIAN_FRONTEND=noninteractive apt-get install -y mariadb-server openssh-server ufw

echo "[2/5] Configuration de l'écoute réseau MariaDB (bind-address = 0.0.0.0)..."
for CNF in /etc/mysql/mariadb.conf.d/50-server.cnf /etc/mysql/mysql.conf.d/mysqld.cnf; do
  if [[ -f "$CNF" ]]; then
    sed -i 's/^\s*bind-address\s*=.*/bind-address = 0.0.0.0/' "$CNF"
  fi
done
systemctl enable --now mariadb
systemctl restart mariadb

echo "[3/5] Import du schéma et du jeu d'essai WMS (${DB_NAME} — 6 tables, 2 509 lignes)..."
mysql < "${SCRIPT_DIR}/init_wms_db.sql"

echo "[4/5] Création des comptes dédiés '${BACKUP_USER}' et '${DIAG_USER}' (moindre privilège)..."
for HOST_SCOPE in 'localhost' '192.168.10.%' '192.168.99.%' '10.5.100.%'; do
mysql <<SQL
CREATE USER IF NOT EXISTS '${BACKUP_USER}'@'${HOST_SCOPE}' IDENTIFIED BY '${BACKUP_PASS_ESC}';
ALTER USER '${BACKUP_USER}'@'${HOST_SCOPE}' IDENTIFIED BY '${BACKUP_PASS_ESC}';
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON \`${DB_NAME}\`.* TO '${BACKUP_USER}'@'${HOST_SCOPE}';
GRANT PROCESS ON *.* TO '${BACKUP_USER}'@'${HOST_SCOPE}';

CREATE USER IF NOT EXISTS '${DIAG_USER}'@'${HOST_SCOPE}' IDENTIFIED BY '${DIAG_PASS_ESC}';
ALTER USER '${DIAG_USER}'@'${HOST_SCOPE}' IDENTIFIED BY '${DIAG_PASS_ESC}';
GRANT SELECT ON \`${DB_NAME}\`.* TO '${DIAG_USER}'@'${HOST_SCOPE}';
SQL
done
mysql -e "FLUSH PRIVILEGES;"

echo "[5/5] Activation d'OpenSSH et filtrage pare-feu UFW (VLAN 10 Siège, VLAN 99 Admin, Lab ESXi)..."
systemctl enable --now ssh
for SUBNET in 192.168.10.0/24 192.168.99.0/24 10.5.100.0/24; do
  ufw allow from "${SUBNET}" to any port 22 proto tcp comment "SSH admin NTL (${SUBNET})"
  ufw allow from "${SUBNET}" to any port 3306 proto tcp comment "MariaDB WMS NTL (${SUBNET})"
done
ufw --force enable

echo "==================================================================="
echo "[OK] WMS-DB (MariaDB) est prêt !"
echo "  - Base : ${DB_NAME} (6 tables)"
echo "  - Comptes : ${BACKUP_USER} (backup) | ${DIAG_USER} (diagnostic)"
echo "  - Écoute : $(ss -tlnp | grep 3306 || true)"
echo "  - Vérif  : mysqlshow -u ${BACKUP_USER} -p --count ${DB_NAME}"
echo "==================================================================="
