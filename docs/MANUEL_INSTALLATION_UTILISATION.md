# Manuel d'Installation et d'Utilisation — NTL-SysToolbox

> **Destinataire :** Équipe IT de NordTransit Logistics (NTL)  
> **Objectif :** Déployer, paramétrer et exploiter `NTL-SysToolbox` en toute autonomie sur un poste standard **Windows** ou **Linux**.

---

## 1. Prérequis système

| Composant | Minimum requis | Remarque |
| :--- | :--- | :--- |
| **Système d'exploitation** | Windows 10/11 / Server 2019+ **ou** Ubuntu / Debian Linux | 100 % portable |
| **Python** | Python **3.10** ou supérieur (`python3 --version`) | Cocher *Add Python to PATH* sous Windows |
| **Outils optionnels** | `mysqldump` (dump SQL natif), paquets `requirements.txt` (`pymysql`, `paramiko`, `pywinrm`, `dnspython`) | Le socle local, la CLI, l'audit EOL et les tests fonctionnent en bibliothèque standard pure ; un mode de secours `pymysql` est intégré si `mysqldump` est absent |
| **Flux réseau requis** | TCP `53, 88, 389, 445, 5985` vers DC01/DC02 ; TCP `22, 3306` vers WMS-DB ; HTTPS `443` vers `endoflife.date` (optionnel) | Fonctionne aussi hors-ligne grâce à `data/eol_catalog.json` |

---

## 2. Installation pas-à-pas

### Sous Linux (Ubuntu / Debian)
```bash
git clone https://github.com/Bingo-fr/MSPR.git ntl-systoolbox
cd ntl-systoolbox
python3 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

### Sous Windows (PowerShell)
```powershell
git clone https://github.com/Bingo-fr/MSPR.git ntl-systoolbox
cd ntl-systoolbox
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Vérification de l'installation
```bash
python3 main.py --version
# Sortie attendue : NTL-SysToolbox 1.1.0

python3 -m unittest discover -v
# Sortie attendue : Ran 53 tests ... OK
```

---

## 3. Configuration et gestion des secrets

1. **Copier les fichiers modèles** (ne jamais commiter `config/config.json`, `config.ini` ni `.env` dans Git) :
   ```bash
   cp config/config.example.json config/config.json
   cp .env.example .env
   ```
2. **Adapter `config/config.json`** si les IP, le domaine AD (`NordTransit.lan`) ou les seuils d'alerte (`80 %` WARN / `90-95 %` CRIT) diffèrent.
3. **Renseigner les identifiants dans `.env`** (ou directement en variables d'environnement système) :
   ```ini
   NTL_AD_DOMAIN=NordTransit.lan
   NTL_DC01_HOST=192.168.10.10
   NTL_WINRM_USER=NordTransit\svc_ntl_monitor
   NTL_WINRM_PASSWORD=<mot_de_passe_winrm>

   NTL_UBUNTU_HOST=192.168.10.21
   NTL_SSH_USER=user
   NTL_SSH_PASSWORD=<mot_de_passe_ssh>
   # Ou par clé privée : NTL_SSH_KEY_PATH=/chemin/vers/id_ed25519

   NTL_MYSQL_HOST=192.168.10.21
   NTL_MYSQL_DATABASE=wms
   NTL_DB_BACKUP_USER=ntl_backup
   NTL_DB_BACKUP_PASSWORD=<mot_de_passe_backup>
   NTL_DB_DIAG_USER=ntl_diag
   NTL_DB_DIAG_PASSWORD=<mot_de_passe_diag>
   ```
4. **Contrôler la configuration active (mots de passe masqués)** :
   ```bash
   python3 main.py config-check
   ```
> Toute variable `NTL_*` définie dans `.env` ou dans l'environnement système surcharge automatiquement `config/config.json`.

---

## 4. Utilisation — Mode Menu CLI Interactif (recommandé au quotidien)

Lancer simplement l'outil sans argument :
```bash
python3 main.py
# Sous Windows : py -3 main.py
```

Le menu interactif numéroté vous guide pas à pas :
1. **Module 1 — Diagnostic** : local (services + métriques), `AD/DNS` (`DC01`), `MariaDB/MySQL` (`WMS-DB`), ou diagnostic complet (`AD/DNS`, `MySQL`, `Windows WinRM`, `Ubuntu SSH`).
2. **Module 2 — Sauvegarde WMS** : dump SQL complet horodaté (`.sql.gz` + `.sha256`), ou export CSV d'une table choisie (ex. `produits`, `commandes`, `stock`).
3. **Module 3 — Audit d'obsolescence** : lister les versions/dates EOL d'un OS, auditer un inventaire CSV (`data/inventaire_ntl.csv`), ou scanner une plage IPv4 autorisée.
4. **Option `c`** : afficher la configuration active (mots de passe systématiquement masqués par `***`).

---

## 5. Utilisation — Mode Commande Directe (supervision Zabbix / tâches planifiées)

Toutes les fonctionnalités sont appelables en mode non interactif avec sortie JSON horodatée et codes retour supervision :

```bash
# Module 1 — Diagnostic (local et distant)
python3 main.py diagnostic --target local --thresholds --timestamped
python3 main.py diagnostic --target ad-dns --timestamped
python3 main.py diagnostic --target mysql --timestamped
python3 main.py diagnostic --target windows --timestamped
python3 main.py diagnostic --target ubuntu --timestamped
python3 main.py diagnostic --target all --timestamped

# Module 2 — Sauvegarde MariaDB/MySQL WMS-DB (base wms)
python3 main.py backup tables
python3 main.py backup --timestamped dump
python3 main.py backup --timestamped dump --no-compress
python3 main.py backup --timestamped export-csv --table produits

# Module 3 — Audit d'obsolescence
python3 main.py audit versions --os "Windows Server" --offline
python3 main.py audit report --inventory data/inventaire_ntl.csv --output outputs/audit_ntl.csv --json-output outputs/audit_ntl.json --offline --supervision-exit
python3 main.py audit scan --cidr 192.168.10.0/24 --output outputs/inventaire_scan.csv
```

### Interprétation des codes retour (Zabbix / Cron)

| Code retour | Statut | Signification |
| :---: | :---: | :--- |
| **`0`** | `OK` | Tous les contrôles / sauvegardes / audits sont conformes |
| **`1`** | `WARNING` / `degraded` | Seuil d'alerte atteint (>= 80 %), fin de vie sous 90 jours ou donnée incomplète |
| **`2`** | `CRITICAL` / `error` | Service critique indisponible, échec sauvegarde ou composant obsolète détecté |
| **`3`** | `UNKNOWN` | Configuration ou prérequis manquant (ex. identifiants ou dépendance absente) |

---

## 6. Emplacement des artefacts produits

| Dossier | Contenu généré |
| :--- | :--- |
| `outputs/` | Rapports JSON horodatés (`diagnostic_<target>_YYYYMMDD_HHMMSS.json`, `backup_<cmd>_*.json`, exports d'audit) |
| `backups/` | Dumps SQL (`ntl_wms_dump_YYYYMMDD_HHMMSS.sql.gz`), exports CSV (`ntl_wms_<table>_*.csv`) et fichiers d'intégrité `.sha256` |
| `outputs/reference/` | Exécution de référence de l'audit d'obsolescence NTL (`.md`, `.csv`, `.json`) |

---

## 7. Dépannage rapide

- **Erreur WinRM (`Connection refused` / `401`) :** vérifier que `infra/setup_dc01_winrm.ps1` a bien été exécuté sur `DC01` (port TCP `5985` ouvert) et que `NTL_WINRM_USER`/`NTL_WINRM_PASSWORD` sont corrects.
- **Erreur MySQL (`Access denied` ou timeout) :** vérifier `bind-address = 0.0.0.0` dans `/etc/mysql/mysql.conf.d/mysqld.cnf`, l'exécution de `infra/setup_wms_db_ubuntu.sh` et la règle UFW port `3306` sur `WMS-DB`.
- **Mode hors-ligne pour l'audit EOL :** ajouter `--offline` pour interroger directement le catalogue local `data/eol_catalog.json`.
