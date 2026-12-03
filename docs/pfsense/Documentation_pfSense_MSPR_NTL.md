# Documentation Technique — Installation et Configuration du Pare-Feu pfSense

**MSPR TPRE511 (Bloc E6.1 — ASRBD) : NordTransit Logistics (NTL) — Projet `NTL-SysToolbox`**  
**Établissement :** Pôle Formation UIMM Bourgogne 58-89  
**Équipe projet :** Julian PICQ (Infra, Système & Documentation) · Victor RODRIGUES · Kilian · Jules ORLER  
**Pare-feu déployé :** `FW-NTL-01` — pfSense CE 2.7.2-RELEASE (FreeBSD 14 · 64 bits)  
**Hyperviseur :** VMware ESXi (ou équivalent Proxmox VE) — Topologie Router-on-a-Stick 802.1Q

---

## Executive Summary (English — MSPR Requirement)

As part of the **TPRE511 MSPR** for **NordTransit Logistics (NTL)** — a logistics SME operating a headquarters in Lille, three warehouses (Lens WH1, Valenciennes WH2, Arras WH3) and a seasonal cross-dock — this technical documentation specifies the end-to-end deployment and hardening of the **pfSense CE 2.7.2 (`FW-NTL-01`)** perimeter and inter-VLAN firewall. Designed as a virtualized Router-on-a-Stick (`vmx0` WAN + `vmx1` 802.1Q Trunk VLAN `4095`), `FW-NTL-01` segments the infrastructure into **6 dedicated VLANs** matching NTL's official addressing plan (`192.168.10.0/24` through `192.168.50.0/24` plus an isolated administration VLAN `192.168.99.0/24`). Applying a strict **Default Deny** policy, it isolates critical and end-of-life assets (`WMS-DB` MySQL, `IPBX-VM` CentOS, `NAS-BCK-01`) from Internet exposure while enabling audited, least-privilege administrative flows required by the **`NTL-SysToolbox`** CLI suite (WinRM `5985`, SSH `22`, MySQL `3306`, network inventory scanning, and `endoflife.date` HTTPS API queries).

---

## 1. Contexte NordTransit Logistics (NTL) et Objectifs du Pare-Feu

### 1.1. Enjeux opérationnels de NTL
**NordTransit Logistics (NTL)** exploite un siège social à **Lille**, trois entrepôts (**WH1 Lens**, **WH2 Valenciennes**, **WH3 Arras**) et un **Cross-Dock saisonnier (CDK)** avec des amplitudes horaires serrées (**5h30 – 18h30** + samedi matin) laissant des fenêtres de maintenance quasi exclusivement nocturnes.

Les points critiques identifiés dans le cahier des charges MSPR :
- **Continuité du WMS (`WMS-DB` `192.168.10.21` / `WMS-APP` `192.168.10.22`) :** toute indisponibilité bloque instantanément les quais, l'impression d'étiquettes, les lecteurs RF Wi-Fi et les flux EDI transporteurs.
- **Actifs sensibles et obsolètes :** `IPBX-VM` (`192.168.10.40`) sous **CentOS (EOL)**, `WMS-DB`/`WMS-APP` sous **Ubuntu 20.04 (fin de support standard)** et postes quais sous **Windows 7/10** — nécessitant un confinement réseau strict en attendant leur migration.
- **Intégration de l'outil `NTL-SysToolbox` :** la CLI Python multiplateforme (3 modules : **Diagnostic**, **Sauvegarde WMS**, **Audit d'obsolescence**) doit pouvoir interroger les serveurs centraux (`WinRM 5985`, `SSH 22`, `MySQL 3306`) et scanner les plages NTL depuis une zone d'administration dédiée et tracée, sans ouvrir ces ports au reste du SI.

### 1.2. Rôle de `FW-NTL-01` (pfSense CE 2.7.2)
Dans la maquette d'infrastructure déployée pour la MSPR (émulant et sécurisant le périmètre FortiGate 80D + routeurs DrayTek Vigor 2860), **`FW-NTL-01`** assure :
1. **Le cloisonnement L2/L3 en 6 VLANs 802.1Q** alignés sur l'Annexe A officielle du sujet MSPR.
2. **La politique Default Deny (moindre privilège)** avec journalisation (`LOG`) de tous les flux sensibles et bloqués.
3. **La coupure stricte** entre le poste d'exploitation `NTL-SysToolbox` (`VLAN 99`), les serveurs du siège (`VLAN 10`), les entrepôts/Cross-Dock (`VLANs 20–50`) et le WAN.
4. **Les services réseau socles :** NAT Outbound, DHCP sur les sites distants/Cross-Dock, relais DNS vers `DC01`/`DC02`, NTP et terminaison VPN site-à-site IPsec/WireGuard.

---

## 2. Schémas d'Architecture Réseau Complète et Topologie Hyperviseur

### 2.1. Schéma réseau global NTL (pfSense, 6 VLANs 802.1Q et flux `NTL-SysToolbox`)

![Architecture Réseau MSPR TPRE511 — NordTransit Logistics (pfSense & 6 VLANs)](Schema_Reseau_pfSense_MSPR_NTL.png)

> **Fichiers fournis dans le dossier Drive `pare-feu/` :**
> - `Schema_Reseau_pfSense_MSPR_NTL.png` (HD 2x) et `Schema_Reseau_pfSense_MSPR_NTL.svg` (vectoriel)
> - `Schema_Reseau_pfSense_MSPR_NTL.drawio` (source éditable sur [app.diagrams.net](https://app.diagrams.net))

### 2.2. Topologie des cartes réseau (NICs), vSwitch ESXi / Proxmox et maquette de soutenance

![Topologie Hyperviseur ESXi / Proxmox — Cartes Réseau, vSwitch-NTL et Port Groups](Schema_ESXi_NICs_pfSense_MSPR_NTL.png)

---

## 3. Plan d'Adressage IP, VLANs 802.1Q et Inventaire Complet (Annexes A, B & C)

### 3.1. Découpage en 6 VLANs 802.1Q (aligné Annexe A)

| ID VLAN | Interface pfSense | Sous-interface | Port Group ESXi | Sous-réseau CIDR | Passerelle pfSense | Adressage | Politique WAN | Rôle de la zone |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **N/A** | `WAN` | `vmx0` / `vtnet0` | `VM Network` | `10.5.0.0/16` *(labo)* | `10.5.0.1` *(centre)* | Statique `10.5.100.250/16` | Entrant bloqué (sauf VPN) | Interconnexion Internet, API EOL, VPN S2S |
| **10** | `VLAN10_SIEGE` | `vmx1.10` | `PG-NTL-SIEGE` | `192.168.10.0/24` | `192.168.10.254` | Statique serveurs | DNS 53 (`DC01`/`DC02`) seul ; **0 WAN** sur BDD/IPBX/NAS | Siège social Lille — Services centraux critiques |
| **20** | `VLAN20_WH1` | `vmx1.20` | `PG-NTL-WH1` | `192.168.20.0/24` | `192.168.20.254` | DHCP `.10–.100` | HTTPS `443` (M365/EDI) | Entrepôt WH1 — Lens (émule site distant) |
| **30** | `VLAN30_WH2` | `vmx1.30` | `PG-NTL-WH2` | `192.168.30.0/24` | `192.168.30.254` | DHCP `.10–.100` | HTTPS `443` (M365/EDI) | Entrepôt WH2 — Valenciennes |
| **40** | `VLAN40_WH3` | `vmx1.40` | `PG-NTL-WH3` | `192.168.40.0/24` | `192.168.40.254` | DHCP `.10–.100` | HTTPS `443` (M365/EDI) | Entrepôt WH3 — Arras (étiquettes critique) |
| **50** | `VLAN50_CDK` | `vmx1.50` | `PG-NTL-CDK` | `192.168.50.0/24` | `192.168.50.254` | DHCP `.10–.50` (bail 2h) | Bloqué (WMS seul) | Cross-Dock saisonnier (intérimaires) |
| **99** | `VLAN99_ADMIN` | `vmx1.99` | `PG-NTL-ADMIN` | `192.168.99.0/24` | `192.168.99.254` | Statique uniquement | HTTPS `443` vers `endoflife.date` uniquement | Zone Bastion & exécution `NTL-SysToolbox` |

### 3.2. Inventaire des VMs du Siège Lille et Bastion (Annexe C + Maquette)

| Nom VM | Système d'exploitation | Zone / VLAN | Adresse IP | Passerelle | Rôle & Criticité | Ports requis (`NTL-SysToolbox` & Métier) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`FW-NTL-01`** | FreeBSD 14 — pfSense CE 2.7.2 | WAN + Trunk (4095) | WAN `10.5.100.250` + `.254` | `10.5.0.1` | Pare-feu périmétrique, routage 802.1Q, VPN | WebGUI `443` (V99 seul), NTP `123`, DHCP `67` |
| **`DC01`** | Windows Server | `VLAN10_SIEGE` | `192.168.10.10/24` | `192.168.10.254` | Contrôleur de domaine principal (AD/DNS) | AD/DNS (`53, 88, 389, 445`) + **WinRM `5985`** |
| **`DC02`** | Windows Server | `VLAN10_SIEGE` | `192.168.10.11/24` | `192.168.10.254` | Contrôleur de domaine secondaire (HA) | AD/DNS (`53, 88, 389, 445`) + **WinRM `5985`** |
| **`WMS-DB`** | Linux Ubuntu 20.04 | `VLAN10_SIEGE` | `192.168.10.21/24` | `192.168.10.254` | **Base MySQL WMS critique** (5h30–18h30) | **MySQL `3306`** + **SSH `22`** (0 Internet) |
| **`WMS-APP`** | Linux Ubuntu 20.04 | `VLAN10_SIEGE` | `192.168.10.22/24` | `192.168.10.254` | Serveur d'application métier WMS | HTTP/HTTPS (`80/443`) + **SSH `22`** |
| **`IPBX-VM`** | Linux CentOS *(EOL ⚠)* | `VLAN10_SIEGE` | `192.168.10.40/24` | `192.168.10.254` | Téléphonie IPBX (SPOF appels, **OS EOL**) | SIP `5060` + RTP (confinement strict, 0 WAN) |
| **`SUPER-01`** | Windows Server | `VLAN10_SIEGE` | `192.168.10.50/24` | `192.168.10.254` | Supervision technique Zabbix | Zabbix `10050/10051` + **WinRM `5985`** |
| **`NAS-BCK-01`** | NAS 6 To RAID5 (SAS 10K) | `VLAN10_SIEGE` | `192.168.10.60/24` | `192.168.10.254` | Dépôt sauvegardes SQL/CSV WMS | SFTP `22` / SMB `445` (depuis V99 seul) |
| **`ADMIN-CLI-01`** | Windows / Linux (Python 3) | `VLAN99_ADMIN` | `192.168.99.10/24` | `192.168.99.254` | **Poste Bastion CLI `NTL-SysToolbox`** | Client exclusif Admin + Mod. 1 / 2 / 3 |

---

## 4. Interfaces, Cartes Réseau (NICs) et Commutateur Virtuel (ESXi & Proxmox)

### 4.1. Configuration sous VMware ESXi (PowerEdge R630 / Labo UIMM)
1. **Créer `vSwitch-NTL`** (*Mise en réseau → Commutateurs virtuels → Ajouter*) :
   - **Liaison montante (Uplink) : Aucune** (isolation totale vis-à-vis de `vSwitch0` / WAN).
   - **Sécurité :** Mode promiscuité = *Rejeter*, Modifications MAC = *Rejeter*, Transmissions forgées = *Rejeter*.
2. **Créer les 7 Port Groups sur `vSwitch-NTL`** :
   - **`PG-NTL-TRUNK`** → **VLAN ID `4095`** (*Virtual Guest Tagging*, attaché **exclusivement** à la NIC 2 de `FW-NTL-01`).
   - **`PG-NTL-SIEGE`** (`VLAN 10`), **`PG-NTL-WH1`** (`VLAN 20`), **`PG-NTL-WH2`** (`VLAN 30`), **`PG-NTL-WH3`** (`VLAN 40`), **`PG-NTL-CDK`** (`VLAN 50`), **`PG-NTL-ADMIN`** (`VLAN 99`).
3. **Cartes réseau (NICs) de `FW-NTL-01`** :
   - **Adaptateur réseau 1 (`VMXNET3` → `vmx0`)** : connecté à `VM Network` (`vSwitch0`) → **WAN**.
   - **Adaptateur réseau 2 (`VMXNET3` → `vmx1`)** : connecté à `PG-NTL-TRUNK` (`VLAN 4095`) → **Trunk 802.1Q**.
   - **Toutes les autres VMs (`DC01`, `WMS-DB`, `ADMIN-CLI-01`…)** : **1 seule carte `VMXNET3`** sur leur Port Group dédié (interdiction absolue du multi-homing).

### 4.2. Équivalent sous Proxmox VE (si maquette déployée sur Proxmox)
- **`vmbr0`** (bridge physique relié au réseau labo) → **NIC 1 (`VirtIO` → `vtnet0`)** de `FW-NTL-01` (WAN).
- **`vmbr1`** (bridge interne **sans port esclave physique**, case **VLAN aware** cochée) → **NIC 2 (`VirtIO` → `vtnet1`)** de `FW-NTL-01` (Trunk 802.1Q, laisser le champ *VLAN Tag* vide sur `FW-NTL-01`).
- Sur chaque VM interne (`DC01`, `WMS-DB`, `ADMIN-CLI-01`), attacher une unique NIC `VirtIO` sur `vmbr1` en renseignant son **VLAN Tag** (`10` pour Siège, `99` pour Bastion, `20`–`50` pour sites distants).

---

## 5. Procédure d'Installation Complète de pfSense CE 2.7.2

### 5.1. Création de la VM `FW-NTL-01` et installation ISO
- **Dimensionnement :** 2 vCPU · 2 Go RAM · 20 Go disque (Thin) · OS `FreeBSD 14 (64 bits)` · 2 NICs `VMXNET3` (ou `VirtIO`) · ISO `pfSense-CE-2.7.2-RELEASE-amd64.iso` (Secure Boot désactivé).
- **Installation :** `Accept` → `Install` → clavier `fr.kbd` → partitionnement **`Auto (ZFS)`** → `Stripe` sur `da0` → confirmer `YES` → fin d'installation → `No` (shell) → **`Reboot`** et **démonter l'ISO**.

### 5.2. Assignation des interfaces & VLANs en console FreeBSD (`Option 1`)
Saisir **`1`** (*Assign Interfaces*) dans le menu console pfSense :

```text
Should VLANs be set up now [y|n]? y
Enter the parent interface name: vmx1   | VLAN tag: 10
Enter the parent interface name: vmx1   | VLAN tag: 20
Enter the parent interface name: vmx1   | VLAN tag: 30
Enter the parent interface name: vmx1   | VLAN tag: 40
Enter the parent interface name: vmx1   | VLAN tag: 50
Enter the parent interface name: vmx1   | VLAN tag: 99
Enter the parent interface name: [Entrée]

WAN interface: vmx0
LAN interface: vmx1.99     (VLAN99_ADMIN -> règle Anti-Lockout confinée à l'Admin !)
OPT1: vmx1.10   | OPT2: vmx1.20   | OPT3: vmx1.30   | OPT4: vmx1.40   | OPT5: vmx1.50
Do you want to proceed [y|n]? y
```

### 5.3. Adressage IP console (`Option 2`), Wizard WebGUI et Offloading VMXNET3
1. **Option `2`** (*Set interface(s) IP address*) :
   - `WAN (vmx0)` : `10.5.100.250/16`, passerelle amont `10.5.0.1` *(ou DHCP labo)*.
   - `LAN / VLAN99_ADMIN (vmx1.99)` : `192.168.99.254/24`, passerelle amont `[Entrée]` (aucune), DHCP `n`, conserver HTTPS (`n`).
2. **Accès WebGUI depuis `ADMIN-CLI-01` (`192.168.99.10/24`, GW `.99.254`)** : `https://192.168.99.254` (`admin` / `pfsense` → changer le mot de passe immédiatement).
3. **Setup Wizard :** Hostname `fw-ntl-01`, Domain `NordTransit.lan`, DNS `192.168.10.10` (DC01) & `192.168.10.11` (DC02), Timezone `Europe/Paris`, **DÉCOCHER *Block RFC1918 Private Networks*** sur `WAN` (obligatoire en labo `10.5.0.0/16`).
4. **Optimisation ESXi/Proxmox (`System → Advanced → Networking`) :** cocher impérativement **Disable hardware checksum offload**, **Disable TSO** et **Disable LRO**, puis redémarrer `FW-NTL-01`.

### 5.4. Activation des 6 interfaces VLAN, DHCP, DNS et NTP en WebGUI
- Dans **`Interfaces`** : activer et renommer `LAN` → `VLAN99_ADMIN` (`.99.254/24`), `OPT1` → `VLAN10_SIEGE` (`192.168.10.254/24`), `OPT2` → `VLAN20_WH1` (`.20.254/24`), `OPT3` → `VLAN30_WH2` (`.30.254/24`), `OPT4` → `VLAN40_WH3` (`.40.254/24`), `OPT5` → `VLAN50_CDK` (`.50.254/24`). Laisser **`IPv4 Upstream gateway = None`** sur les 6 VLANs internes.
- **DHCP (`Services → DHCP Server`) :** désactivé sur `VLAN10_SIEGE` et `VLAN99_ADMIN` ; activé sur `VLAN20_WH1`, `VLAN30_WH2`, `VLAN40_WH3` (`.10–.100`, DNS `192.168.10.10` / `192.168.10.11`) et `VLAN50_CDK` (`.10–.50`, bail court 7200s).
- **NTP (`Services → NTP`) :** écoute sur les 6 VLANs internes (`fr.pool.ntp.org` en amont) pour garantir des horodatages JSON/logs cohérents entre `ADMIN-CLI-01`, `DC01`, `WMS-DB` et `SUPER-01`.

---

## 6. Politique de Filtrage : Aliases, Matrice de Flux et Règles pfSense

### 6.1. Aliases recommandés (`Firewall → Aliases`)

| Alias | Type | Valeurs | Rôle |
| :--- | :--- | :--- | :--- |
| `RFC1918_PRIVATE` | Network(s) | `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16` | Bloquer tout rebond inter-VLAN avant une sortie WAN |
| `NTL_DCS` | Host(s) | `192.168.10.10`, `192.168.10.11` | Contrôleurs de domaine `DC01` & `DC02` |
| `NTL_WMS_DB` | Host(s) | `192.168.10.21` | Base MySQL critique `WMS-DB` |
| `NTL_WMS_APP` | Host(s) | `192.168.10.22` | Applicatif `WMS-APP` |
| `NTL_LINUX_SSH` | Host(s) | `192.168.10.21`, `192.168.10.22`, `192.168.10.40`, `192.168.10.60` | Cibles SSH pour `ADMIN-CLI-01` |
| `NTL_WIN_WINRM` | Host(s) | `192.168.10.10`, `192.168.10.11`, `192.168.10.50` | Cibles WinRM (`5985`) pour Module 1 Diagnostic |
| `ADMIN_CLI` | Host(s) | `192.168.99.10` | Poste d'exécution `NTL-SysToolbox` |
| `PORTS_AD_DNS` | Port(s) | `53`, `88`, `123`, `135`, `389`, `445`, `636` | Services Active Directory & DNS |

### 6.2. Matrice de flux synthétique (Politique *Default Deny*)

| Source \ Destination | `VLAN10_SIEGE` (`192.168.10.0/24`) | `VLAN20–40` (WH1–WH3) | `VLAN50_CDK` (Cross-Dock) | `VLAN99_ADMIN` (`192.168.99.10`) | `WAN` (Internet) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`VLAN10_SIEGE`** | Intra-VLAN | Retours stateful | Retours stateful | **Bloqué** | `DC01/DC02` → **DNS 53** seul · **WMS-DB / IPBX / NAS : BLOQUÉ** |
| **`VLAN20–40` (WH1–3)** | `DC01/02` (AD/DNS), `WMS-APP` (`80/443`), `IPBX` (SIP/RTP) · **WMS-DB/NAS BLOQUÉS** | **Inter-entrepôts BLOQUÉ** | **Bloqué** | **Bloqué** | **HTTPS 443** (M365 / Entra ID / EDI) |
| **`VLAN50_CDK`** | `DC01/02` (DNS/AD), `WMS-APP` (`80/443`) uniquement | **Bloqué** | Intra-VLAN | **Bloqué** | **Bloqué** |
| **`VLAN99_ADMIN`** | `WinRM 5985` (Win), `SSH 22` (Linux), `MySQL 3306` (WMS-DB), `SMB/SFTP` (NAS), `AD/DNS`, `ICMP` | Scan EOL (`ICMP/TCP`) + support | Scan EOL (`ICMP/TCP`) | **WebGUI FW :443** | **HTTPS 443** (`endoflife.date` + MAJ Python) |
| **`WAN`** | **Bloqué** | **Bloqué** | **Bloqué** | *(Option VPN IPsec/WG)* | N/A |

### 6.3. Règles clés par onglet (`Firewall → Rules`)

#### Onglet `VLAN99_ADMIN` *(Poste `ADMIN-CLI-01` — `NTL-SysToolbox`)*
| # | Action | Proto | Source | Destination | Port Dest. | Log | Description |
| :-: | :---: | :---: | :--- | :--- | :---: | :-: | :--- |
| 1 | **PASS** | TCP | `ADMIN_CLI` | `VLAN99_ADMIN address` | `443` | **Oui** | Accès exclusif WebGUI pfSense (`192.168.99.254`) |
| 2 | **PASS** | TCP | `ADMIN_CLI` | `NTL_WIN_WINRM` | `5985` | **Oui** | Module 1 Diagnostic — WinRM vers `DC01`, `DC02`, `SUPER-01` |
| 3 | **PASS** | TCP | `ADMIN_CLI` | `NTL_LINUX_SSH` | `22` | **Oui** | Module 1 & 2 — SSH vers `WMS-DB`, `WMS-APP`, `IPBX`, `NAS` |
| 4 | **PASS** | TCP | `ADMIN_CLI` | `NTL_WMS_DB` | `3306` | **Oui** | Module 1 (Diag) & Module 2 (Backup SQL/CSV MySQL) |
| 5 | **PASS** | TCP/UDP | `ADMIN_CLI` | `NTL_DCS` | `PORTS_AD_DNS` | Non | Module 1 — Vérification AD / DNS (`53, 389, 88`) |
| 6 | **PASS** | ICMP | `ADMIN_CLI` | `RFC1918_PRIVATE` | `Echo req` | Non | Module 3 — Découverte réseau & diagnostic |
| 7 | **PASS** | TCP | `ADMIN_CLI` | `!RFC1918_PRIVATE` | `443` | Oui | Module 3 — API `endoflife.date` (HTTPS seul) |
| 8 | **BLOCK** | Any | `any` | `any` | `any` | **Oui** | Default Deny + Log |

#### Onglet `VLAN10_SIEGE` *(Serveurs centraux Lille)*
| # | Action | Proto | Source | Destination | Port Dest. | Log | Description |
| :-: | :---: | :---: | :--- | :--- | :---: | :-: | :--- |
| 1 | **PASS** | TCP/UDP | `NTL_DCS` | `!RFC1918_PRIVATE` | `53` | Oui | Redirecteurs DNS externes pour `DC01` & `DC02` |
| 2 | **PASS** | UDP | `VLAN10_SIEGE net` | `VLAN10_SIEGE address` | `123` | Non | Synchronisation NTP vers pfSense |
| 3 | **BLOCK** | Any | `any` | `any` | `any` | **Oui** | **Zéro sortie WAN** sur `WMS-DB`, `IPBX-VM` (CentOS EOL) & `NAS` |

#### Onglets `VLAN20_WH1`, `VLAN30_WH2`, `VLAN40_WH3` *(et `VLAN50_CDK` sans règle IPBX ni WAN)*
| # | Action | Proto | Source | Destination | Port Dest. | Log | Description |
| :-: | :---: | :---: | :--- | :--- | :---: | :-: | :--- |
| 1 | **PASS** | TCP/UDP | `VLANxx net` | `NTL_DCS` | `PORTS_AD_DNS` | Non | Authentification AD & résolution DNS |
| 2 | **PASS** | TCP | `VLANxx net` | `NTL_WMS_APP` | `80, 443` | Non | Accès applicatif WMS (jamais direct sur `WMS-DB:3306`) |
| 3 | **PASS** | UDP/TCP | `VLANxx net` | `192.168.10.40` | `5060` + RTP | Non | Téléphonie VoIP vers `IPBX-VM` *(WH1–WH3 uniquement)* |
| 4 | **BLOCK** | Any | `VLANxx net` | `RFC1918_PRIVATE` | `any` | **Oui** | Bloque `WMS-DB`, `NAS`, `VLAN99_ADMIN`, WebGUI & autres sites |
| 5 | **PASS** | TCP | `VLANxx net` | `!RFC1918_PRIVATE` | `443` | Non | Accès M365 / Entra ID / EDI en HTTPS uniquement *(sauf CDK)* |
| 6 | **BLOCK** | Any | `any` | `any` | `any` | **Oui** | Default Deny + Log |

---

## 7. Préparation des Cibles de la Maquette (Tâches Infra de Julian)

### 7.1. Serveur `DC01` (`192.168.10.10/24` — Windows Server, VLAN 10)
```powershell
# 1. Configurer l'IP statique sur PG-NTL-SIEGE (192.168.10.10/24, GW 192.168.10.254)
# 2. Promouvoir AD DS + DNS (domaine NordTransit.lan)
# 3. Activer WinRM pour le Module 1 Diagnostic (Victor) :
Enable-PSRemoting -Force
Set-Item WSMan:\localhost\Service\AllowUnencrypted -Value $true   # Uniquement en labo HTTP 5985
Set-Item WSMan:\localhost\Service\Auth\Basic -Value $false
# 4. Restreindre le pare-feu Windows WinRM (5985) au poste Bastion uniquement :
New-NetFirewallRule -DisplayName "WinRM NTL-SysToolbox" -Direction Inbound -Protocol TCP -LocalPort 5985 -RemoteAddress 192.168.99.10 -Action Allow
```

### 7.2. Serveur `WMS-DB` (`192.168.10.21/24` — Ubuntu 20.04, MariaDB compatible MySQL, VLAN 10)
```bash
# 1. Installation MariaDB (compatible MySQL) + SSH + UFW
sudo apt update && sudo apt install -y mariadb-server openssh-server ufw

# 2. Autoriser les connexions distantes MariaDB (pour Diagnostic & Sauvegarde)
sudo sed -i 's/^\s*bind-address.*/bind-address = 0.0.0.0/' /etc/mysql/mariadb.conf.d/50-server.cnf
sudo systemctl enable --now mariadb && sudo systemctl restart mariadb

# 3. Import du schéma WMS (6 tables, 2 509 lignes) & comptes moindre privilège (NE JAMAIS HARDCODER DE MOT DE PASSE)
sudo mysql < infra/init_wms_db.sql
sudo mysql -e "
CREATE USER IF NOT EXISTS 'ntl_backup'@'192.168.99.10' IDENTIFIED BY '<MOT_DE_PASSE_BACKUP>';
GRANT SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON wms.* TO 'ntl_backup'@'192.168.99.10';
CREATE USER IF NOT EXISTS 'ntl_diag'@'192.168.99.10' IDENTIFIED BY '<MOT_DE_PASSE_DIAG>';
GRANT SELECT ON wms.* TO 'ntl_diag'@'192.168.99.10';
FLUSH PRIVILEGES;"

# 4. Défense en profondeur : pare-feu hôte UFW sur WMS-DB
sudo ufw default deny incoming && sudo ufw default allow outgoing
sudo ufw allow from 192.168.99.10 to any port 3306 proto tcp comment 'NTL-SysToolbox MariaDB'
sudo ufw allow from 192.168.99.10 to any port 22   proto tcp comment 'NTL-SysToolbox SSH'
sudo ufw allow from 192.168.10.22 to any port 3306 proto tcp comment 'WMS-APP'
sudo ufw enable
```

---

## 8. Plan de Tests de Validation (Soutenance Jury) & Dépannage

| # | Scénario de test | Source | Commande / Action | Attendu | Preuve logs pfSense |
| :-: | :--- | :--- | :--- | :---: | :--- |
| **T01** | Accès WebGUI pfSense autorisé | `ADMIN-CLI-01` (V99) | `https://192.168.99.254` | **PASS** | Pass TCP 443 sur `VLAN99_ADMIN` |
| **T02** | Accès WebGUI pfSense interdit | Client `WH1` (V20) | `curl -k https://192.168.20.254` | **BLOCK** | Block + Log rouge `VLAN20_WH1` |
| **T03** | Module 1 — Diagnostic WinRM AD/DNS | `ADMIN-CLI-01` (V99) | `nc -zv 192.168.10.10 5985` + CLI Mod. 1 | **PASS** | Pass TCP 5985 (`VLAN99_ADMIN`) |
| **T04** | Module 1 — Diagnostic SSH Ubuntu | `ADMIN-CLI-01` (V99) | `ssh user@192.168.10.21` + CLI Mod. 1 | **PASS** | Pass TCP 22 (`VLAN99_ADMIN`) |
| **T05** | Module 2 — Backup SQL/CSV `WMS-DB` | `ADMIN-CLI-01` (V99) | `mysqldump -h 192.168.10.21 -u ntl_backup -p wms` | **PASS** | Pass TCP 3306 (`VLAN99_ADMIN`) |
| **T06** | Module 3 — Requête API EOL | `ADMIN-CLI-01` (V99) | `curl -I https://endoflife.date/api/ubuntu.json` | **PASS** | Pass TCP 443 vers WAN |
| **T07** | Tentative d'accès Entrepôt → `WMS-DB` | Client `WH1` (V20) | `nc -zv -w 3 192.168.10.21 3306` | **BLOCK** | **Block + Log rouge** `VLAN20_WH1` |
| **T08** | Isolation WAN de `WMS-DB` & `IPBX-VM` | `WMS-DB` (V10) | `curl -I --max-time 3 https://google.com` | **BLOCK** | **Block + Log rouge** `VLAN10_SIEGE` |
| **T09** | Cloisonnement inter-entrepôts | Client `WH1` (V20) | `ping -c 2 192.168.30.10` | **BLOCK** | **Block + Log rouge** `VLAN20_WH1` |
| **T10** | Sauvegarde configuration pfSense | `ADMIN-CLI-01` (V99) | `Diagnostics → Backup & Restore` (XML chiffré) | **PASS** | Export `config-fw-ntl-01.xml` stocké |

### Checklist Dépannage Express (4 pièges classiques)
1. **Pas d'accès WAN / `endoflife.date` :** vérifier que *Block private networks (RFC1918)* est bien **décoché** sur `Interfaces → WAN`.
2. **Aucun ping inter-VLAN :** vérifier `PG-NTL-TRUNK` = VLAN **`4095`** sur ESXi (ou *VLAN aware* coché sur `vmbr1` Proxmox).
3. **WinRM (`5985`) ou MySQL (`3306`) en timeout :** vérifier `Disable hardware checksum / TSO / LRO` dans pfSense + règle pare-feu hôte Windows/UFW + `bind-address = 0.0.0.0`.
4. **Sauvegarde avant soutenance :** prendre un **snapshot ESXi/Proxmox** de `FW-NTL-01`, `DC01` et `WMS-DB` dès que les tests `T01` à `T10` sont au vert.
