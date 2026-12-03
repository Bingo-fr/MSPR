# Dossier Technique et Fonctionnel (DAT) — NTL-SysToolbox

> **Projet :** MSPR TPRE511 — Bloc E6.1 (*Concevoir et tester des solutions applicatives*)  
> **Client :** NordTransit Logistics (NTL) — Domaine AD : `NordTransit.lan` — Siège social Lille & Entrepôts WH1 (Lens), WH2 (Valenciennes), WH3 (Arras), Cross-dock (CDK)  
> **Dépôt Git :** `https://github.com/Bingo-fr/MSPR`  
> **Équipe projet :** Julian (Infra & Documentation), Victor (Core & Module Diagnostic), Kilian (Module Sauvegarde & Référent Git), Jule (Module Audit d'obsolescence)  
> **Établissement :** UIMM Pôle Formation Bourgogne 58-89  
> **Version du livrable :** `v1.1.0` — Date de référence : `2026-12-03`

---

## Executive Summary (English)

**NordTransit Logistics (NTL)** is a regional logistics SME operating a headquarters in Lille, three warehouses (Lens, Valenciennes, Arras), and a seasonal cross-dock with 240 to 300 staff and a compact 4-person IT team. Daily operations run continuously from **05:30 to 18:30**, leaving narrow nocturnal maintenance windows and making the centralized **Warehouse Management System (WMS)** and its relational database (`WMS-DB`, deployed on Ubuntu 20.04 with **MariaDB 10.3**, fully wire- and CLI-compatible with MySQL) mission-critical. Any unplanned outage immediately halts dock reception, label printing, RF scanning, and carrier EDI exchanges across all four sites.

To address NTL's operational risks—partial technical monitoring, unverified script-based backups, network exposure of legacy assets, and undocumented hardware/OS obsolescence—our team designed, developed, and tested **NTL-SysToolbox**, a cross-platform (**Windows & Linux**) Python 3.10+ command-line utility integrated with a segmented **pfSense CE 2.7.2 (`FW-NTL-01`, 6 VLANs including an isolated `VLAN99_ADMIN` bastion)** and a turnkey **Zabbix 8.0 LTS** supervision server on Debian.

The tool combines an **interactive CLI menu** (for daily IT administration) with **direct non-interactive commands** returning **Zabbix/Nagios-compatible exit codes** (`0=OK`, `1=WARNING`, `2=CRITICAL`, `3=UNKNOWN`) and **ISO-8601 timestamped JSON reports**. Its core runs on the Python standard library (zero mandatory external dependencies for local diagnostics, CLI, obsolescence audit, Zabbix probes, and unit tests) with optional remote connectors (`pymysql`, `paramiko`, `pywinrm`, `dnspython`), JSON/INI configuration with `NTL_*` / `.env` overrides, and strict least-privilege secret isolation (dedicated `ntl_backup` and `ntl_diag` SQL accounts):

1. **Diagnostic Module (`diagnostic/`):** Collects local system services and metrics (Windows & Linux), validates Active Directory / DNS availability on `DC01` (`NordTransit.lan`), tests authenticated MariaDB/MySQL WMS health (`SELECT 1`, version, table count via `ntl_diag`), and collects OS version, uptime, CPU, RAM, disk, and service status remotely without local agents via **WinRM** (Windows Server) and **SSH** (Ubuntu).
2. **WMS Backup Module (`backup/` & `wms_backup.py`):** Guarantees logical backup existence, integrity, and traceability on the `wms` database (`6` relational tables, `2,509` test records) via timestamped SQL dumps (`.sql`/`.sql.gz`, supporting `mysqldump` via `MYSQL_PWD` or ephemeral `0600` defaults files plus a pure-Python `pymysql` fallback) and targeted Excel-compatible CSV table exports (UTF-8 BOM, strict SQL identifier allowlist), each sealed with a **SHA-256** checksum and JSON report.
3. **Obsolescence Audit Module (`audit_obsolescence.py`):** Performs authorized IPv4 CIDR network discovery (ICMP TTL + TCP ports), lists OS End-of-Life cycles (`versions --os`) from `endoflife.date` with a dated offline catalog fallback (`data/eol_catalog.json`), and audits CSV inventories into CSV/JSON/Markdown reports. Our reference audit of NTL's documented fleet (`14` components) flags **10 end-of-life components** (`ESXi 6.5`, `CentOS 7`, `Ubuntu 20.04` on `WMS-DB`/`WMS-APP`, `FortiGate 80D`, `DrayTek Vigor 2860`, dock `Windows 7`/`10`) and **3 Windows Server hosts with undocumented editions** (`DC01`, `DC02`, `SUPER-01`), giving NTL's IT leadership an actionable remediation roadmap.

---

## 1. Contexte métier et enjeux d'exploitation (NTL)

NordTransit Logistics (NTL) exploite un système d'information centralisé à Lille (`192.168.10.0/24`) desservant trois entrepôts (`WH1` `192.168.20.0/24`, `WH2` `192.168.30.0/24`, `WH3` `192.168.40.0/24`) et un cross-dock saisonnier (`CDK` `192.168.50.0/24`).

| Contrainte identifiée | Impact opérationnel | Réponse apportée par `NTL-SysToolbox` |
| :--- | :--- | :--- |
| Amplitude 5h30–18h30 + pics samedi | Fenêtres d'intervention nocturnes très courtes | Contrôles rapides sans agent, automatisables et non intrusifs |
| WMS critique (`WMS-DB` / `WMS-APP`) | Arrêt immédiat des quais en cas de panne MySQL | Module Diagnostic dédié (`SELECT 1`, latence, ressources) + codes retour Zabbix |
| Sauvegardes NAS non vérifiées | Incertitude sur la restaurabilité (RTO/RPO flous) | Module Sauvegarde WMS avec contrôle taille > 0, empreinte **SHA-256** et rapport JSON |
| Équipe IT réduite (4 personnes) | Besoin d'un outil simple, portable et autonome | Menu CLI interactif guidé + manuel DSI court |
| Parc vieillissant et annexes incomplètes | Risque cyber / perte de support éditeur | Module Audit d'obsolescence (scan réseau + API/catalogue EOL + rapport priorisé) |

---

## 2. Architecture logique et répartition par modules

L'application repose sur une architecture modulaire découplée : un point d'entrée unifié ([`main.py`](../main.py) / [`ntl_toolbox/cli.py`](../ntl_toolbox/cli.py)) pilote trois modules métier indépendants qui partagent une configuration centralisée ([`ntl_toolbox/config.py`](../ntl_toolbox/config.py)).

```mermaid
flowchart TD
    USER["Administrateur NTL / Sonde Zabbix"] --> CLI["CLI Unifiée (main.py / ntl_toolbox/cli.py)<br/>Menu interactif + Sous-commandes directes"]

    CLI --> M1["Module 1 : Diagnostic (diagnostic/)<br/>Local + AD/DNS, MySQL, WinRM, SSH"]
    CLI --> M2["Module 2 : Sauvegarde WMS (backup/)<br/>Dump SQL, Export CSV, SHA-256"]
    CLI --> M3["Module 3 : Audit Obsolescence (audit_obsolescence.py)<br/>Scan CIDR, Versions EOL, Audit CSV"]

    M1 --> CORE["Socle commun (ntl_toolbox/config.py)<br/>config.json + .env / NTL_* | Codes retour 0/1/2/3"]
    M2 --> CORE
    M3 --> CORE

    CORE --> OUT1["Sortie JSON structurée<br/>Horodatée UTC ISO 8601 dans outputs/"]
    CORE --> OUT2["Artefacts métier<br/>Dumps .sql.gz, CSV UTF-8 BOM, .sha256"]
    CORE --> OUT3["Code retour système<br/>0 OK | 1 WARN | 2 CRIT | 3 UNKNOWN"]
```

### Répartition de l'équipe projet

| Membre | Rôle | Périmètre technique |
| :--- | :--- | :--- |
| **Julian** | Administrateur Système, Infra & Documentation | Maquette ESXi (`192.168.10.0/24`, `DC01`, `WMS-DB`), intégration globale, DAT + résumé anglais, Manuel DSI, Support de soutenance |
| **Victor** | Développeur Core & Module Diagnostic | Socle `diagnostic/` (services Windows/Linux, métriques `/proc` & `ctypes`, sortie JSON versionnée, contrôles distants AD/DNS, MySQL, WinRM, SSH) |
| **Kilian** | Développeur Sauvegarde & Référent Git | Gouvernance Git (`CONTRIBUTING.md`, `.gitignore`, branches), Module 2 `backup/` (Dump SQL MySQL, export CSV, SHA-256), gestion des secrets `.env` |
| **Jule** | Développeur Audit & Obsolescence | Module 3 `audit_obsolescence.py` (scan IPv4 TTL/TCP, liste versions EOL, API `endoflife.date` + catalogue local, audit CSV & rapport de référence) |

---

## 3. Architecture réseau cible et maquette de test (ESXi)

```mermaid
flowchart LR
    subgraph LAN_SIEGE["Réseau Siège Lille — 192.168.10.0/24 (GW .254)"]
        TB["Poste NTL-TOOLBOX<br/>Windows / Linux<br/>(Python 3 + NTL-SysToolbox)"]
        DC01["DC01 — 192.168.10.10<br/>Windows Server<br/>AD DS / DNS / WinRM"]
        DC02["DC02 — 192.168.10.11<br/>Windows Server<br/>AD / DNS secondaire"]
        WMSDB["WMS-DB — 192.168.10.21<br/>Ubuntu 20.04<br/>MySQL 3306 / SSH 22"]
        WMSAPP["WMS-APP — 192.168.10.22<br/>Ubuntu 20.04"]
        IPBX["IPBX-VM — 192.168.10.40<br/>CentOS 7"]
        SUPER["SUPER-01 — 192.168.10.50<br/>Zabbix (Supervision)"]
    end

    EXT["API Publique<br/>endoflife.date<br/>(HTTPS 443)"]

    TB -- "TCP 53, 88, 389, 445 + WinRM 5985" --> DC01
    TB -- "TCP 53, 88, 389, 445" --> DC02
    TB -- "MySQL TCP 3306 + SSH TCP 22" --> WMSDB
    TB -- "Scan IPv4 ICMP/TCP" --> LAN_SIEGE
    TB -. "HTTPS 443 (secours catalogue local)" .-> EXT
    SUPER -. "Appels CLI + codes retour 0/1/2/3" .-> TB
```

---

## 4. Justification des choix techniques

### 4.1. Langage Python 3.10+ (portabilité Windows & Linux, stdlib prioritaire)
- **Exigence client :** exécutable sous Windows et Linux sans recompilation.
- **Justification :** une seule base de code pour Windows et Linux, reposant en priorité sur la **bibliothèque standard Python** (zéro dépendance obligatoire pour le diagnostic local, la CLI interactive, l'audit d'obsolescence et les tests), complétée par 4 connecteurs optionnels (`pymysql`, `paramiko`, `pywinrm`, `dnspython`).
- **Portabilité totale :** chemins gérés via `pathlib.Path`, encodage UTF-8 forcé, et fallback 100 % Python (ex. dump SQL via `pymysql` si `mysqldump` est absent d'un poste Windows).

### 4.2. Approche sans agent (WinRM & SSH) + diagnostic local
- **Choix retenu :** collecte distante **agentless** via **WinRM** (port `5985`/`5986`, PowerShell `Get-CimInstance`) pour Windows Server et **SSH** (`paramiko`, sonde Python exécutée via `python3 -` sur stdin lisant `/etc/os-release`, `/proc/uptime`, `/proc/stat`, `/proc/meminfo`, `shutil.disk_usage`, `systemctl`) pour Ubuntu, complétée par le diagnostic local (`python3 -m diagnostic`).
- **Justification :** évite de déployer et maintenir un agent tiers sur des serveurs critiques soumis à des fenêtres de maintenance très courtes.

### 4.3. Interface hybride : Menu interactif + Mode commande directe
- **Menu interactif (`python3 main.py`) :** prise en main immédiate par tout technicien DSI avec valeurs par défaut pré-remplies depuis `config/config.json` et gestion propre des interruptions.
- **Sous-commandes directes (`argparse`) :** intégration directe dans Zabbix (`SUPER-01`), cron ou le Planificateur de tâches Windows, avec exploitation des **codes retour** (`0`, `1`, `2`, `3`) et des fichiers JSON horodatés (`--timestamped`).

### 4.4. Fiabilisation des sauvegardes WMS (`backup/` & `wms_backup.py`) et choix MariaDB
- **Choix SGBD sur la maquette (`MariaDB 10.3.39` sur Ubuntu 20.04 `wmsdb`) :** bien que le cahier des charges mentionne MySQL, MariaDB est un fork open-source 100 % compatible au niveau protocole réseau (`TCP 3306`), syntaxe SQL, outils clients (`mysql` / `mysqldump`) et connecteur Python (`pymysql`), avec un déploiement natif sans friction sous Ubuntu 20.04. La base de démonstration **`wms`** comporte **6 tables relationnelles InnoDB** (`entrepots`, `transporteurs`, `produits`, `stock`, `commandes`, `lignes_commande` — **2 509 lignes**).
- **Double moteur SQL (`mysqldump` + fallback `pymysql`) :**
  - `mysqldump --single-transaction --routines --triggers --quick --hex-blob` (cohérence InnoDB à chaud sans bloquer les quais),
  - fallback pur Python (`SHOW CREATE TABLE` + `INSERT`) via `pymysql` si `mysqldump` n'est pas installé sur le poste admin.
- **Intégrité et traçabilité :** contrôle taille > 0 octet, compression `.sql.gz`, empreinte **SHA-256** écrite dans un fichier `.sha256` adjacent, et rapport JSON horodaté.
- **Export CSV métier :** encodage `utf-8-sig` (BOM) et séparateur `;` par défaut pour ouverture directe dans Excel/LibreOffice. Validation stricte du nom de table par regex `^[A-Za-z0-9_]+$` **et** vérification d'existence dans `SHOW TABLES` contre toute injection SQL.

### 4.5. Segmentation Pare-feu (`FW-NTL-01`) & Supervision Zabbix 8.0 LTS (`SUPER-01`)
- **Pare-feu `FW-NTL-01` (pfSense CE 2.7.2 — [`docs/pfsense/Documentation_pfSense_MSPR_NTL.md`](./pfsense/Documentation_pfSense_MSPR_NTL.md)) :** déployé en Router-on-a-Stick 802.1Q (6 VLANs : `VLAN10_SIEGE`, `VLAN20-40` Entrepôts, `VLAN50_CDK`, `VLAN99_ADMIN` avec bastion `ADMIN-CLI-01` = `192.168.99.10`), politique *Default Deny* isolant strictement `WMS-DB`, `IPBX-VM` (CentOS EOL) et `NAS-BCK-01` d'Internet.
- **Supervision Zabbix 8.0 LTS (`infra/zabbix/`) :** serveur déployé sur Debian (`10.5.100.205`) avec `Template App NTL-SysToolbox` consommant directement les JSON horodatés et codes retour des 3 modules, arbre SLA métier (`SI NordTransit Logistics`) et dashboard `Météo des Services NTL`.

---

## 5. Configuration et gestion des secrets

La configuration respecte une séparation stricte entre **paramètres non sensibles** et **secrets**.

### Hiérarchie de priorité (du plus faible au plus fort)
1. Valeurs par défaut intégrées dans `ntl_toolbox/config.py`
2. Fichier `config/config.json` (ou `config.ini` pour `systoolbox.py`, **exclus de Git**)
3. Fichier `.env` local chargé nativement sans dépendance externe (**exclu de Git**, modèle `.env.example` sans secret)
4. Variables d'environnement système (`NTL_DB_BACKUP_PASSWORD`, `NTL_DB_DIAG_PASSWORD`, `NTL_WINRM_PASSWORD`, `NTL_SSH_PASSWORD`, `NTL_SSH_KEY_PATH`, etc.)

### Mesures de sécurité appliquées
- **Zéro secret en dur** dans le dépôt Git (`.gitignore` strict : `.env`, `config.ini`, `config/config.json`, `*.key`, `*.pem`, `backups/`, `exports/`, `*.sql`, `*.sql.gz`, `*.zip`).
- **Protection des processus OS :** lors de l'appel à `mysqldump`, le mot de passe est passé via la variable d'environnement du sous-processus `MYSQL_PWD` (ou un fichier temporaire `0600` supprimé immédiatement dans `wms_backup.py`), invisible dans `ps aux`.
- **Séparation des comptes par moindre privilège :** `ntl_backup` (`SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON wms.*`) pour les sauvegardes, et `ntl_diag` (`SELECT ON wms.*` uniquement) pour le diagnostic, sans aucun droit `DROP`, `INSERT` ni `ALTER`.
- **Masquage des sorties :** `python3 main.py config-check` masque systématiquement tous les mots de passe (`***`) et aucun secret n'est écrit dans les rapports JSON.

---

## 6. Démarche d'audit d'obsolescence (sources et date de validité)

### 6.1. Sources de référence et validité
- **Source primaire en ligne :** API publique **`https://endoflife.date/api/<produit>.json`**.
- **Source secondaire hors-ligne (`data/eol_catalog.json`) :** catalogue local embarqué, **daté au `2026-12-01`**, couvrant également les équipements réseau propriétaires absents d'endoflife.date (**Fortinet FortiGate 80D** et **DrayTek Vigor 2860**). Garantit la résilience de l'audit sur réseau isolé (`--offline`).

### 6.2. Règles de qualification
Par rapport à la date d'exécution (`2026-12-01`) :
- **Obsolète (`CRITICAL`, code `2`)** : date de fin de support standard (`eol`) dépassée.
- **Fin de support sous 90 jours (`WARNING`, code `1`)** : fin de support imminente.
- **Version non trouvée / ambiguë (`WARNING`, code `1`)** : édition/version manquante dans l'inventaire client (cas réel de `DC01`, `DC02` et `SUPER-01` dans l'Annexe C). L'outil ne devine jamais une version manquante.
- **Support actif (`OK`, code `0`)** : fin de support supérieure à 90 jours.

### 6.3. Résultats clés de l'exécution de référence NTL (`outputs/reference/`)
L'exécution réelle de `audit_obsolescence.py` sur les **14 composants** de `data/inventaire_ntl.csv` met en évidence :
- **10 composants obsolètes (`CRITICAL`) :** `ESXI-LILLE-01` (ESXi 6.5, EOL `2022-10-15`), `FW-LILLE-01` (FortiGate 80D, EOL `2022-07-15`), 3× `DrayTek Vigor 2860` (`2021-12-31`), `IPBX-VM` (CentOS 7, EOL `2024-06-30`), `WMS-DB` et `WMS-APP` (Ubuntu 20.04, EOL standard `2025-05-31`), postes quais `Windows 7` (`2020-01-14`) et `Windows 10 22H2` (`2025-10-14`).
- **3 serveurs à qualifier (`WARNING`) :** `DC01`, `DC02` et `SUPER-01` dont l'édition Windows Server n'est pas documentée — action immédiate recommandée via le Module 1 (`diagnostic --target windows`).
- **1 parc supporté (`OK`) :** postes siège `Windows 11 25H2` (EOL `2027-10-12`).

---

## 7. Compromis assumés et perspectives d'évolution

| Sujet | Compromis retenu pour la v1.1 | Risque / Limite | Évolution cible en production NTL |
| :--- | :--- | :--- | :--- |
| **Transport WinRM** | HTTP `5985` + NTLM sur réseau privé `192.168.10.0/24` / `VLAN99_ADMIN` | Chiffrement transport inférieur à TLS | Activer WinRM HTTPS (`5986`) avec certificat PKI interne + Kerberos |
| **Authentification SSH** | Supporte mot de passe `.env` et clé privée `NTL_SSH_KEY_PATH` | Le mot de passe nécessite rotation manuelle | Généraliser les clés Ed25519 dédiées sans mot de passe SSH |
| **Empreinte OS au scan** | Heuristique TTL ICMP + ports TCP courants (sans privilèges root requis) | Estimation indicative (sensible au routage/pare-feu) | Croiser automatiquement le scan avec WinRM/SSH pour obtenir la version exacte |
| **Sauvegarde WMS** | Export logique SQL local + SHA-256 | Ne remplace pas à lui seul une stratégie 3-2-1 externalisée | Coupler avec réplication immuable vers NAS + copie chiffrée externalisée + tests de restauration mensuels |
| **Complétude Annexe C** | Éditions Windows Server marquées `Version non trouvée` plutôt que devinées | Nécessite une première exécution WinRM sur le parc réel | Enrichir automatiquement le CSV d'inventaire à partir des sorties JSON du Module Diagnostic |

---

## 8. Gouvernance Git et validation

- **Branches :** `main` (versions stables balisées `v1.0.0`, `v1.1.0`), `develop` (intégration via Pull Requests), branches `feature/*` et `fix/*` documentées dans `CONTRIBUTING.md`.
- **CI GitHub Actions & Tests automatisés (`unittest`) :** **53 tests unitaires** (`python3 -m unittest discover -v`) exécutés automatiquement sur **Ubuntu** et **Windows** (Python `3.10` & `3.12`), couvrant les services et métriques Windows/Linux, les seuils supervision, la sonde distante Ubuntu SSH, la normalisation PowerShell WinRM, les sauvegardes SQL/CSV (`backup/` et `wms_backup.py`), le SHA-256, la liste des versions EOL, l'audit de référence NTL, les sondes & provisionnement Zabbix 8.0 LTS, la surcharge `.env` et le masquage des secrets.
