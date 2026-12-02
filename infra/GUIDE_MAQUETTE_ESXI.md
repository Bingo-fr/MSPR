# Guide de Déploiement de la Maquette ESXi — NordTransit Logistics (MSPR TPRE511)

> **Responsable maquette :** Julian (Administrateur Système, Infrastructure & Documentation)  
> **Hyperviseur cible :** VMware ESXi du Pôle Formation (`https://10.5.1.201/ui/#/login`)

---

## 1. Architecture réseau de la maquette (Annexe A)

Pour reproduire fidèlement le siège social de **NordTransit Logistics (Lille)** sans perturber le réseau du centre :

| Élément ESXi | Paramètre recommandé |
| :--- | :--- |
| **vSwitch dédié** | `vSwitch-NTL` (isolé, ou raccordé via un routeur/pfSense si accès Internet requis pour APT/API EOL) |
| **Port Group** | `PG-NTL-SIEGE` (VLAN dédié au groupe) |
| **Sous-réseau** | `192.168.10.0/24` |
| **Passerelle** | `192.168.10.254` |
| **Serveur DNS interne** | `192.168.10.10` (`DC01`) |
| **Nom de domaine AD** | `NordTransit.lan` |

---

## 2. Inventaire des VMs de la maquette

| VM | OS | IP statique | Rôle dans la maquette | Priorité |
| :--- | :--- | :--- | :--- | :---: |
| **`NTL-DC01`** | Windows Server (2019/2022) | `192.168.10.10/24` | AD DS (`NordTransit.lan`), DNS, cible WinRM (port 5985) | **Obligatoire** |
| **`NTL-WMS-DB`** | Ubuntu 20.04 LTS | `192.168.10.21/24` | Base MySQL `ntl_wms`, SSH (port 22), cible sauvegarde SQL/CSV | **Obligatoire** |
| **`NTL-TOOLBOX`** | Windows 10/11 ou Ubuntu 22.04 | `192.168.10.100/24` | Poste d'exécution de `NTL-SysToolbox` (tests + démo jury) | **Recommandée** |
| `NTL-WMS-APP` | Ubuntu 20.04 LTS | `192.168.10.22/24` | Complément réalisme scan réseau / obsolescence | Optionnelle |
| `NTL-IPBX` | CentOS 7 (ou Alpine/Debian simulé) | `192.168.10.40/24` | Permet de démontrer un hôte obsolète détecté au scan Nmap | Optionnelle |
| `NTL-DC02` | Windows Server | `192.168.10.11/24` | Redondance AD/DNS | Optionnelle |

---

## 3. Procédure pas-à-pas

### Étape A — Configuration de `NTL-DC01` (`192.168.10.10`)
1. Configurer l'IP fixe `192.168.10.10/24`, passerelle `192.168.10.254`, DNS `127.0.0.1`.
2. Installer les rôles **AD DS** et **DNS**, puis promouvoir le serveur en contrôleur de domaine de la nouvelle forêt `NordTransit.lan`.
3. Ajouter les enregistrements DNS A de la maquette (`wms-db.NordTransit.lan` -> `192.168.10.21`).
4. Copier [`setup_dc01_winrm.ps1`](./setup_dc01_winrm.ps1) sur `DC01` et exécuter en PowerShell Administrateur :
   ```powershell
   Set-ExecutionPolicy Bypass -Scope Process -Force
   .\setup_dc01_winrm.ps1 -AllowedSubnet "192.168.10.0/24"
   ```

### Étape B — Configuration de `NTL-WMS-DB` (`192.168.10.21`)
1. Installer Ubuntu 20.04 Server avec IP statique `192.168.10.21/24`, passerelle `192.168.10.254`, DNS `192.168.10.10`.
2. Copier [`setup_wms_db_ubuntu.sh`](./setup_wms_db_ubuntu.sh) et [`init_wms_db.sql`](./init_wms_db.sql) sur `WMS-DB`.
3. Exécuter (en fournissant le mot de passe choisi par l'équipe sans le laisser dans l'historique) :
   ```bash
   sudo bash setup_wms_db_ubuntu.sh
   ```
4. Vérifier que les ports `22` et `3306` répondent depuis le poste `NTL-TOOLBOX`.

### Étape C — Validation depuis le poste d'exploitation `NTL-TOOLBOX`
```bash
cp config/config.example.json config/config.json
cp .env.example .env
# Renseigner les mots de passe dans .env (jamais commité)
python3 main.py config-check
python3 main.py diagnostic --target all --timestamped
python3 main.py backup --timestamped dump
python3 main.py backup --timestamped export-csv --table expeditions
python3 main.py audit scan --cidr 192.168.10.0/24 --output outputs/inventaire_scan.csv
```

### Étape D — Captures à prévoir pour la soutenance (Plan B démo)
- Capture ESXi montrant les VMs allumées et le réseau `192.168.10.0/24`.
- Capture de `python3 main.py` (menu interactif + exécution réelle des 3 modules sur `DC01` et `WMS-DB`).
- Capture des fichiers générés dans `outputs/` et `backups/` (JSON horodatés, `.sql.gz`, `.sha256`, `.csv`, rapport d'obsolescence).
