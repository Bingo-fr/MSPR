# Trame du Support de Soutenance Orale — MSPR TPRE511 (`NTL-SysToolbox`)

> **Format officiel (Cahier des charges p. 1 & 5) :**
> - **20 minutes** de soutenance orale collective (4 apprenants -> ~5 min par personne)
> - **30 minutes** d'entretien collectif avec le jury (2 évaluateurs externes)
> - **Démonstration technique** de `NTL-SysToolbox` (en direct sur la maquette ESXi + captures en plan B)

---

## Règles de forme pour le diaporama

- **11 diapositives maximum** (concis, dynamique, calibré 20 min).
- **Numéroter toutes les diapositives** (`1/11`, `2/11`, etc.).
- **Charte visuelle sobre** : 2 à 3 couleurs maximum (ex. Bleu marine NTL, Gris ardoise, Vert/Orange/Rouge uniquement pour les statuts OK/WARN/CRIT).
- **Visuels > texte** : privilégier schémas d'architecture, tableaux synthétiques et captures réelles d'exécution plutôt que des paragraphes rédigés.
- **Présentation du projet et de l'équipe dès l'ouverture** (slides 1–2).

---

## Découpage des 11 diapositives & répartition de la parole

| Slide | Titre | Contenu visuel clé | Orateur | Durée |
| :---: | :--- | :--- | :--- | :---: |
| **1** | **Page de garde & Équipe** | Titre `NTL-SysToolbox`, client NordTransit Logistics, les 4 rôles (Julian, Victor, Kilian, Jule) | Julian | 1 min |
| **2** | **Contexte NTL & Problématiques** | Carte 4 sites + Cross-dock, amplitude 5h30–18h30, criticité WMS, 3 besoins clés (diagnostic, sauvegarde, obsolescence) | Julian | 2 min |
| **3** | **Architecture globale, Pare-feu & Maquette ESXi** | Schéma logique + `FW-NTL-01` (pfSense CE 2.7.2, 6 VLANs + `VLAN99_ADMIN`) + `DC01`, `WMS-DB` (MariaDB) & `SUPER-01` (Zabbix 8.0 LTS) | Julian | 2 min |
| **4** | **Socle Core, CLI & Configuration** | Capture du menu interactif (`python3 main.py`), hiérarchie `config/config.json` + `.env`/`NTL_*`, codes retour `0/1/2/3` pour Zabbix | Victor | 2 min 30 |
| **5** | **Module 1 — Diagnostic des services** | Local (Windows/Linux) + distant AD/DNS (`NordTransit.lan`), MariaDB/MySQL `SELECT 1`, WinRM & SSH sans agent + sortie JSON | Victor | 2 min 30 |
| **6** | **Gouvernance Git & Gestion des secrets** | Workflow `main`/`develop`/PR (`CONTRIBUTING.md`, CI Windows+Linux), `.gitignore`, `MYSQL_PWD`, comptes `ntl_backup` & `ntl_diag` | Kilian | 2 min |
| **7** | **Module 2 — Sauvegarde WMS (SQL & CSV)** | Double moteur (`mysqldump` + fallback `pymysql`) sur base `wms` (6 tables), compression `.sql.gz`, intégrité **SHA-256**, export CSV UTF-8 BOM | Kilian | 3 min |
| **8** | **Module 3 — Audit d'obsolescence** | Scan IPv4 (TTL/TCP), commande `versions --os`, approche hybride `endoflife.date` + catalogue hors-ligne `data/eol_catalog.json` | Jule | 2 min 30 |
| **9** | **Exécution de référence NTL (Résultats)** | Chiffres clés de l'audit : **10 obsolètes** (`ESXi 6.5`, `CentOS 7`, `Ubuntu 20.04`, `FortiGate 80D`, `Win7/10`), **3 à qualifier** (`DC01/DC02/SUPER-01`), **1 supporté** | Jule | 2 min 30 |
| **10** | **Démonstration technique en direct** | Lancement `python3 main.py` sur la maquette ESXi + dashboard Zabbix 8.0 LTS (`Météo des Services NTL`) — Plan B : captures | Collectif | (intégrée ou fin) |
| **11** | **Bilan, Compromis & Perspectives** | Limites assumées (WinRM HTTPS/PKI, sauvegarde 3-2-1 externalisée, migration MariaDB/Ubuntu 24.04) + **53 tests CI** + conclusion | Julian (ou collectif) | 1 min |

*(Si la démo live dure ~3–4 min, ajuster les slides 4 à 9 à ~2 min chacune pour tenir exactement dans 20 min chrono !)*

---

## Banque de questions probables du jury (entretien 30 min)

1. **Pourquoi Python plutôt que PowerShell ou Bash ?**  
   -> Exigence de compatibilité **Windows ET Linux** avec une seule base de code, cœur 100 % bibliothèque standard + connecteurs matures (`pywinrm`, `paramiko`, `pymysql`, `dnspython`), et fallback pur Python sans binaire obligatoire.
2. **Pourquoi MariaDB sur `WMS-DB` alors que le sujet parle de MySQL ?**  
   -> MariaDB 10.3 est un fork open-source 100 % compatible protocole/CLI/SQL avec MySQL (`mysql`, `mysqldump`, `pymysql` fonctionnent à l'identique) et s'installe nativement sans friction sur Ubuntu 20.04.
3. **Comment garantissez-vous qu'aucun mot de passe ne fuite dans Git ou sur le serveur ?**  
   -> `.env`, `config.ini` et `config/config.json` exclus via `.gitignore`, surcharge par variables `NTL_*`, `MYSQL_PWD` passé uniquement à l'env du sous-processus (invisible dans `ps aux`), `config-check` qui masque les secrets (`***`), comptes SQL séparés `ntl_backup` et `ntl_diag` au moindre privilège.
4. **Que se passe-t-il si le serveur qui exécute l'audit n'a pas accès à Internet ?**  
   -> L'option `--offline` (et le fallback automatique de `versions`) s'appuie sur `data/eol_catalog.json` (daté `2026-12-01` et sourcé), avec mention explicite de la provenance dans le rapport.
5. **Comment intégrer `NTL-SysToolbox` dans la supervision Zabbix (`SUPER-01`) ?**  
   -> Déploiement clé en main Zabbix 8.0 LTS (`infra/zabbix/`), `UserParameter` dans Zabbix Agent 2 exécutant `ntl_zabbix_probe.py`, extraction JSONPath + codes retour (`0`/`1`/`2`/`3`), arbre SLA métier et dashboard `Météo des Services NTL`.
6. **Pourquoi `DC01`, `DC02` et `SUPER-01` ressortent-ils en `WARNING` dans l'audit de référence ?**  
   -> Parce que l'Annexe C du client indique « édition non précisée » : plutôt que d'inventer une version, l'outil remonte honnêtement l'incertitude et propose de la lever via le Module Diagnostic WinRM.
7. **Votre dump SQL suffit-il pour sécuriser la base WMS en production ?**  
   -> Non : il industrialise l'export logique avec intégrité **SHA-256**, mais doit s'inscrire dans une stratégie complète **3-2-1** (copie immuable hors-ligne / externalisée + tests de restauration périodiques avec RTO/RPO formalisés).
