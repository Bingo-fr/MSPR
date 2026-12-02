# Rapport d'Audit d'Obsolescence — NordTransit Logistics (NTL)

- **Date de référence de l'audit :** `2026-12-01`
- **Inventaire analysé :** `inventaire_ntl.csv` (14 composants)
- **Seuil d'alerte fin de vie imminente :** `< 6 mois`

## 1. Synthèse exécutive

| Catégorie | Nombre | Statut supervision |
| :--- | :---: | :---: |
| 🔴 **Obsolètes (EOL dépassée)** | **10** | `CRITICAL (2)` |
| 🟠 **Fin de vie imminente (< 6 mois)** | **0** | `WARNING (1)` |
| 🟡 **Version non précisée / à auditer** | **3** | `WARNING (1)` |
| 🟢 **Supportés** | **1** | `OK (0)` |

## 2. Inventaire détaillé et qualification EOL

| Composant | IP / Plage | Site | OS & Version | Fin de vie (EOL) | Support étendu | Qualification | Criticité |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- | :---: |
| **ESXI-LILLE-01** | `192.168.10.2` | Siège (Lille) | esxi `6.5` | `2022-10-15` | — | 🔴 OBSOLÈTE (EOL dépassée) | Critique |
| **FW-LILLE-01** | `192.168.10.254` | Siège (Lille) | fortigate `80D` | `2022-07-15` | — | 🔴 OBSOLÈTE (EOL dépassée) | Critique |
| **RT-WH1-01** | `192.168.20.254` | Entrepôt WH1 (Lens) | draytek-vigor `2860` | `2021-12-31` | — | 🔴 OBSOLÈTE (EOL dépassée) | Élevée |
| **RT-WH2-01** | `192.168.30.254` | Entrepôt WH2 (Valenciennes) | draytek-vigor `2860` | `2021-12-31` | — | 🔴 OBSOLÈTE (EOL dépassée) | Élevée |
| **RT-WH3-01** | `192.168.40.254` | Entrepôt WH3 (Arras) | draytek-vigor `2860` | `2021-12-31` | — | 🔴 OBSOLÈTE (EOL dépassée) | Élevée |
| **IPBX-VM** | `192.168.10.40` | Siège (Lille) | centos `7` | `2024-06-30` | — | 🔴 OBSOLÈTE (EOL dépassée) | Critique |
| **WMS-DB** | `192.168.10.21` | Siège (Lille) | ubuntu `20.04` | `2025-05-31` | 2030-04-23 | 🔴 OBSOLÈTE (EOL dépassée) | Critique |
| **WMS-APP** | `192.168.10.22` | Siège (Lille) | ubuntu `20.04` | `2025-05-31` | 2030-04-23 | 🔴 OBSOLÈTE (EOL dépassée) | Critique |
| **DC01** | `192.168.10.10` | Siège (Lille) | windows-server `Non précisée` | `Inconnue` | — | 🟠 À PRÉCISER / NON IDENTIFIÉ | Critique |
| **DC02** | `192.168.10.11` | Siège (Lille) | windows-server `Non précisée` | `Inconnue` | — | 🟠 À PRÉCISER / NON IDENTIFIÉ | Critique |
| **SUPER-01** | `192.168.10.50` | Siège (Lille) | windows-server `Non précisée` | `Inconnue` | — | 🟠 À PRÉCISER / NON IDENTIFIÉ | Moyenne |
| **POSTES-QUAIS-W7** | `192.168.20.0/24` | Entrepôts WH1-WH3 | windows `7` | `2020-01-14` | — | 🔴 OBSOLÈTE (EOL dépassée) | Élevée |
| **POSTES-QUAIS-W10** | `192.168.20.0/24` | Entrepôts WH1-WH3 | windows `10-22h2` | `2025-10-14` | 2028-10-10 | 🔴 OBSOLÈTE (EOL dépassée) | Élevée |
| **POSTES-SIEGE-W11** | `192.168.10.0/24` | Siège (Lille) | windows `11-25h2` | `2027-10-12` | — | 🟢 SUPPORTÉ | Normale |

## 3. Plan d'action priorisé pour la DSI NTL

### Priorité 1 — Remédiation urgente (composants critiques hors support)
- **ESXI-LILLE-01 (esxi 6.5, Siège (Lille))** — Composant hors support (2022-10-15) : planifier migration/remplacement prioritaire.
- **FW-LILLE-01 (fortigate 80D, Siège (Lille))** — Composant hors support (2022-07-15) : planifier migration/remplacement prioritaire.
- **RT-WH1-01 (draytek-vigor 2860, Entrepôt WH1 (Lens))** — Composant hors support (2021-12-31) : planifier migration/remplacement prioritaire.
- **RT-WH2-01 (draytek-vigor 2860, Entrepôt WH2 (Valenciennes))** — Composant hors support (2021-12-31) : planifier migration/remplacement prioritaire.
- **RT-WH3-01 (draytek-vigor 2860, Entrepôt WH3 (Arras))** — Composant hors support (2021-12-31) : planifier migration/remplacement prioritaire.
- **IPBX-VM (centos 7, Siège (Lille))** — Composant hors support (2024-06-30) : planifier migration/remplacement prioritaire.
- **WMS-DB (ubuntu 20.04, Siège (Lille))** — Support standard dépassé (EOL 2025-05-31) ; vérifier si support étendu (ESM/ESU jusqu'au 2030-04-23) actif, sinon planifier migration urgente.
- **WMS-APP (ubuntu 20.04, Siège (Lille))** — Support standard dépassé (EOL 2025-05-31) ; vérifier si support étendu (ESM/ESU jusqu'au 2030-04-23) actif, sinon planifier migration urgente.
- **POSTES-QUAIS-W7 (windows 7, Entrepôts WH1-WH3)** — Composant hors support (2020-01-14) : planifier migration/remplacement prioritaire.
- **POSTES-QUAIS-W10 (windows 10-22h2, Entrepôts WH1-WH3)** — Support standard dépassé (EOL 2025-10-14) ; vérifier si support étendu (ESM/ESU jusqu'au 2028-10-10) actif, sinon planifier migration urgente.

### Priorité 2 — Levée d'incertitude & anticipation (WARNING)
- **DC01 (windows-server Non précisée, Siège (Lille))** — Identifier la version exacte (ex. via Module Diagnostic WinRM/SSH) afin de qualifier le statut de support.
- **DC02 (windows-server Non précisée, Siège (Lille))** — Identifier la version exacte (ex. via Module Diagnostic WinRM/SSH) afin de qualifier le statut de support.
- **SUPER-01 (windows-server Non précisée, Siège (Lille))** — Identifier la version exacte (ex. via Module Diagnostic WinRM/SSH) afin de qualifier le statut de support.

## 4. Sources de référence et date de validité

- **`centos`** : API endoflife.date (https://endoflife.date/api/centos.json) (validité : 2026-12-01)
- **`draytek-vigor`** : Catalogue local (https://www.draytek.com/support/product-life-cycle/) (validité : 2026-12-01)
- **`esxi`** : API endoflife.date (https://endoflife.date/api/esxi.json) (validité : 2026-12-01)
- **`fortigate`** : Catalogue local (https://support.fortinet.com/Information/ProductLifeCycle.aspx) (validité : 2026-12-01)
- **`ubuntu`** : API endoflife.date (https://endoflife.date/api/ubuntu.json) (validité : 2026-12-01)
- **`windows`** : API endoflife.date (https://endoflife.date/api/windows.json) (validité : 2026-12-01)
- **`windows-server`** : API endoflife.date (https://endoflife.date/api/windows-server.json) (validité : 2026-12-01)
