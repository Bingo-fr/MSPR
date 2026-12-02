# NTL-SysToolbox — MSPR TPRE511 (NordTransit Logistics)

Boîte à outils d'administration, de diagnostic, de sauvegarde et d'audit d'obsolescence en **Python 3.10+** (compatible **Windows** et **Linux**), développée pour la DSI de **NordTransit Logistics (NTL)**.

## Architecture du dépôt

```text
.
├── main.py                      # Point d'entrée unifié (menu interactif + sous-commandes CLI)
├── ntl_toolbox/                 # Cœur commun : config externe, .env, codes retour, CLI unifiée
├── diagnostic/                  # Module 1 : diagnostic local et distant (AD/DNS, MySQL, WinRM, SSH)
├── backup/                      # Module 2 : sauvegarde MySQL WMS-DB (dump SQL, export CSV, SHA-256)
├── audit_obsolescence.py        # Module 3 : scan IPv4 autorisé, versions EOL et rapport CSV/JSON
├── config/config.example.json   # Modèle de configuration externe (sans secrets)
├── .env.example                 # Modèle de variables d'environnement (secrets hors Git)
├── data/                        # Inventaire NTL (inventaire_ntl.csv) + catalogue EOL hors-ligne
├── outputs/reference/           # Audit d'obsolescence de référence NTL (CSV, JSON, Markdown)
├── infra/                       # Scripts de provisionnement maquette ESXi (DC01 WinRM + WMS-DB Ubuntu)
├── docs/                        # DAT, Manuel DSI, Trame de soutenance
├── CONTRIBUTING.md              # Workflow Git, convention de commits et règles secrets
└── test_*.py                    # Suite de tests unitaires (unittest)
```

---

## Installation & Configuration

Le cœur local, la CLI interactive, l'audit d'obsolescence et l'ensemble des tests fonctionnent avec la **bibliothèque standard Python 3.10+**. Pour activer les connexions distantes (MySQL, SSH, WinRM, DNS SRV) :

```bash
python3 -m venv .venv
source .venv/bin/activate          # Windows PowerShell : .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configurer l'environnement local (jamais committé grâce à `.gitignore`) :

```bash
cp .env.example .env
cp config/config.example.json config/config.json
# Éditer .env pour renseigner les mots de passe réels
python3 main.py config-check
```

---

## Utilisation

### Menu interactif unifié

```bash
python3 main.py
# ou sous Windows : py -3 main.py
```

### Module 1 — Diagnostic local et distant (`diagnostic`)

Le package `diagnostic` fonctionne en mode local (services Windows/Linux, CPU, mémoire, disque, uptime) et en mode distant pour l'infrastructure NTL (`DC01` / `NordTransit.lan`, `WMS-DB` MySQL, Windows Server via WinRM, Ubuntu via SSH).

```bash
# Diagnostic local (sortie JSON sur stdout)
python3 -m diagnostic
python3 -m diagnostic --metrics cpu,memory,disk,uptime --thresholds --timestamped

# Diagnostics distants NTL (via main.py ou python3 -m diagnostic)
python3 main.py diagnostic --target ad-dns --timestamped
python3 main.py diagnostic --target mysql --timestamped
python3 main.py diagnostic --target windows --timestamped
python3 main.py diagnostic --target ubuntu --timestamped
python3 main.py diagnostic --target all --timestamped
```

Codes retour supervision : `0` (`OK`), `1` (`WARNING` / `degraded`), `2` (`CRITICAL` / erreur), `3` (`UNKNOWN` / prérequis manquant).

### Module 2 — Sauvegarde MySQL WMS-DB (`backup`)

Sauvegarde logique MySQL multiplateforme (via `mysqldump` avec `MYSQL_PWD` ou fallback pur Python `pymysql`), compression `.sql.gz`, export CSV UTF-8 BOM par table validée (anti-injection SQL) et vérification d'intégrité **SHA-256**.

```bash
# Lister les tables de WMS-DB
python3 main.py backup tables

# Dump SQL complet compressé (.sql.gz + .sha256 + rapport JSON horodaté)
python3 main.py backup --timestamped dump

# Export CSV d'une table spécifique (UTF-8 BOM, séparateur ';', .sha256)
python3 main.py backup --timestamped export-csv --table expeditions
```

### Module 3 — Audit d'obsolescence (`audit_obsolescence.py`)

Découverte IPv4 sur plage autorisée, consultation des cycles EOL par OS et génération de rapports CSV/JSON depuis un inventaire (API `endoflife.date` ou catalogue hors-ligne `data/eol_catalog.json`).

```bash
# Lister les versions et dates de fin de vie d'un OS
python3 main.py audit versions --os "Windows Server" --offline
python3 main.py audit versions --os Ubuntu

# Générer un rapport EOL depuis l'inventaire NTL (CSV + JSON + code retour supervision)
python3 main.py audit report \
  --inventory data/inventaire_ntl.csv \
  --output outputs/audit_ntl.csv \
  --json-output outputs/audit_ntl.json \
  --offline --supervision-exit

# Découverte IPv4 d'une plage autorisée (ex. 192.168.10.0/24)
python3 main.py audit scan --cidr 192.168.10.0/24 --output outputs/inventaire_scan.csv
```

> Les commandes directes de Jules (`python3 audit_obsolescence.py scan ...` / `report ...`) et de Victor (`python3 -m diagnostic ...`) restent 100 % compatibles.

---

## Tests unitaires

```bash
python3 -m unittest discover -v
```

---

## Maquette ESXi & Documentation

- Guide de maquette ESXi et scripts (`DC01` WinRM + `WMS-DB` Ubuntu/MySQL) : [`infra/GUIDE_MAQUETTE_ESXI.md`](infra/GUIDE_MAQUETTE_ESXI.md)
- Dossier d'Architecture Technique et Fonctionnelle : [`docs/DOSSIER_TECHNIQUE_ET_FONCTIONNEL.md`](docs/DOSSIER_TECHNIQUE_ET_FONCTIONNEL.md)
- Manuel d'installation et d'utilisation DSI : [`docs/MANUEL_INSTALLATION_UTILISATION.md`](docs/MANUEL_INSTALLATION_UTILISATION.md)
- Audit d'obsolescence de référence NTL : [`outputs/reference/audit_obsolescence_ntl_reference.md`](outputs/reference/audit_obsolescence_ntl_reference.md)
- Guide de contribution Git & Sécurité : [`CONTRIBUTING.md`](CONTRIBUTING.md)
