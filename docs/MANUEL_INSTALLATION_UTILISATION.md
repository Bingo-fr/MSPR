# Manuel d'Installation et d'Utilisation — NTL-SysToolbox

> **Destinataire :** Équipe IT de NordTransit Logistics (NTL)  
> **Objectif :** Déployer, paramétrer et exploiter `NTL-SysToolbox` en toute autonomie sur un poste standard **Windows** ou **Linux**.

---

## 1. Prérequis système

| Composant | Minimum requis | Remarque |
| :--- | :--- | :--- |
| **Système d'exploitation** | Windows 10/11 / Server 2019+ **ou** Ubuntu / Debian Linux | 100 % portable |
| **Python** | Python **3.10** ou supérieur (`python --version`) | Cocher *Add Python to PATH* sous Windows |
| **Outils optionnels** | `nmap` (scan réseau avancé), `mysqldump` (dump SQL natif) | Des modes de secours 100 % Python sont intégrés si absents |
| **Flux réseau requis** | TCP `53, 88, 389, 445, 5985` vers DC01/DC02 ; TCP `22, 3306` vers WMS-DB ; HTTPS `443` vers `endoflife.date` (optionnel) | Fonctionne aussi hors-ligne grâce au catalogue local |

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
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### Vérification de l'installation
```bash
python main.py --version
# Sortie attendue : NTL-SysToolbox v1.0.0

pytest -v
# Sortie attendue : 13 passed
```

---

## 3. Configuration et gestion des secrets

1. **Copier les fichiers modèles** (ne jamais commiter `config.yaml` ni `.env` dans Git) :
   ```bash
   cp config.yaml.example config.yaml
   cp .env.example .env
   ```
2. **Adapter `config.yaml`** si les IP, le domaine AD (`NordTransit.lan`) ou les seuils d'alerte (`80 %` WARN / `90 %` CRIT) diffèrent.
3. **Renseigner les identifiants dans `.env`** (ou directement en variables d'environnement système) :
   ```ini
   NTL_DB_HOST=192.168.10.21
   NTL_DB_NAME=ntl_wms
   NTL_DB_USER=ntl_toolbox
   NTL_DB_PASSWORD=<mot_de_passe_mysql>

   NTL_WINRM_USER=Administrateur
   NTL_WINRM_PASSWORD=<mot_de_passe_winrm>

   NTL_SSH_USER=ntladmin
   NTL_SSH_PASSWORD=<mot_de_passe_ssh>
   # Ou par clé privée : NTL_SSH_KEY_PATH=/chemin/vers/id_ed25519
   ```
> Toute variable `NTL_*` définie dans l'environnement surcharge automatiquement `config.yaml`.

---

## 4. Utilisation — Mode Menu CLI Interactif (recommandé au quotidien)

Lancer simplement l'outil sans argument :
```bash
python main.py
```

Le menu interactif s'affiche et vous guide pas à pas (navigation avec les flèches `↑`/`↓` et `Entrée`) :
1. **Module Diagnostic** : AD/DNS (`DC01`/`DC02`), MySQL (`WMS-DB`), métriques Windows Server (WinRM), métriques Ubuntu (SSH ou local), ou diagnostic complet du siège.
2. **Module Sauvegarde WMS** : sauvegarde complète de la base au format `.sql` / `.sql.gz`, ou export d'une table choisie au format `.csv` (Excel/LibreOffice).
3. **Module Audit d'obsolescence** : scan d'une plage CIDR, consultation des versions/dates EOL d'un OS, ou audit complet d'un inventaire CSV.
4. **Afficher la configuration active** : contrôle visuel des paramètres chargés (les mots de passe ne sont jamais affichés).

---

## 5. Utilisation — Mode Commande Directe (supervision Zabbix / tâches planifiées)

Toutes les fonctions sont aussi appelables directement en ligne de commande (ajouter `--json` pour une sortie purement JSON sur `stdout`) :

```bash
# Module 1 — Diagnostic
python main.py diagnostic ad-dns
python main.py diagnostic mysql
python main.py diagnostic windows --host 192.168.10.10
python main.py diagnostic ubuntu --host 192.168.10.21
python main.py diagnostic all --json

# Module 2 — Sauvegarde WMS
python main.py backup sql
python main.py backup sql --mode python --no-compress
python main.py backup csv --table expeditions

# Module 3 — Audit d'obsolescence
python main.py obsolescence scan --cidr 192.168.10.0/24
python main.py obsolescence eol ubuntu
python main.py obsolescence audit-csv --csv data/inventaire_ntl.csv
```

### Interprétation des codes retour (Zabbix / Cron)

| Code retour | Statut | Signification |
| :---: | :---: | :--- |
| **`0`** | `OK` | Tous les contrôles / sauvegardes / audits sont conformes |
| **`1`** | `WARNING` | Seuil d'alerte atteint (>= 80 %), fin de vie < 6 mois ou donnée incomplète |
| **`2`** | `CRITICAL` | Service critique indisponible, échec sauvegarde ou composant obsolète détecté |
| **`3`** | `UNKNOWN` | Erreur inattendue ou configuration incomplète |

---

## 6. Emplacement des artefacts produits

| Dossier | Contenu généré |
| :--- | :--- |
| `outputs/` | Rapports JSON horodatés (`<module>_<action>_YYYYMMDD_HHMMSS.json`) |
| `outputs/backups/` | Archives SQL (`ntl_wms_YYYYMMDD_HHMMSS.sql.gz`), exports CSV (`ntl_wms_<table>_*.csv`) et fichiers d'intégrité `.sha256` |
| `outputs/reference/` | Exécution de référence de l'audit d'obsolescence NTL (`.md`, `.csv`, `.json`) |
| `logs/` | Journal technique d'exécution (`ntl_systoolbox.log`, sans aucun mot de passe) |

---

## 7. Dépannage rapide

- **Erreur WinRM (`Connection refused` / `401`) :** vérifier que `setup_dc01_winrm.ps1` a bien été exécuté sur `DC01` (port TCP `5985` ouvert) et que `NTL_WINRM_USER`/`NTL_WINRM_PASSWORD` sont corrects.
- **Erreur MySQL (`Access denied` ou timeout) :** vérifier `bind-address = 0.0.0.0` dans `/etc/mysql/mysql.conf.d/mysqld.cnf` et la règle UFW port `3306` sur `WMS-DB`.
- **Mode hors-ligne pour l'audit EOL :** ajouter `--offline` (l'outil bascule aussi automatiquement sur `data/eol_catalog.json` si Internet est indisponible).
