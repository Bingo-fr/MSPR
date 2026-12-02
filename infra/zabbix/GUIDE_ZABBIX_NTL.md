# Supervision Orientée Service — Zabbix 8.0 LTS & NTL-SysToolbox (`SUPER-01`)

Ce dossier fournit le déploiement clé en main d'un serveur **Zabbix 8.0 LTS** sur **Debian 12 / 13** (remplaçant `SUPER-01` Windows Server de l'Annexe C) intégré nativement aux 3 modules de **NTL-SysToolbox** pour **NordTransit Logistics (MSPR Bloc E6.1)**.

---

## 1. Déploiement en 1 commande sur la VM Debian (`10.5.100.205`)

Depuis votre poste Windows (PowerShell) ou directement dans la console root de la VM Debian :

```bash
curl -fsSL https://raw.githubusercontent.com/Bingo-fr/MSPR/feat/zabbix-ntl-supervision/infra/zabbix/install_zabbix_ntl_debian.sh | bash
```

*(Ou depuis PowerShell sur votre PC relié au réseau ESXi :)*
```powershell
ssh root@10.5.100.205 "curl -fsSL https://raw.githubusercontent.com/Bingo-fr/MSPR/feat/zabbix-ntl-supervision/infra/zabbix/install_zabbix_ntl_debian.sh | bash"
```

### Ce que fait automatiquement [`install_zabbix_ntl_debian.sh`](./install_zabbix_ntl_debian.sh)
1. **Dépôts & Locales** : corrige `/etc/apt/sources.list` (si l'ISO Debian n'avait configuré que le CD-ROM) et génère les locales `fr_FR.UTF-8` et `en_US.UTF-8` pour disposer de l'interface Zabbix en français.
2. **Socle Zabbix 8.0 LTS** : installe **MariaDB**, **Nginx**, **PHP-FPM**, **Zabbix Server MySQL**, **Zabbix Frontend**, **Zabbix Agent 2** (plugin MySQL natif inclus), `fping` et `snmp`.
3. **Base de données & Sécurité** : génère un mot de passe aléatoire fort pour le compte BDD `zabbix`, importe le schéma SQL initial de manière idempotente et sauvegarde les accès locaux dans `/root/.ntl_zabbix_credentials.txt` (`chmod 600`).
4. **Collecteurs ESXi** : active `StartVMwareCollectors=2` et `VMwareCacheSize=32M` dans `/etc/zabbix/zabbix_server.conf`.
5. **Interface Web prête sans assistant manuel** : génère `/etc/zabbix/web/zabbix.conf.php` (fuseau `Europe/Paris`) sur le port HTTP `80` (`http://10.5.100.205/`).
6. **Intégration `NTL-SysToolbox`** : clone l'outil dans `/opt/ntl-systoolbox`, installe [`ntl_systoolbox.conf`](./ntl_systoolbox.conf) dans `/etc/zabbix/zabbix_agent2.d/` et exécute [`provision_zabbix_ntl.py`](./provision_zabbix_ntl.py).

---

## 2. Architecture Zabbix spécialisée NTL créée par API

Le script [`provision_zabbix_ntl.py`](./provision_zabbix_ntl.py) configure automatiquement via l'API JSON-RPC Zabbix 8.0 (`Bearer` token) :

### Groupes d'hôtes (Annexe A & Services)
- **Par site géographique** : `NTL/Siège-Lille`, `NTL/WH1-Lens`, `NTL/WH2-Valenciennes`, `NTL/WH3-Arras`, `NTL/CrossDock-CDK`
- **Par criticité métier** : `NTL/WMS-Critique`, `NTL/AD-DNS`, `NTL/Téléphonie-IPBX`, `NTL/Réseau-VPN`, `NTL/Infra-ESXi-NAS`

### Modèle personnalisé `Template App NTL-SysToolbox`
Rattaché automatiquement au serveur `SUPER-01`, il exploite les sorties JSON horodatées et les codes retour (`0=OK`, `1=WARNING`, `2=CRITICAL`, `3=UNKNOWN`) de [`ntl_zabbix_probe.py`](./ntl_zabbix_probe.py) :

| Clé Maître (`UserParameter`) | Module appelé | Items dépendants JSONPath créés |
|---|---|---|
| `ntl.systoolbox.diagnostic.local` | Module 1 — Diagnostic local | `ntl.diag.exit_code`, `ntl.diag.cpu.pct`, `ntl.diag.mem.pct`, `ntl.diag.disk.pct`, `ntl.diag.services.running`, `ntl.diag.os_version` |
| `ntl.systoolbox.audit.eol` | Module 3 — Audit d'obsolescence (`--offline`) | `ntl.audit.exit_code`, `ntl.audit.total`, `ntl.audit.obsolete`, `ntl.audit.expiring_soon`, `ntl.audit.supported` |
| `ntl.systoolbox.backup.status` | Module 2 — Fraîcheur & SHA-256 dump WMS | `ntl.backup.exit_code`, `ntl.backup.found`, `ntl.backup.age_hours`, `ntl.backup.size_bytes`, `ntl.backup.sha256_valid`, `ntl.backup.message` |
| `ntl.systoolbox.diagnostic.ad_dns` | Module 1 — AD / DNS (`DC01`) | `ntl.remote.ad_dns.exit_code` *(activable dès que `DC01` est en ligne)* |
| `ntl.systoolbox.diagnostic.mysql` | Module 1 — MySQL (`WMS-DB`) | `ntl.remote.mysql.exit_code` *(activable dès que `WMS-DB` est en ligne)* |

### Arbre des Services Métier (SLA) & Dashboard
- **Menu `Services -> Services`** : arbre **`SI NordTransit Logistics (NTL)`** regroupant *WMS Cœur de Métier*, *Sauvegardes Logiques WMS & Intégrité SHA-256*, *Annuaire AD & DNS*, *Téléphonie VoIP IPBX (SPOF)*, *Interconnexion VPN Entrepôts* et *Conformité & Obsolescence du Parc (EOL)*.
- **Menu `Dashboards`** : tableau de bord **`Météo des Services NTL (MSPR E6.1)`** prêt pour la démonstration devant le jury.

---

## 3. Mettre à jour les adresses IP quand vos futures VMs seront prêtes

Les 10 équipements du SI NTL (`WMS-DB`, `WMS-APP`, `DC01`, `DC02`, `IPBX-VM`, `ESXI-LILLE-01`, `FW-LILLE-01`, `RT-WH1-LENS`, `RT-WH2-VALENCIENNES`, `RT-WH3-ARRAS`) sont pré-créés **en état désactivé** afin de ne générer aucune fausse alerte tant que votre maquette n'est pas allumée.

Dès que vous aurez les nouvelles IPs de vos VMs sur ESXi, lancez simplement sur `SUPER-01` :

```bash
python3 /opt/ntl-systoolbox/infra/zabbix/provision_zabbix_ntl.py \
  --password 'VOTRE_MDP_ADMIN_ZABBIX' \
  --set-host-ip WMS-DB=10.5.100.210 \
  --set-host-ip DC01=10.5.100.211
```

Cette commande met à jour leurs interfaces IP et active automatiquement leur supervision.

---

## 4. Durcissement de sécurité post-installation (Obligatoire)

Une fois connecté sur `http://10.5.100.205/` (`Admin` / `zabbix`) :
1. Changez immédiatement le mot de passe du compte web `Admin` (*User settings -> Profile -> Password*).
2. En SSH sur la VM Debian, supprimez l'accès SSH root temporaire et changez les mots de passe système :
   ```bash
   rm -f /etc/ssh/sshd_config.d/00-root.conf
   systemctl restart ssh
   passwd root
   passwd user1
   ```
