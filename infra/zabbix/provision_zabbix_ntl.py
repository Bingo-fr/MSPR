#!/usr/bin/env python3
"""Provisionnement idempotent Zabbix 8.0 LTS via API JSON-RPC pour NordTransit Logistics.

Configure automatiquement :
1. L'arborescence de groupes d'hôtes NTL (sites Annexe A + rôles critiques)
2. Le groupe de modèles Templates/NTL et le modèle 'Template App NTL-SysToolbox'
   (items maîtres JSON, items dépendants JSONPath et déclencheurs orientés métier)
3. Le rattachement du serveur local SUPER-01 (collecte immédiate dès l'installation)
4. Les hôtes cibles du SI NTL (pré-créés et désactivés par défaut jusqu'à affectation
   des futures IPs de maquette, modifiables en une commande via --set-host-ip)
5. L'arbre des Services Métier NTL (SLA / Météo des services)
6. Le tableau de bord visuel 'Météo des Services NTL (MSPR E6.1)'
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any


NTL_HOST_GROUPS: tuple[str, ...] = (
    "NTL/Siège-Lille",
    "NTL/WH1-Lens",
    "NTL/WH2-Valenciennes",
    "NTL/WH3-Arras",
    "NTL/CrossDock-CDK",
    "NTL/WMS-Critique",
    "NTL/AD-DNS",
    "NTL/Téléphonie-IPBX",
    "NTL/Réseau-VPN",
    "NTL/Infra-ESXi-NAS",
)

# Hôtes de l'architecture NTL (Annexe A/B/C) pré-provisionnés en mode désactivé (status=1)
# pour éviter les fausses alertes tant que les VMs définitives du lab ne sont pas démarrées.
NTL_INFRA_HOSTS: tuple[dict[str, Any], ...] = (
    {
        "host": "WMS-DB",
        "name": "WMS-DB — Base MySQL Entrepôt (Critique)",
        "ip": "192.168.10.21",
        "groups": ("NTL/Siège-Lille", "NTL/WMS-Critique"),
        "templates": ("Linux by Zabbix agent", "MySQL by Zabbix agent 2"),
        "description": "Base MySQL critique du WMS (Ubuntu 20.04 — Annexe C).",
    },
    {
        "host": "WMS-APP",
        "name": "WMS-APP — Serveur Applicatif WMS (Critique)",
        "ip": "192.168.10.22",
        "groups": ("NTL/Siège-Lille", "NTL/WMS-Critique"),
        "templates": ("Linux by Zabbix agent",),
        "description": "Application cœur de métier WMS (5h30-18h30 — Annexe C).",
    },
    {
        "host": "DC01",
        "name": "DC01 — Contrôleur de Domaine Principal (AD/DNS)",
        "ip": "192.168.10.10",
        "groups": ("NTL/Siège-Lille", "NTL/AD-DNS"),
        "templates": ("Windows by Zabbix agent",),
        "description": "Contrôleur de domaine principal NordTransit.lan (Annexe C).",
    },
    {
        "host": "DC02",
        "name": "DC02 — Contrôleur de Domaine Secondaire (AD/DNS)",
        "ip": "192.168.10.11",
        "groups": ("NTL/Siège-Lille", "NTL/AD-DNS"),
        "templates": ("Windows by Zabbix agent",),
        "description": "Contrôleur de domaine secondaire NordTransit.lan (Annexe C).",
    },
    {
        "host": "IPBX-VM",
        "name": "IPBX-VM — Serveur Téléphonie VoIP (SPOF)",
        "ip": "192.168.10.40",
        "groups": ("NTL/Siège-Lille", "NTL/Téléphonie-IPBX"),
        "templates": ("Linux by Zabbix agent",),
        "description": "Serveur téléphonie IPBX CentOS — point de défaillance unique (Annexe C).",
    },
    {
        "host": "ESXI-LILLE-01",
        "name": "ESXI-LILLE-01 — Hyperviseur Dell PowerEdge R630",
        "ip": "192.168.10.2",
        "groups": ("NTL/Siège-Lille", "NTL/Infra-ESXi-NAS"),
        "templates": ("ICMP Ping",),
        "description": "Hyperviseur VMware ESXi central du siège de Lille (Annexe B).",
    },
    {
        "host": "FW-LILLE-01",
        "name": "FW-LILLE-01 — FortiGate 80D (Concentrateur VPN)",
        "ip": "192.168.10.254",
        "groups": ("NTL/Siège-Lille", "NTL/Réseau-VPN"),
        "templates": ("ICMP Ping",),
        "description": "Pare-feu périmètre et terminaison VPN site-à-site (Annexe A/B).",
    },
    {
        "host": "RT-WH1-LENS",
        "name": "RT-WH1-LENS — DrayTek Vigor 2860 (Entrepôt WH1)",
        "ip": "192.168.20.254",
        "groups": ("NTL/WH1-Lens", "NTL/Réseau-VPN"),
        "templates": ("ICMP Ping",),
        "description": "Passerelle VPN site-à-site entrepôt WH1 Lens sans lien secours (Annexe A/B).",
    },
    {
        "host": "RT-WH2-VALENCIENNES",
        "name": "RT-WH2-VALENCIENNES — DrayTek Vigor 2860 (Entrepôt WH2)",
        "ip": "192.168.30.254",
        "groups": ("NTL/WH2-Valenciennes", "NTL/Réseau-VPN"),
        "templates": ("ICMP Ping",),
        "description": "Passerelle VPN site-à-site entrepôt WH2 Valenciennes (Annexe A/B).",
    },
    {
        "host": "RT-WH3-ARRAS",
        "name": "RT-WH3-ARRAS — DrayTek Vigor 2860 (Entrepôt WH3)",
        "ip": "192.168.40.254",
        "groups": ("NTL/WH3-Arras", "NTL/Réseau-VPN"),
        "templates": ("ICMP Ping",),
        "description": "Passerelle VPN site-à-site entrepôt WH3 Arras — étiquettes critiques (Annexe A/B).",
    },
)


class ZabbixAPIError(RuntimeError):
    """Erreur retournée par l'API JSON-RPC Zabbix."""


class ZabbixClient:
    """Client léger JSON-RPC 2.0 compatible Zabbix 7.0 / 8.0 LTS (Bearer Token)."""

    def __init__(self, api_url: str, timeout: float = 15.0) -> None:
        self.api_url = api_url
        self.timeout = timeout
        self.token: str | None = None
        self._req_id = 0

    def call(self, method: str, params: Any) -> Any:
        self._req_id += 1
        body = json.dumps(
            {
                "jsonrpc": "2.0",
                "method": method,
                "params": params,
                "id": self._req_id,
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json-rpc"}
        if self.token and method not in {"apiinfo.version", "user.login"}:
            headers["Authorization"] = f"Bearer {self.token}"

        req = urllib.request.Request(self.api_url, data=body, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        if "error" in payload:
            err = payload["error"]
            raise ZabbixAPIError(
                f"Erreur API Zabbix sur {method}: [{err.get('code')}] {err.get('message')} — {err.get('data')}"
            )
        return payload.get("result")

    def login(self, username: str, password: str) -> str:
        token = self.call("user.login", {"username": username, "password": password})
        if not isinstance(token, str) or not token:
            raise ZabbixAPIError("Jeton d'authentification Zabbix vide.")
        self.token = token
        return token


def wait_for_api(client: ZabbixClient, retries: int = 30, delay: float = 2.0) -> str:
    """Attend que Nginx/PHP-FPM et l'API Zabbix répondent avant le provisionnement."""
    last_err: Exception | None = None
    for _ in range(retries):
        try:
            version = client.call("apiinfo.version", {})
            if isinstance(version, str) and version:
                return version
        except (OSError, urllib.error.URLError, ValueError, ZabbixAPIError) as exc:
            last_err = exc
        time.sleep(delay)
    raise RuntimeError(f"API Zabbix injoignable sur {client.api_url} : {last_err}")


def ensure_host_groups(client: ZabbixClient, names: tuple[str, ...]) -> dict[str, str]:
    existing = client.call("hostgroup.get", {"output": ["groupid", "name"], "filter": {"name": list(names)}})
    mapping = {g["name"]: str(g["groupid"]) for g in existing}
    for name in names:
        if name not in mapping:
            res = client.call("hostgroup.create", {"name": name})
            mapping[name] = str(res["groupids"][0])
    return mapping


def ensure_template_group(client: ZabbixClient, name: str = "Templates/NTL") -> str:
    existing = client.call("templategroup.get", {"output": ["groupid", "name"], "filter": {"name": [name]}})
    if existing:
        return str(existing[0]["groupid"])
    res = client.call("templategroup.create", {"name": name})
    return str(res["groupids"][0])


def ensure_ntl_template(client: ZabbixClient, template_group_id: str) -> str:
    tpl_host = "Template App NTL-SysToolbox"
    found = client.call("template.get", {"output": ["templateid", "host"], "filter": {"host": [tpl_host]}})
    if found:
        template_id = str(found[0]["templateid"])
    else:
        created = client.call(
            "template.create",
            {
                "host": tpl_host,
                "name": "NTL-SysToolbox — Supervision Orientée Service (MSPR E6.1)",
                "groups": [{"groupid": template_group_id}],
                "description": (
                    "Intégration native de NTL-SysToolbox dans Zabbix 8.0 LTS : "
                    "Diagnostic système, Audit d'obsolescence EOL et Intégrité SHA-256 des sauvegardes WMS."
                ),
            },
        )
        template_id = str(created["templateids"][0])

    existing_items = client.call(
        "item.get",
        {"hostids": [template_id], "output": ["itemid", "key_"]},
    )
    items_by_key = {it["key_"]: str(it["itemid"]) for it in existing_items}

    master_specs = (
        (
            "ntl.systoolbox.diagnostic.local",
            "NTL-SysToolbox : Rapport JSON Diagnostic Local",
            "1m",
            0,
        ),
        (
            "ntl.systoolbox.audit.eol",
            "NTL-SysToolbox : Rapport JSON Audit Obsolescence (EOL)",
            "5m",
            0,
        ),
        (
            "ntl.systoolbox.backup.status",
            "NTL-SysToolbox : Rapport JSON Sauvegarde WMS (SHA-256)",
            "2m",
            0,
        ),
        (
            "ntl.systoolbox.diagnostic.ad_dns",
            "NTL-SysToolbox : Rapport JSON Diagnostic AD/DNS (DC01)",
            "2m",
            1,  # Désactivé par défaut tant que DC01 n'est pas en ligne
        ),
        (
            "ntl.systoolbox.diagnostic.mysql",
            "NTL-SysToolbox : Rapport JSON Diagnostic MySQL (WMS-DB)",
            "1m",
            1,  # Désactivé par défaut tant que WMS-DB distant n'est pas en ligne
        ),
    )

    for key, name, delay, status in master_specs:
        if key not in items_by_key:
            res = client.call(
                "item.create",
                {
                    "name": name,
                    "key_": key,
                    "hostid": template_id,
                    "type": 0,  # Zabbix agent
                    "value_type": 4,  # Text (JSON)
                    "delay": delay,
                    "history": "7d",
                    "status": status,
                },
            )
            items_by_key[key] = str(res["itemids"][0])

    # Items dépendants extraits par JSONPath (type=18 Dependent, preprocessing type=12 JSONPath)
    # value_type : 0=Float, 1=Character, 3=Numeric unsigned
    dependent_specs = (
        ("ntl.systoolbox.diagnostic.local", "ntl.diag.exit_code", "NTL Diagnostic : Code retour supervision (0=OK,1=WARN,2=CRIT)", 3, "", "$.exit_code", 0),
        ("ntl.systoolbox.diagnostic.local", "ntl.diag.cpu.pct", "NTL Diagnostic : Utilisation CPU", 0, "%", "$.metrics_flat.cpu_percent", 0),
        ("ntl.systoolbox.diagnostic.local", "ntl.diag.mem.pct", "NTL Diagnostic : Utilisation RAM", 0, "%", "$.metrics_flat.memory_used_percent", 0),
        ("ntl.systoolbox.diagnostic.local", "ntl.diag.disk.pct", "NTL Diagnostic : Utilisation Disque /", 0, "%", "$.metrics_flat.disk_used_percent", 0),
        ("ntl.systoolbox.diagnostic.local", "ntl.diag.services.running", "NTL Diagnostic : Services actifs", 3, "", "$.metrics_flat.services_running", 0),
        ("ntl.systoolbox.diagnostic.local", "ntl.diag.os_version", "NTL Diagnostic : Version OS détectée", 1, "", "$.host.os_version", 0),
        ("ntl.systoolbox.audit.eol", "ntl.audit.exit_code", "NTL Audit EOL : Code retour conformité", 3, "", "$.exit_code", 0),
        ("ntl.systoolbox.audit.eol", "ntl.audit.total", "NTL Audit EOL : Total équipements recensés", 3, "", "$.summary.total", 0),
        ("ntl.systoolbox.audit.eol", "ntl.audit.obsolete", "NTL Audit EOL : Équipements obsolètes (EOL dépassée)", 3, "", "$.summary.obsolete", 0),
        ("ntl.systoolbox.audit.eol", "ntl.audit.expiring_soon", "NTL Audit EOL : Équipements bientôt hors support (<180j)", 3, "", "$.summary.expiring_soon", 0),
        ("ntl.systoolbox.audit.eol", "ntl.audit.supported", "NTL Audit EOL : Équipements sous support actif", 3, "", "$.summary.supported", 0),
        ("ntl.systoolbox.backup.status", "ntl.backup.exit_code", "NTL Sauvegarde WMS : Code retour supervision", 3, "", "$.exit_code", 0),
        ("ntl.systoolbox.backup.status", "ntl.backup.found", "NTL Sauvegarde WMS : Présence d'un dump SQL", 3, "", "$.backup_found", 0),
        ("ntl.systoolbox.backup.status", "ntl.backup.age_hours", "NTL Sauvegarde WMS : Âge du dernier dump", 0, "h", "$.age_hours", 0),
        ("ntl.systoolbox.backup.status", "ntl.backup.size_bytes", "NTL Sauvegarde WMS : Taille du dernier dump", 3, "B", "$.size_bytes", 0),
        ("ntl.systoolbox.backup.status", "ntl.backup.sha256_valid", "NTL Sauvegarde WMS : Intégrité SHA-256 valide (1=Oui, 0=Non)", 3, "", "$.sha256_valid", 0),
        ("ntl.systoolbox.backup.status", "ntl.backup.message", "NTL Sauvegarde WMS : Détail dernière sauvegarde", 1, "", "$.message", 0),
        ("ntl.systoolbox.diagnostic.ad_dns", "ntl.remote.ad_dns.exit_code", "NTL AD/DNS (DC01) : Code retour supervision", 3, "", "$.exit_code", 1),
        ("ntl.systoolbox.diagnostic.mysql", "ntl.remote.mysql.exit_code", "NTL MySQL (WMS-DB) : Code retour supervision", 3, "", "$.exit_code", 1),
    )

    for master_key, key, name, value_type, units, jsonpath, status in dependent_specs:
        if key not in items_by_key:
            payload: dict[str, Any] = {
                "name": name,
                "key_": key,
                "hostid": template_id,
                "type": 18,  # Dependent item
                "master_itemid": items_by_key[master_key],
                "value_type": value_type,
                "status": status,
                "preprocessing": [
                    {
                        "type": 12,  # JSONPath
                        "params": jsonpath,
                        "error_handler": 0,
                        "error_handler_params": "",
                    }
                ],
            }
            if units:
                payload["units"] = units
            res = client.call("item.create", payload)
            items_by_key[key] = str(res["itemids"][0])

    existing_triggers = client.call(
        "trigger.get",
        {"hostids": [template_id], "output": ["triggerid", "description"]},
    )
    existing_trig_names = {t["description"] for t in existing_triggers}

    trigger_specs = (
        (
            "[NTL-EOL] Parc informatique obsolète détecté ({ITEM.LASTVALUE} équipements hors support)",
            f"last(/{tpl_host}/ntl.audit.obsolete)>0",
            4,  # High
            "obsolescence",
            "Équipements hors support identifiés par NTL-SysToolbox (ex. ESXi 6.5, CentOS 7, Ubuntu 20.04, Windows 7).",
        ),
        (
            "[NTL-EOL] Équipements arrivant bientôt en fin de support (< 180j)",
            f"last(/{tpl_host}/ntl.audit.expiring_soon)>0",
            2,  # Warning
            "obsolescence",
            "Anticiper la migration des systèmes dont la date EOL approche.",
        ),
        (
            "[NTL-WMS] Sauvegarde logique WMS-DB absente ou empreinte SHA-256 invalide",
            f"last(/{tpl_host}/ntl.backup.found)=0 or last(/{tpl_host}/ntl.backup.sha256_valid)=0",
            4,  # High
            "wms-backup",
            "Risque opérationnel élevé sur la continuité du WMS : vérifier le job de dump SQL et son fichier .sha256.",
        ),
        (
            "[NTL-WMS] Dernière sauvegarde logique WMS-DB trop ancienne (> 24h)",
            f"last(/{tpl_host}/ntl.backup.age_hours)>24",
            3,  # Average
            "wms-backup",
            "RPO de 24h dépassé sur les exports logiques MySQL WMS-DB.",
        ),
        (
            "[NTL-DIAG] Diagnostic système local NTL-SysToolbox en état critique",
            f"last(/{tpl_host}/ntl.diag.exit_code)>=2",
            4,  # High
            "supervision",
            "Seuil critique CPU/RAM/Disque ou erreur de collecte détecté par NTL-SysToolbox.",
        ),
    )

    for desc, expr, priority, svc_tag, comments in trigger_specs:
        if desc not in existing_trig_names:
            client.call(
                "trigger.create",
                {
                    "description": desc,
                    "expression": expr,
                    "priority": priority,
                    "comments": comments,
                    "tags": [
                        {"tag": "scope", "value": "NTL"},
                        {"tag": "service", "value": svc_tag},
                    ],
                },
            )

    return template_id


def attach_local_server(client: ZabbixClient, group_ids: dict[str, str], ntl_template_id: str) -> str | None:
    hosts = client.call(
        "host.get",
        {
            "filter": {"host": ["Zabbix server"]},
            "output": ["hostid", "host", "name"],
            "selectHostGroups": ["groupid"],
            "selectParentTemplates": ["templateid"],
        },
    )
    if not hosts:
        return None

    srv = hosts[0]
    host_id = str(srv["hostid"])
    raw_groups = srv.get("hostgroups") or srv.get("groups") or []
    gids = {str(g["groupid"]) for g in raw_groups}
    gids.add(group_ids["NTL/Siège-Lille"])

    tids = {str(t["templateid"]) for t in srv.get("parentTemplates", [])}
    tids.add(ntl_template_id)

    client.call(
        "host.update",
        {
            "hostid": host_id,
            "name": "SUPER-01 — Serveur Zabbix NTL (Debian / Lille)",
            "groups": [{"groupid": gid} for gid in sorted(gids)],
            "templates": [{"templateid": tid} for tid in sorted(tids)],
        },
    )
    return host_id


def lookup_builtin_templates(client: ZabbixClient, names: set[str]) -> dict[str, str]:
    if not names:
        return {}
    found = client.call("template.get", {"output": ["templateid", "name", "host"], "filter": {"name": list(names)}})
    mapping = {t["name"]: str(t["templateid"]) for t in found}
    missing = names - set(mapping)
    if missing:
        found_by_host = client.call(
            "template.get",
            {"output": ["templateid", "name", "host"], "filter": {"host": list(missing)}},
        )
        for t in found_by_host:
            mapping[t["host"]] = str(t["templateid"])
    return mapping


def ensure_ntl_infra_hosts(
    client: ZabbixClient,
    group_ids: dict[str, str],
    ip_overrides: dict[str, str],
    enable_hosts: bool = False,
) -> list[str]:
    all_tpl_names: set[str] = set()
    for h in NTL_INFRA_HOSTS:
        all_tpl_names.update(h["templates"])
    tpl_map = lookup_builtin_templates(client, all_tpl_names)

    host_names = [h["host"] for h in NTL_INFRA_HOSTS]
    existing = client.call(
        "host.get",
        {
            "filter": {"host": host_names},
            "output": ["hostid", "host", "status"],
            "selectInterfaces": ["interfaceid", "ip", "dns", "port", "main", "type", "useip"],
        },
    )
    by_host = {h["host"]: h for h in existing}

    touched: list[str] = []
    for spec in NTL_INFRA_HOSTS:
        hname = spec["host"]
        target_ip = ip_overrides.get(hname, spec["ip"])
        desired_status = 0 if (enable_hosts or hname in ip_overrides) else 1
        groups = [{"groupid": group_ids[g]} for g in spec["groups"] if g in group_ids]
        templates = [{"templateid": tpl_map[t]} for t in spec["templates"] if t in tpl_map]

        if hname not in by_host:
            client.call(
                "host.create",
                {
                    "host": hname,
                    "name": spec["name"],
                    "status": desired_status,
                    "description": spec["description"],
                    "groups": groups,
                    "templates": templates,
                    "interfaces": [
                        {
                            "type": 1,  # Agent / ICMP
                            "main": 1,
                            "useip": 1,
                            "ip": target_ip,
                            "dns": "",
                            "port": "10050",
                        }
                    ],
                    "tags": [{"tag": "project", "value": "NTL-MSPR"}],
                },
            )
            touched.append(hname)
        elif hname in ip_overrides or enable_hosts:
            cur = by_host[hname]
            updated_ifaces = []
            for iface in cur.get("interfaces", []):
                iface_copy = {
                    "interfaceid": str(iface["interfaceid"]),
                    "type": int(iface.get("type", 1)),
                    "main": int(iface.get("main", 1)),
                    "useip": 1 if int(iface.get("main", 0)) == 1 else int(iface.get("useip", 1)),
                    "ip": target_ip if int(iface.get("main", 0)) == 1 else str(iface.get("ip", "")),
                    "dns": str(iface.get("dns", "")),
                    "port": str(iface.get("port", "10050")),
                }
                updated_ifaces.append(iface_copy)
            update_payload: dict[str, Any] = {
                "hostid": str(cur["hostid"]),
                "status": desired_status,
            }
            if updated_ifaces:
                update_payload["interfaces"] = updated_ifaces
            client.call("host.update", update_payload)
            touched.append(hname)
    return touched


def ensure_business_services(client: ZabbixClient) -> str | None:
    """Crée l'arbre des Services Métier NTL (Menu Services -> Services)."""
    root_name = "SI NordTransit Logistics (NTL)"
    existing = client.call("service.get", {"output": ["serviceid", "name"]})
    by_name = {s["name"]: str(s["serviceid"]) for s in existing}

    if root_name not in by_name:
        res = client.call(
            "service.create",
            {
                "name": root_name,
                "algorithm": 2,  # État le plus critique des services enfants
                "sortorder": 1,
                "weight": 0,
            },
        )
        root_id = str(res["serviceids"][0])
    else:
        root_id = by_name[root_name]

    children = (
        ("WMS Cœur de Métier (Réception / Expédition 5h30-18h30)", "wms", 1),
        ("Sauvegardes Logiques WMS & Intégrité SHA-256", "wms-backup", 2),
        ("Annuaire Active Directory & DNS (Siège Lille)", "ad-dns", 3),
        ("Téléphonie VoIP IPBX (SPOF Siège)", "ipbx", 4),
        ("Interconnexion VPN Entrepôts (WH1 / WH2 / WH3 / CDK)", "vpn", 5),
        ("Conformité & Obsolescence du Parc (Audit EOL)", "obsolescence", 6),
    )

    for cname, svc_tag, order in children:
        if cname not in by_name:
            client.call(
                "service.create",
                {
                    "name": cname,
                    "parents": [{"serviceid": root_id}],
                    "algorithm": 2,
                    "sortorder": order,
                    "problem_tags": [{"tag": "service", "operator": 0, "value": svc_tag}],
                },
            )
    return root_id


def ensure_ntl_dashboard(
    client: ZabbixClient,
    local_host_id: str | None,
    group_ids: dict[str, str],
) -> str:
    dash_name = "Météo des Services NTL (MSPR E6.1)"
    found = client.call("dashboard.get", {"output": ["dashboardid", "name"], "filter": {"name": [dash_name]}})
    if found:
        return str(found[0]["dashboardid"])

    widgets: list[dict[str, Any]] = [
        {
            "type": "problems",
            "name": "Alertes Métier & Exploitation NTL Actives",
            "x": 0,
            "y": 0,
            "width": 16,
            "height": 6,
            "fields": [
                {"type": 1, "name": "tags.0.tag", "value": "scope"},
                {"type": 0, "name": "tags.0.operator", "value": 0},
                {"type": 1, "name": "tags.0.value", "value": "NTL"},
            ],
        },
        {
            "type": "hostavail",
            "name": "Disponibilité des Hôtes SI NTL",
            "x": 16,
            "y": 0,
            "width": 8,
            "height": 6,
            "fields": [
                {"type": 2, "name": "groupids.0", "value": int(group_ids["NTL/Siège-Lille"])},
            ],
        },
    ]

    if local_host_id is not None:
        host_items = client.call(
            "item.get",
            {
                "hostids": [local_host_id],
                "output": ["itemid", "key_"],
                "filter": {
                    "key_": [
                        "ntl.audit.obsolete",
                        "ntl.audit.total",
                        "ntl.backup.age_hours",
                        "ntl.backup.sha256_valid",
                        "ntl.diag.cpu.pct",
                        "ntl.diag.disk.pct",
                    ]
                },
            },
        )
        imap = {it["key_"]: int(it["itemid"]) for it in host_items}
        kpi_cards = (
            ("ntl.audit.obsolete", "Équipements Obsolètes (EOL)", 0, 6, 4, 3),
            ("ntl.audit.total", "Équipements Audités NTL", 4, 6, 4, 3),
            ("ntl.backup.sha256_valid", "Intégrité SHA-256 Dump WMS", 8, 6, 4, 3),
            ("ntl.backup.age_hours", "Âge Dernier Dump WMS (h)", 12, 6, 4, 3),
            ("ntl.diag.cpu.pct", "CPU SUPER-01 (%)", 16, 6, 4, 3),
            ("ntl.diag.disk.pct", "Disque / SUPER-01 (%)", 20, 6, 4, 3),
        )
        for key, label, x, y, w, h in kpi_cards:
            if key in imap:
                widgets.append(
                    {
                        "type": "item",
                        "name": label,
                        "x": x,
                        "y": y,
                        "width": w,
                        "height": h,
                        "fields": [
                            {"type": 4, "name": "itemid.0", "value": imap[key]},
                        ],
                    }
                )

    created = client.call(
        "dashboard.create",
        {
            "name": dash_name,
            "display_period": 30,
            "auto_start": 1,
            "pages": [{"name": "Vue Direction IT & Exploitation", "widgets": widgets}],
        },
    )
    return str(created["dashboardids"][0])


def parse_ip_overrides(pairs: list[str]) -> dict[str, str]:
    overrides: dict[str, str] = {}
    for raw in pairs:
        if "=" not in raw:
            raise ValueError(f"Format attendu HOST=IP, reçu : {raw!r}")
        host, ip = raw.split("=", 1)
        overrides[host.strip()] = ip.strip()
    return overrides


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Provisionne l'arborescence Zabbix 8.0 LTS spécialisée NordTransit Logistics."
    )
    parser.add_argument(
        "--api-url",
        default=os.environ.get("ZBX_API_URL", "http://127.0.0.1/api_jsonrpc.php"),
        help="URL de l'API JSON-RPC Zabbix (défaut: http://127.0.0.1/api_jsonrpc.php)",
    )
    parser.add_argument(
        "--username",
        default=os.environ.get("ZBX_ADMIN_USER", "Admin"),
        help="Compte administrateur Zabbix (défaut: Admin)",
    )
    parser.add_argument(
        "--password",
        default=os.environ.get("ZBX_ADMIN_PASSWORD", "zabbix"),
        help="Mot de passe API Zabbix (ou variable ZBX_ADMIN_PASSWORD)",
    )
    parser.add_argument(
        "--set-host-ip",
        action="append",
        default=[],
        metavar="HOST=IP",
        help="Met à jour l'IP d'un hôte NTL et l'active (ex: --set-host-ip WMS-DB=10.5.100.210)",
    )
    parser.add_argument(
        "--enable-hosts",
        action="store_true",
        help="Active immédiatement tous les hôtes de maquette NTL",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    overrides = parse_ip_overrides(args.set_host_ip)

    client = ZabbixClient(args.api_url)
    version = wait_for_api(client)
    client.login(args.username, args.password)

    group_ids = ensure_host_groups(client, NTL_HOST_GROUPS)
    tpl_group_id = ensure_template_group(client, "Templates/NTL")
    ntl_tpl_id = ensure_ntl_template(client, tpl_group_id)
    local_host_id = attach_local_server(client, group_ids, ntl_tpl_id)
    infra_hosts = ensure_ntl_infra_hosts(client, group_ids, overrides, args.enable_hosts)
    ensure_business_services(client)

    dash_id = ""
    try:
        dash_id = ensure_ntl_dashboard(client, local_host_id, group_ids)
    except ZabbixAPIError as exc:
        # Ne bloque jamais l'installation si un widget change de paramètre mineur
        print(f"[WARN] Création du dashboard partielle : {exc}", file=sys.stderr)

    summary = {
        "zabbix_version": version,
        "host_groups_created_or_verified": len(group_ids),
        "template_id": ntl_tpl_id,
        "local_server_host_id": local_host_id,
        "infra_hosts_provisioned": len(NTL_INFRA_HOSTS),
        "infra_hosts_updated": infra_hosts,
        "dashboard_id": dash_id,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
