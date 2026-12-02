# Dossier Technique et Fonctionnel (DAT) — NTL-SysToolbox

> **Projet :** MSPR TPRE511 — Bloc E6.1 (*Concevoir et tester des solutions applicatives*)  
> **Client :** NordTransit Logistics (NTL) — Domaine AD : `NordTransit.lan` — Siège social Lille & Entrepôts WH1 (Lens), WH2 (Valenciennes), WH3 (Arras), Cross-dock (CDK)  
> **Dépôt Git :** `https://github.com/Bingo-fr/MSPR`  
> **Équipe projet :** Julian (Infra & Documentation), Victor (Core & Module Diagnostic), Kilian (Module Sauvegarde & Référent Git), Jule (Module Audit d'obsolescence)  
> **Établissement :** UIMM Pôle Formation Bourgogne 58-89  
> **Version du livrable :** `v1.0.0` — Date de référence : `2026-12-01`

---

## Executive Summary (English)

**NordTransit Logistics (NTL)** is a regional logistics SME operating a headquarters in Lille, three warehouses (Lens, Valenciennes, Arras), and a seasonal cross-dock with 240 to 300 staff and a compact 4-person IT team. Daily operations run continuously from **05:30 to 18:30**, leaving narrow nocturnal maintenance windows and making the centralized **Warehouse Management System (WMS)** and its MySQL database (`WMS-DB`) mission-critical. Any unplanned outage immediately halts dock reception, label printing, RF scanning, and carrier EDI exchanges across all four sites.

To address NTL's operational risks—partial technical monitoring, unverified script-based backups, and undocumented hardware/OS obsolescence—our team designed, developed, and tested **NTL-SysToolbox**, a cross-platform (**Windows & Linux**) Python command-line utility delivered in a structured Git repository.

The tool combines an **interactive CLI menu** (for daily IT administration) with **direct non-interactive commands** returning **Nagios/Zabbix-compatible exit codes** (`0=OK`, `1=WARNING`, `2=CRITICAL`, `3=UNKNOWN`), human-readable tables, and **ISO-8601 timestamped JSON archives**. It exposes three decoupled modules over a shared core (YAML configuration with `NTL_*` environment variable overrides and strict secret isolation):

1. **Diagnostic Module:** Validates Active Directory / DNS availability on domain controllers (`DC01`/`DC02`), tests authenticated MySQL WMS health (`SELECT 1`, latency, uptime), and collects OS version, uptime, CPU, RAM, and disk utilization remotely without local agents via **WinRM** (Windows Server) and **SSH** (Ubuntu).
2. **WMS Backup Module:** Guarantees logical backup existence, integrity, and traceability via timestamped SQL dumps (`.sql`/`.sql.gz`, supporting `mysqldump`, remote SSH+SFTP, and a pure-Python `PyMySQL` fallback) and targeted Excel-compatible CSV table exports, each sealed with a **SHA-256** checksum and JSON manifest.
3. **Obsolescence Audit Module:** Performs CIDR network discovery with OS fingerprinting (`Nmap` with pure-Python TCP fallback), queries OS End-of-Life cycles from the `endoflife.date` REST API with a dated offline reference catalog fallback, and audits CSV inventories into actionable JSON/CSV/Markdown reports. Our reference audit of NTL's documented fleet (`14` components as of `2026-12-01`) flags **10 end-of-life components** (including `ESXi 6.5`, `CentOS 7` on `IPBX-VM`, `Ubuntu 20.04` on `WMS-DB`/`WMS-APP`, `FortiGate 80D`, `DrayTek Vigor 2860`, and dock `Windows 7`/`10` terminals) and **3 Windows Server hosts with undocumented editions** (`DC01`, `DC02`, `SUPER-01`), providing NTL's IT leadership with an immediate, prioritized remediation roadmap.

---

## 1. Contexte métier et enjeux d'exploitation (NTL)

NordTransit Logistics (NTL) exploite un système d'information centralisé à Lille (`192.168.10.0/24`) desservant trois entrepôts (`WH1` `192.168.20.0/24`, `WH2` `192.168.30.0/24`, `WH3` `192.168.40.0/24`) et un cross-dock saisonnier (`CDK` `192.168.50.0/24`).

| Contrainte identifiée | Impact opérationnel | Réponse apportée par `NTL-SysToolbox` |
| :--- | :--- | :--- |
| Amplitude 5h30–18h30 + pics samedi | Fenêtres d'intervention nocturnes très courtes | Contrôles rapides sans agent, automatisables et non intrusifs |
| WMS critique (`WMS-DB` / `WMS-APP`) | Arrêt immédiat des quais en cas de panne MySQL | Module Diagnostic dédié (`SELECT 1`, latence, ressources) + codes retour Zabbix |
| Sauvegardes NAS non vérifiées | Incertitude sur la restaurabilité (RTO/RPO flous) | Module Sauvegarde WMS avec contrôle taille > 0, empreinte **SHA-256** et manifeste JSON |
| Équipe IT réduite (4 personnes) | Besoin d'un outil simple, portable et autonome | Menu CLI interactif guidé + documentation courte DSI |
| Parc vieillissant et annexes incomplètes | Risque cyber / perte de support éditeur | Module Audit d'obsolescence (scan réseau + API/catalogue EOL + rapport priorisé) |

---

## 2. Architecture logique et répartition par modules

L'application repose sur une architecture modulaire en couches : une interface CLI unifiée pilote trois modules métier indépendants qui partagent un socle technique commun (`core/`).

```mermaid
flowchart TD
    USER["Administrateur NTL / Sonde Zabbix"] --> CLI["Interface CLI (cli.py)<br/>Menu interactif (questionary) + Sous-commandes (Typer)"]

    CLI --> M1["Module 1 : Diagnostic<br/>(modules/diagnostic.py)<br/>AD/DNS, MySQL, WinRM, SSH"]
    CLI --> M2["Module 2 : Sauvegarde WMS<br/>(modules/backup.py)<br/>Dump SQL, Export CSV, SHA-256"]
    CLI --> M3["Module 3 : Audit Obsolescence<br/>(modules/obsolescence.py)<br/>Scan CIDR, API/Catalogue EOL, Audit CSV"]

    M1 --> CORE["Socle commun (core/)<br/>config.py (YAML + .env/NTL_*) | logger.py | result.py"]
    M2 --> CORE
    M3 --> CORE

    CORE --> OUT1["Sortie lisible humaine<br/>Tableaux Rich dans le terminal"]
    CORE --> OUT2["Sortie structurée JSON<br/>Horodatée ISO 8601 dans outputs/"]
    CORE --> OUT3["Code retour système<br/>0 OK | 1 WARN | 2 CRIT | 3 UNKNOWN"]
```

### Répartition de l'équipe projet

| Membre | Rôle | Périmètre technique |
| :--- | :--- | :--- |
| **Julian** | Administrateur Système, Infra & Documentation | Maquette ESXi (`192.168.10.0/24`, `DC01`, `WMS-DB`), DAT + résumé anglais, Manuel DSI, Support de soutenance |
| **Victor** | Développeur Core & Module Diagnostic | Architecture CLI (`typer`/`questionary`), parseur YAML+Env, objet `ModuleResult`, Module 1 (AD/DNS, MySQL, WinRM, SSH) |
| **Kilian** | Développeur Sauvegarde & Référent Git | Gouvernance Git (branches, `.gitignore`, tags), Module 2 (Dump SQL, export CSV, SHA-256), gestion des secrets `.env` |
| **Jule** | Développeur Audit & Obsolescence | Module 3 (Scan réseau/OS `nmap`+fallback, API `endoflife.date` + catalogue local, audit CSV & rapport de référence) |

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
    TB -- "MySQL TCP 3306 + SSH/SFTP TCP 22" --> WMSDB
    TB -- "Scan TCP / Nmap" --> LAN_SIEGE
    TB -. "HTTPS 443 (secours catalogue local)" .-> EXT
    SUPER -. "Appels CLI + codes retour 0/1/2" .-> TB
```

---

## 4. Justification des choix techniques

### 4.1. Langage Python 3 (portabilité Windows & Linux)
- **Exigence client :** exécutable sous Windows et Linux sans recompilation.
- **Justification :** Python 3.10+ est nativement disponible sous Ubuntu et trivial à déployer sur Windows Server / Windows 11. Son écosystème réseau et système (`pywinrm`, `paramiko`, `PyMySQL`, `dnspython`, `requests`, `python-nmap`) évite de maintenir deux bases de code distinctes (PowerShell vs Bash).
- **Portabilité totale :** gestion des chemins exclusivement via `pathlib.Path`, encodage UTF-8 forcé, et présence de modes de secours 100 % Python (ex. dump SQL via `PyMySQL` si `mysqldump` n'est pas installé sur un poste Windows ; scan TCP natif si `nmap` est absent).

### 4.2. Approche sans agent (WinRM & SSH) vs agents locaux
- **Choix retenu :** collecte distante **agentless** via **WinRM** (port `5985`/`5986`, PowerShell `Get-CimInstance`) pour Windows Server et **SSH** (`paramiko`, lecture `/etc/os-release`, `/proc/uptime`, `/proc/stat`, `free`, `df`) pour Ubuntu.
- **Justification :** évite d'installer, maintenir et mettre à jour un agent propriétaire supplémentaire sur des serveurs de production critiques soumis à des fenêtres de maintenance nocturnes très courtes.

### 4.3. Interface hybride : Menu interactif + Mode commande directe
- **`questionary` + `rich` :** garantit une prise en main immédiate pour le technicien support ou l'alternant via un menu guidé demandant les arguments nécessaires avec valeurs par défaut pré-remplies depuis `config.yaml`.
- **`Typer` (sous-commandes directes) :** permet au serveur de supervision (`SUPER-01` / Zabbix) ou à une tâche planifiée (cron / Planificateur Windows) d'exécuter un contrôle ou une sauvegarde sans interaction humaine, en exploitant directement le **code retour** (`0`, `1`, `2`, `3`) et la sortie `--json`.

### 4.4. Fiabilisation des sauvegardes WMS
- **Triple backend (`auto`, `mysqldump`, `ssh`, `python`) :**
  - `mysqldump` local avec `--single-transaction` (cohérence InnoDB à chaud sans bloquer les quais !),
  - `ssh` (exécution de `mysqldump` sur `WMS-DB` + transfert chiffré SFTP),
  - `python` (export logique `SHOW CREATE TABLE` + `INSERT` via `PyMySQL`, garantissant le fonctionnement même sur un poste Windows vierge).
- **Contrôle d'intégrité et traçabilité :** vérification systématique de la présence et taille > 0 octet, calcul de l'empreinte **SHA-256** écrite dans un fichier `.sha256` adjacent, et journalisation JSON horodatée.
- **Export CSV métier :** encodage `utf-8-sig` (BOM) et séparateur `;` par défaut pour une ouverture directe sans problème d'accents dans Microsoft Excel et LibreOffice Calc. Validation stricte du nom de table par liste blanche (`SHOW TABLES` + regex `^[A-Za-z0-9_]+$`) contre toute injection SQL.

---

## 5. Configuration et gestion des secrets

La configuration respecte une séparation stricte entre **paramètres non sensibles** et **secrets**.

### Hiérarchie de priorité (du plus faible au plus fort)
1. Valeurs par défaut intégrées dans `core/config.py`
2. Fichier `config.yaml` (copié depuis `config.yaml.example`, **exclu de Git**)
3. Fichier `.env` local chargé par `python-dotenv` (**exclu de Git**, modèle `.env.example` sans valeur réelle)
4. Variables d'environnement système (`NTL_DB_PASSWORD`, `NTL_WINRM_PASSWORD`, `NTL_SSH_PASSWORD`, `NTL_SSH_KEY_PATH`, `NTL_DB_HOST`, etc.)

### Mesures de sécurité appliquées
- **Zéro secret en dur** dans le dépôt Git (vérifié via `.gitignore` strict : `.env`, `config.yaml`, `*.key`, `*.pem`).
- **Protection des processus OS :** lors de l'appel à `mysqldump`, le mot de passe est transmis via la variable d'environnement du sous-processus `MYSQL_PWD` (ou un fichier temporaire `chmod 600` supprimé immédiatement en mode SSH), afin qu'il n'apparaisse jamais dans `ps aux`.
- **Moindre privilège SQL :** le compte dédié `ntl_toolbox` ne dispose que des privilèges nécessaires à la lecture et au dump logique (`SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT, PROCESS`), sans droit `DROP`, `INSERT` ni `ALTER`.
- **Saisie masquée :** en mode interactif, tout mot de passe saisi manuellement est masqué via `questionary.password` et n'est jamais écrit dans les logs ni dans les rapports JSON.

---

## 6. Démarche d'audit d'obsolescence (sources et date de validité)

### 6.1. Sources de référence et validité
- **Source primaire en ligne :** API publique communautaire maintenue et vérifiée **`https://endoflife.date/api/<produit>.json`**, agrégeant les calendriers officiels des éditeurs (Canonical, Microsoft, Red Hat/CentOS, VMware/Broadcom, Oracle).
- **Source secondaire hors-ligne (`data/eol_catalog.json`) :** catalogue local embarqué, **daté au `2026-12-01`**, couvrant également les équipements réseau propriétaires absents d'endoflife.date (bulletins officiels **Fortinet Product Life Cycle** pour FortiGate 80D et **DrayTek Product Life Cycle** pour Vigor 2860). Ce mécanisme garantit la résilience de l'audit même sur un réseau isolé sans sortie Internet.

### 6.2. Règles de qualification
Par rapport à la date d'exécution (`2026-12-01`), chaque composant est classé selon un seuil configurable (`warning_months: 6`) :
- 🔴 **OBSOLÈTE (`CRITICAL`, code `2`)** : date de fin de support standard (`eol`) dépassée. Lorsque un support étendu payant (`extendedSupport` / ESM / ESU) existe encore, il est explicitement signalé dans la recommandation.
- 🟠 **FIN DE VIE IMMINENTE (`WARNING`, code `1`)** : fin de support prévue dans moins de 6 mois.
- 🟡 **À PRÉCISER / NON IDENTIFIÉ (`WARNING`, code `1`)** : édition/version manquante dans l'inventaire client (cas réel de `DC01`, `DC02` et `SUPER-01` dans l'Annexe C du cahier des charges).
- 🟢 **SUPPORTÉ (`OK`, code `0`)** : fin de support supérieure à 6 mois.

### 6.3. Résultats clés de l'exécution de référence NTL (`outputs/reference/`)
L'exécution réelle sur les **14 composants** recensés dans les Annexes A, B et C met en évidence :
- **10 composants obsolètes (`CRITICAL`) :** `ESXI-LILLE-01` (ESXi 6.5, EOL `2022-10-15`), `FW-LILLE-01` (FortiGate 80D, EOL `2022-07-15`), 3× `DrayTek Vigor 2860` (`2021-12-31`), `IPBX-VM` (CentOS 7, EOL `2024-06-30`), `WMS-DB` et `WMS-APP` (Ubuntu 20.04, support standard terminé le `2025-05-31`, ESM jusqu'en `2030-04-23`), postes quais `Windows 7` (`2020-01-14`) et `Windows 10 22H2` (`2025-10-14`).
- **3 serveurs à qualifier (`WARNING`) :** `DC01`, `DC02` et `SUPER-01` dont l'édition Windows Server n'est pas documentée — action immédiate recommandée via le Module 1 (`diagnostic windows`).
- **1 parc supporté (`OK`) :** postes siège `Windows 11 25H2` (EOL `2027-10-12`).

---

## 7. Compromis assumés et perspectives d'évolution

| Sujet | Compromis retenu pour la v1.0 | Risque / Limite | Évolution cible en production NTL |
| :--- | :--- | :--- | :--- |
| **Transport WinRM** | HTTP `5985` + NTLM sur réseau privé `192.168.10.0/24` (maquette) | Chiffrement transport inférieur à TLS | Activer WinRM HTTPS (`5986`) avec certificat émis par une PKI interne + Kerberos |
| **Authentification SSH** | Supporte mot de passe `.env` et clé privée `NTL_SSH_KEY_PATH` | Le mot de passe nécessite rotation manuelle | Généraliser les clés Ed25519 dédiées sans mot de passe SSH |
| **OS Fingerprinting Nmap** | Option `-O` utilisée si exécuté en `root` ; sinon bascule `-sT -sV` + heuristique bannières | Précision moindre sans privilèges élevés | Lancer le scan planifié depuis un compte dédié avec `CAP_NET_RAW` ou croiser avec WinRM/SSH |
| **Sauvegarde WMS** | Export logique SQL local + SHA-256 | Ne remplace pas à lui seul une stratégie 3-2-1 externalisée | Coupler avec réplication immuable vers NAS + copie chiffrée externalisée (Azure Blob / site distant) + tests de restauration mensuels |
| **Complétude Annexe C** | Éditions Windows Server marquées `À PRÉCISER` plutôt que devinées | Nécessite une première exécution WinRM sur le parc réel | Enrichir automatiquement le CSV d'inventaire à partir des sorties JSON du Module Diagnostic |

---

## 8. Gouvernance Git et validation

- **Branches :** `main` (versions stables balisées), `develop` (intégration), branches de fonctionnalités isolées (`feature/core-cli`, `feature/module-diagnostic`, `feature/module-backup`, `feature/module-obsolescence`, `feature/infra-docs`).
- **Versions balisées :** tag sémantique `v1.0.0`.
- **Tests automatisés (`pytest`) :** 13 tests unitaires couvrant la surcharge de configuration, les codes retour supervision, le parsing des métriques Linux, les mocks AD/DNS/MySQL, le dump SQL compressé avec vérification SHA-256, la protection anti-injection SQL sur l'export CSV, la normalisation EOL et l'audit complet de l'inventaire NTL.
