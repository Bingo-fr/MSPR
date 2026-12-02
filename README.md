# NTL-SysToolbox — MSPR TPRE511 (NordTransit Logistics)

[![Tests CI](https://github.com/Bingo-fr/MSPR/actions/workflows/tests.yml/badge.svg)](https://github.com/Bingo-fr/MSPR/actions/workflows/tests.yml)
![Python](https://img.shields.io/badge/Python-3.10%2B-blue)
![Plateformes](https://img.shields.io/badge/OS-Windows%20%7C%20Linux-lightgrey)
![Version](https://img.shields.io/badge/version-1.0.0-green)

Boîte à outils d'exploitation, de diagnostic, de sauvegarde MySQL et d'audit d'obsolescence en **Python 3.10+** (**Windows & Linux**), développée pour la DSI de **NordTransit Logistics (NTL)**.

---

## Architecture du dépôt

```text
.
├── main.py                      # Point d'entrée CLI unifié (menu interactif + sous-commandes)
├── systoolbox.py                # Menu interactif léger (stdlib pure, configuration .ini)
├── ntl_toolbox/                 # Cœur commun : config JSON + .env / NTL_*, codes retour 0/1/2/3, CLI
├── diagnostic/                  # Module 1 : diagnostic local (Win/Linux) & distant (AD/DNS, MySQL, WinRM, SSH)
├── backup/                      # Module 2 : sauvegarde MySQL (mysqldump/pymysql, .sql.gz, CSV BOM, SHA-256)
├── wms_backup.py                # Module 2 (mode natif client mysql/mysqldump + config.ini, 0 dépendance)
├── audit_obsolescence.py        # Module 3 : scan IPv4 autorisé, versions EOL et rapport CSV/JSON
├── config/config.example.json   # Modèle de configuration JSON (sans secrets)
├── config.example.ini           # Modèle de configuration INI (pour systoolbox.py / wms_backup.py)
├── .env.example                 # Modèle de variables d'environnement (secrets hors Git)
├── data/                        # Inventaire NTL (inventaire_ntl.csv) + catalogue EOL hors-ligne
├── outputs/reference/           # Audit d'obsolescence de référence NTL (CSV, JSON, Markdown)
├── infra/                       # Provisionnement maquette ESXi (DC01 WinRM + WMS-DB Ubuntu/MySQL)
├── docs/                        # DAT (+ résumé EN), Manuel DSI, Trame de soutenance 20 min
├── .github/                     # CI GitHub Actions (Windows + Linux), templates PR & Issues
├── CONTRIBUTING.md              # Gouvernance Git (GitFlow, Conventional Commits, sécurité)
├── SECURITY.md                  # Politique de gestion des secrets et signalement sécurité
└── test_*.py                    # Suite de tests unitaires (49 tests unittest)
```

---

## Installation & Configuration

Le cœur local, les deux menus interactifs, l'audit d'obsolescence, les exports MySQL CLI et les **49 tests unitaires** fonctionnent en **Python 3.10+ (bibliothèque standard uniquement)**.

Pour activer les connecteurs distants Python (MySQL `pymysql`, SSH `paramiko`, WinRM `pywinrm`, DNS SRV `dnspython`) :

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
- **AD / WinRM :** `NTL_AD_DOMAIN`, `NTL_DC01_HOST`, `NTL_WINRM_PORT`, `NTL_WINRM_USER`, `NTL_WINRM_PASSWORD`
- **Ubuntu / SSH :** `NTL_UBUNTU_HOST`, `NTL_SSH_PORT`, `NTL_SSH_USER`, `NTL_SSH_PASSWORD`, `NTL_SSH_KEY_PATH`
- **MySQL WMS-DB :** `NTL_MYSQL_HOST` / `NTL_DB_HOST`, `NTL_MYSQL_PORT` / `NTL_DB_PORT`, `NTL_MYSQL_DATABASE` / `NTL_DB_NAME`, `NTL_MYSQL_USER` / `NTL_DB_USER`, `NTL_MYSQL_PASSWORD` / `NTL_DB_PASSWORD`, `NTL_BACKUP_DIR`, `NTL_EXPORT_DIR`

---

## Utilisation

### Menu interactif

```bash
python3 main.py           # Menu complet (diagnostic local/distant, backup MySQL, audit EOL, config-check)
python3 systoolbox.py     # Menu léger 0 dépendance (basé sur config.ini et client mysql/mysqldump)
```

### Module 1 — Diagnostic (`diagnostic`)

```bash
# Diagnostic local (Windows & Linux, JSON versionné sur stdout)
python3 -m diagnostic
python3 -m diagnostic --metrics cpu,memory,disk,uptime --thresholds --timestamped

# Diagnostics distants infrastructure NTL (DC01 NordTransit.lan, WMS-DB MySQL, WinRM, SSH)
python3 main.py diagnostic --target ad-dns --timestamped
python3 main.py diagnostic --target mysql --timestamped
python3 main.py diagnostic --target windows --timestamped
python3 main.py diagnostic --target ubuntu --timestamped
python3 main.py diagnostic --target all --timestamped
```

Codes retour supervision : `0` (`OK`), `1` (`WARNING` / `degraded`), `2` (`CRITICAL` / `error`), `3` (`UNKNOWN`).

### Module 2 — Sauvegarde MySQL WMS-DB (`backup` & `wms_backup.py`)

```bash
# Lister les tables de WMS-DB (base ntl_wms)
python3 main.py backup tables

# Dump SQL complet compressé (.sql.gz + empreinte .sha256 + rapport JSON horodaté)
python3 main.py backup --timestamped dump

# Export CSV d'une table spécifique (UTF-8 BOM pour Excel FR, séparateur ';', .sha256)
python3 main.py backup --timestamped export-csv --table expeditions
```

> Les mots de passe ne sont jamais transmis en argument de ligne de commande (`MYSQL_PWD` ou fichier temporaire `0600` supprimé immédiatement dans `wms_backup.py`).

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

La suite complète est exécutée automatiquement sur **Ubuntu** et **Windows** (Python 3.10 & 3.x) à chaque push et Pull Request :

```bash
python3 -m unittest discover -v
```

---

## Documentation & Livrables MSPR

- **Dossier Technique et Fonctionnel (DAT + résumé EN)** : [`docs/DOSSIER_TECHNIQUE_ET_FONCTIONNEL.md`](docs/DOSSIER_TECHNIQUE_ET_FONCTIONNEL.md)
- **Manuel d'installation et d'utilisation DSI** : [`docs/MANUEL_INSTALLATION_UTILISATION.md`](docs/MANUEL_INSTALLATION_UTILISATION.md)
- **Guide maquette ESXi & scripts (`DC01` + `WMS-DB`)** : [`infra/GUIDE_MAQUETTE_ESXI.md`](infra/GUIDE_MAQUETTE_ESXI.md)
- **Exécution de référence de l'audit NTL** : [`outputs/reference/audit_obsolescence_ntl_reference.md`](outputs/reference/audit_obsolescence_ntl_reference.md)
- **Trame de soutenance 20 min** : [`docs/TRAME_SOUTENANCE_20MIN.md`](docs/TRAME_SOUTENANCE_20MIN.md)
- **Gouvernance Git & Contribution** : [`CONTRIBUTING.md`](CONTRIBUTING.md) · **Sécurité** : [`SECURITY.md`](SECURITY.md)
