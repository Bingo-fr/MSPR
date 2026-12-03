# NTL-SysToolbox — MSPR TPRE511 (NordTransit Logistics)

[![Tests CI](https://github.com/Bingo-fr/MSPR/actions/workflows/tests.yml/badge.svg)](https://github.com/Bingo-fr/MSPR/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Plateformes](https://img.shields.io/badge/OS-Windows%20%7C%20Linux-lightgrey)
![Version](https://img.shields.io/badge/version-1.1.0-green)

Boîte à outils d'exploitation, de diagnostic, de sauvegarde MariaDB/MySQL et d'audit d'obsolescence en **Python 3.10+** (**Windows & Linux**), développée pour la DSI de **NordTransit Logistics (NTL)** avec déploiement maquette ESXi, pare-feu **pfSense CE 2.7.2** et supervision **Zabbix 8.0 LTS**.

---

## Architecture du dépôt

```text
.
├── main.py                      # Point d'entrée CLI unifié (menu interactif + sous-commandes)
├── systoolbox.py                # Menu interactif léger (stdlib pure, configuration .ini)
├── ntl_toolbox/                 # Cœur commun : config JSON + .env / NTL_*, codes retour 0/1/2/3, CLI
├── diagnostic/                  # Module 1 : diagnostic local (Win/Linux) & distant (AD/DNS, MariaDB/MySQL, WinRM, SSH)
├── backup/                      # Module 2 : sauvegarde MariaDB/MySQL (mysqldump/pymysql, .sql.gz, CSV BOM, SHA-256)
├── wms_backup.py                # Module 2 (mode natif client mysql/mysqldump + config.ini, 0 dépendance)
├── audit_obsolescence.py        # Module 3 : scan IPv4 autorisé, versions EOL et rapport CSV/JSON
├── config/config.example.json   # Modèle de configuration JSON (sans secrets)
├── config.example.ini           # Modèle de configuration INI (pour systoolbox.py / wms_backup.py)
├── .env.example                 # Modèle de variables d'environnement (secrets hors Git)
├── data/                        # Inventaire NTL (inventaire_ntl.csv) + catalogue EOL hors-ligne
├── outputs/reference/           # Audit d'obsolescence de référence NTL (CSV, JSON, Markdown)
├── infra/                       # Provisionnement maquette ESXi (DC01 WinRM, WMS-DB MariaDB, Zabbix 8.0 LTS)
│   └── zabbix/                  # Déploiement clé en main Zabbix 8.0 LTS Debian + sondes NTL-SysToolbox
├── docs/                        # DAT (+ résumé EN), Manuel DSI, Trame soutenance 20 min
│   └── pfsense/                 # Documentation & schémas pare-feu FW-NTL-01 (pfSense CE 2.7.2, 6 VLANs)
├── .github/                     # CI GitHub Actions (Windows + Linux), templates PR & Issues
├── CONTRIBUTING.md              # Gouvernance Git (GitFlow, Conventional Commits, sécurité)
├── SECURITY.md                  # Politique de gestion des secrets et signalement sécurité
└── test_*.py                    # Suite de tests unitaires (53 tests unittest)
```

---

## Installation & Configuration

Le cœur local, les deux menus interactifs, l'audit d'obsolescence, les exports MySQL CLI, les sondes Zabbix et les **53 tests unitaires** fonctionnent en **Python 3.10+ (bibliothèque standard uniquement)**.

Pour activer les connecteurs distants Python (`pymysql`, `paramiko`, `pywinrm`, `dnspython`) :

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell : .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configurer l'environnement local (tous les fichiers secrets/locaux sont ignorés par `.gitignore`) :

```bash
cp .env.example .env
cp config/config.example.json config/config.json
# Optionnel pour systoolbox.py / wms_backup.py :
cp config.example.ini config.ini

# Vérifier la configuration effective (mots de passe masqués par ***)
python3 main.py config-check
```

Variables d'environnement prises en charge (prioritaires sur les fichiers locaux) :
- **AD / WinRM :** `NTL_AD_DOMAIN` (`NordTransit.lan`), `NTL_DC01_HOST`, `NTL_WINRM_PORT`, `NTL_WINRM_USER`, `NTL_WINRM_PASSWORD`
- **Ubuntu / SSH (`WMS-DB`) :** `NTL_UBUNTU_HOST`, `NTL_SSH_PORT`, `NTL_SSH_USER`, `NTL_SSH_PASSWORD`, `NTL_SSH_KEY_PATH`
- **MariaDB / MySQL (`wms`) :** `NTL_MYSQL_HOST` / `NTL_DB_HOST`, `NTL_MYSQL_PORT` / `NTL_DB_PORT`, `NTL_MYSQL_DATABASE` / `NTL_DB_NAME` (`wms`), `NTL_DB_BACKUP_USER` (`ntl_backup`), `NTL_DB_BACKUP_PASSWORD`, `NTL_DB_DIAG_USER` (`ntl_diag`), `NTL_DB_DIAG_PASSWORD` (alias compatibles : `NTL_MYSQL_USER` / `NTL_MYSQL_PASSWORD` / `NTL_DB_USER` / `NTL_DB_PASSWORD`)

---

## Utilisation

### Menu interactif

```bash
python3 main.py           # Menu complet (diagnostic local/distant, backup WMS, audit EOL, config-check)
python3 systoolbox.py     # Menu léger 0 dépendance (basé sur config.ini et client mysql/mysqldump)
```

### Module 1 — Diagnostic (`diagnostic`)

```bash
# Diagnostic local (Windows & Linux, JSON versionné sur stdout)
python3 -m diagnostic
python3 -m diagnostic --metrics cpu,memory,disk,uptime --thresholds --timestamped

# Diagnostics distants infrastructure NTL (DC01 NordTransit.lan, WMS-DB MariaDB, WinRM, SSH)
python3 main.py diagnostic --target ad-dns --timestamped
python3 main.py diagnostic --target mysql --timestamped
python3 main.py diagnostic --target windows --timestamped
python3 main.py diagnostic --target ubuntu --timestamped
python3 main.py diagnostic --target all --timestamped
```

Codes retour supervision : `0` (`OK`), `1` (`WARNING` / `degraded`), `2` (`CRITICAL` / `error`), `3` (`UNKNOWN`).

### Module 2 — Sauvegarde MariaDB/MySQL WMS-DB (`backup` & `wms_backup.py`)

```bash
# Lister les 6 tables de la base WMS (wms)
python3 main.py backup tables

# Dump SQL complet compressé (.sql.gz + empreinte .sha256 + rapport JSON horodaté)
python3 main.py backup --timestamped dump

# Export CSV d'une table spécifique (UTF-8 BOM pour Excel FR, séparateur ';', .sha256)
python3 main.py backup --timestamped export-csv --table produits
```

### Module 3 — Audit d'obsolescence (`audit_obsolescence.py`)

```bash
# Lister les versions et dates de fin de vie (EOL) d'un OS
python3 main.py audit versions --os "Windows Server" --offline
python3 main.py audit versions --os Ubuntu

# Générer le rapport EOL depuis l'inventaire NTL (CSV + JSON + code retour supervision)
python3 main.py audit report \
  --inventory data/inventaire_ntl.csv \
  --output outputs/audit_ntl.csv \
  --json-output outputs/audit_ntl.json \
  --offline --supervision-exit

# Découverte IPv4 sur plage autorisée
python3 main.py audit scan --cidr 192.168.10.0/24 --output outputs/inventaire_scan.csv
```

---

## Tests & Qualité (CI GitHub Actions)

La suite complète (**53 tests**) est exécutée automatiquement sur **Ubuntu** et **Windows** (Python 3.10 & 3.12) à chaque push et Pull Request :

```bash
python3 -m unittest discover -v
```

---

## Documentation, Infrastructure & Livrables MSPR

- **Dossier Technique et Fonctionnel (DAT + résumé EN)** : [`docs/DOSSIER_TECHNIQUE_ET_FONCTIONNEL.md`](docs/DOSSIER_TECHNIQUE_ET_FONCTIONNEL.md)
- **Manuel d'installation et d'utilisation DSI** : [`docs/MANUEL_INSTALLATION_UTILISATION.md`](docs/MANUEL_INSTALLATION_UTILISATION.md)
- **Pare-feu `FW-NTL-01` (pfSense CE 2.7.2, 6 VLANs + schémas)** : [`docs/pfsense/Documentation_pfSense_MSPR_NTL.md`](docs/pfsense/Documentation_pfSense_MSPR_NTL.md)
- **Supervision Zabbix 8.0 LTS Debian (`SUPER-01`)** : [`infra/zabbix/GUIDE_ZABBIX_NTL.md`](infra/zabbix/GUIDE_ZABBIX_NTL.md)
- **Guide maquette ESXi & scripts (`DC01` + `WMS-DB` MariaDB)** : [`infra/GUIDE_MAQUETTE_ESXI.md`](infra/GUIDE_MAQUETTE_ESXI.md)
- **Exécution de référence de l'audit NTL** : [`outputs/reference/audit_obsolescence_ntl_reference.md`](outputs/reference/audit_obsolescence_ntl_reference.md)
- **Trame de soutenance 20 min** : [`docs/TRAME_SOUTENANCE_20MIN.md`](docs/TRAME_SOUTENANCE_20MIN.md)
- **Gouvernance Git & Contribution** : [`CONTRIBUTING.md`](CONTRIBUTING.md) · **Sécurité** : [`SECURITY.md`](SECURITY.md)
