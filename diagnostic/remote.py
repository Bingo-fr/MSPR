"""Contrôles de diagnostic distant pour l'infrastructure NordTransit Logistics (NTL).

Couvre les exigences du Module 1 du cahier des charges :
- Services Active Directory et DNS (DC01 / NordTransit.lan)
- Base de données MySQL WMS-DB (port TCP + connexion + SELECT 1)
- Serveur Windows Server (WinRM : version OS, uptime, CPU, RAM, disques, services)
- Serveur Ubuntu / Linux (SSH : version OS, uptime, CPU, RAM, disques, services)
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import socket
import time
from typing import Any

from .core import collect_report, compute_exit_code, evaluate_threshold

SERVICE_NAME_RE = re.compile(r"^[A-Za-z0-9_@.-]+$")


def _sanitize_service_names(services_list: list[str]) -> list[str]:
    """Valide les noms de services avant toute commande distante (anti-injection)."""
    cleaned: list[str] = []
    for raw in services_list:
        name = str(raw).strip()
        if not name or not SERVICE_NAME_RE.match(name):
            raise ValueError(f"Nom de service invalide : {raw!r}")
        cleaned.append(name)
    return cleaned


def _ensure_list(value: Any) -> list[Any]:
    """Normalise un résultat PowerShell ConvertTo-Json (objet unique ou tableau) en liste."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def check_tcp_port(host: str, port: int, timeout: float = 3.0) -> dict[str, Any]:
    """Teste l'ouverture d'un port TCP et mesure la latence en millisecondes."""
    start = time.monotonic()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            latency_ms = round((time.monotonic() - start) * 1000.0, 1)
            return {"port": port, "open": True, "latency_ms": latency_ms, "error": None}
    except OSError as exc:
        return {"port": port, "open": False, "latency_ms": None, "error": str(exc)}


def resolve_dns(dc_host: str, domain: str, timeout: float = 3.0) -> dict[str, Any]:
    """Vérifie la résolution DNS A et SRV Active Directory sur le contrôleur de domaine."""
    result: dict[str, Any] = {
        "domain": domain,
        "nameserver": dc_host,
        "a_records": [],
        "srv_ldap_records": [],
        "method": "socket",
        "ok": False,
        "error": None,
    }
    try:
        import dns.resolver  # type: ignore

        resolver = dns.resolver.Resolver(configure=False)
        resolver.nameservers = [dc_host]
        resolver.lifetime = timeout
        result["method"] = "dnspython"
        try:
            a_answers = resolver.resolve(domain, "A")
            result["a_records"] = sorted(str(rdata) for rdata in a_answers)
        except Exception as exc:
            result["error"] = f"Résolution A échouée : {exc}"

        try:
            srv_answers = resolver.resolve(f"_ldap._tcp.dc._msdcs.{domain}", "SRV")
            result["srv_ldap_records"] = sorted(
                f"{rdata.target.to_text().rstrip('.')}:{rdata.port}" for rdata in srv_answers
            )
        except Exception as exc:
            if not result["error"]:
                result["error"] = f"Résolution SRV AD échouée : {exc}"

        result["ok"] = bool(result["a_records"] or result["srv_ldap_records"])
        if result["ok"]:
            result["error"] = None
        return result
    except ImportError:
        pass

    # Fallback stdlib si dnspython n'est pas installé
    try:
        infos = socket.getaddrinfo(domain, None, family=socket.AF_INET)
        result["a_records"] = sorted({info[4][0] for info in infos})
        result["ok"] = bool(result["a_records"])
    except OSError as exc:
        result["error"] = f"Résolution DNS impossible : {exc}"
    return result


def check_ad_dns(
    dc_host: str,
    domain: str,
    ports: list[int] | None = None,
    timeout: float = 3.0,
) -> dict[str, Any]:
    """Diagnostique les services réseau Active Directory et DNS d'un contrôleur de domaine."""
    target_ports = ports or [53, 88, 389, 445]
    port_results = [check_tcp_port(dc_host, port, timeout) for port in target_ports]
    dns_result = resolve_dns(dc_host, domain, timeout)

    open_count = sum(1 for item in port_results if item["open"])
    if open_count == len(target_ports) and dns_result["ok"]:
        status = "ok"
        error = None
    elif open_count == 0 and not dns_result["ok"]:
        status = "critical"
        error = f"Contrôleur de domaine {dc_host} injoignable (0/{len(target_ports)} ports ouverts, DNS KO)."
    else:
        status = "warning"
        closed = [str(item["port"]) for item in port_results if not item["open"]]
        parts = []
        if closed:
            parts.append(f"ports fermés : {', '.join(closed)}")
        if not dns_result["ok"]:
            parts.append(f"DNS KO ({dns_result.get('error')})")
        error = "; ".join(parts)

    return {
        "name": "ad_dns",
        "target": f"{dc_host} ({domain})",
        "status": status,
        "value": {
            "dc_host": dc_host,
            "domain": domain,
            "ports": port_results,
            "dns": dns_result,
        },
        "unit": None,
        "error": error,
    }


def check_mysql(
    host: str,
    port: int = 3306,
    database: str = "wms",
    user: str = "",
    password: str = "",
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Vérifie la joignabilité TCP et la santé SQL (SELECT 1) de la base MySQL WMS-DB."""
    tcp = check_tcp_port(host, port, timeout)
    details: dict[str, Any] = {
        "host": host,
        "port": port,
        "database": database,
        "tcp": tcp,
        "sql_query_ok": False,
        "server_version": None,
        "table_count": None,
    }
    if not tcp["open"]:
        return {
            "name": "mysql_wms",
            "target": f"{host}:{port}/{database}",
            "status": "critical",
            "value": details,
            "unit": None,
            "error": f"Port MySQL {host}:{port} inaccessible ({tcp['error']}).",
        }

    if not user or not password:
        return {
            "name": "mysql_wms",
            "target": f"{host}:{port}/{database}",
            "status": "warning",
            "value": details,
            "unit": None,
            "error": "Port TCP 3306 ouvert, mais identifiants MySQL (NTL_MYSQL_USER / NTL_MYSQL_PASSWORD) non fournis pour le test SQL.",
        }

    try:
        import pymysql  # type: ignore
    except ImportError:
        return {
            "name": "mysql_wms",
            "target": f"{host}:{port}/{database}",
            "status": "warning",
            "value": details,
            "unit": None,
            "error": "Port TCP 3306 ouvert, mais le paquet 'pymysql' n'est pas installé (pip install pymysql).",
        }

    try:
        conn = pymysql.connect(
            host=host,
            port=port,
            user=user,
            password=password,
            database=database,
            connect_timeout=int(max(1, timeout)),
            read_timeout=int(max(1, timeout)),
            write_timeout=int(max(1, timeout)),
        )
        try:
            with conn.cursor() as cursor:
                cursor.execute("SELECT 1, VERSION()")
                row = cursor.fetchone()
                details["sql_query_ok"] = bool(row and row[0] == 1)
                details["server_version"] = str(row[1]) if row and len(row) > 1 else None
                cursor.execute("SHOW TABLES")
                details["table_count"] = len(cursor.fetchall())
        finally:
            conn.close()
    except Exception as exc:
        return {
            "name": "mysql_wms",
            "target": f"{host}:{port}/{database}",
            "status": "critical",
            "value": details,
            "unit": None,
            "error": f"Échec de connexion/requête MySQL : {exc}",
        }

    return {
        "name": "mysql_wms",
        "target": f"{host}:{port}/{database}",
        "status": "ok" if details["sql_query_ok"] else "critical",
        "value": details,
        "unit": None,
        "error": None if details["sql_query_ok"] else "Requête SELECT 1 non validée.",
    }


def _worst_status(*statuses: str) -> str:
    order = {"ok": 0, "warning": 1, "degraded": 1, "critical": 2, "error": 2, "unknown": 3}
    worst = "ok"
    for item in statuses:
        if order.get(item, 3) > order.get(worst, 0):
            worst = item
    return worst


def _evaluate_windows_payload(
    data: dict[str, Any],
    thresholds: dict[str, float] | None = None,
) -> tuple[str, list[str], dict[str, Any]]:
    """Évalue les métriques et services Windows (normalise les tableaux PowerShell d'un seul élément)."""
    normalized = dict(data)
    disks = _ensure_list(normalized.get("disks"))
    services = _ensure_list(normalized.get("services"))
    normalized["disks"] = disks
    normalized["services"] = services

    cfg_t = thresholds or {}
    alerts: list[str] = []
    status = "ok"
    cpu_lvl = evaluate_threshold(
        float(normalized.get("cpu_percent", 0)), cfg_t.get("cpu_warn", 80), cfg_t.get("cpu_crit", 95)
    )
    mem_lvl = evaluate_threshold(
        float(normalized.get("memory_used_percent", 0)), cfg_t.get("memory_warn", 80), cfg_t.get("memory_crit", 95)
    )
    status = _worst_status(status, cpu_lvl, mem_lvl)
    if cpu_lvl != "ok":
        alerts.append(f"CPU {cpu_lvl.upper()} ({normalized.get('cpu_percent')}%)")
    if mem_lvl != "ok":
        alerts.append(f"RAM {mem_lvl.upper()} ({normalized.get('memory_used_percent')}%)")
    for disk in disks:
        if not isinstance(disk, dict):
            continue
        d_lvl = evaluate_threshold(
            float(disk.get("used_percent", 0)), cfg_t.get("disk_warn", 80), cfg_t.get("disk_crit", 90)
        )
        status = _worst_status(status, d_lvl)
        if d_lvl != "ok":
            alerts.append(f"Disque {disk.get('device')} {d_lvl.upper()} ({disk.get('used_percent')}%)")
    for svc in services:
        if not isinstance(svc, dict):
            continue
        if str(svc.get("status", "")).casefold() != "running":
            status = _worst_status(status, "critical")
            alerts.append(f"Service {svc.get('name')} = {svc.get('status')}")
    return status, alerts, normalized


def check_windows_winrm(
    host: str,
    user: str,
    password: str,
    port: int = 5985,
    use_ssl: bool = False,
    transport: str = "ntlm",
    thresholds: dict[str, float] | None = None,
    critical_services: list[str] | None = None,
) -> dict[str, Any]:
    """Collecte à distance (WinRM) la version OS, l'uptime, CPU, RAM, disques et services Windows."""
    if not user or not password:
        return {
            "name": "windows_winrm",
            "target": f"{host}:{port}",
            "status": "unknown",
            "value": None,
            "unit": None,
            "error": "Identifiants WinRM manquants (NTL_WINRM_USER / NTL_WINRM_PASSWORD).",
        }
    try:
        services_list = _sanitize_service_names(critical_services or ["NTDS", "DNS", "Netlogon"])
    except ValueError as exc:
        return {
            "name": "windows_winrm",
            "target": f"{host}:{port}",
            "status": "unknown",
            "value": None,
            "unit": None,
            "error": str(exc),
        }
    try:
        import winrm  # type: ignore
    except ImportError:
        return {
            "name": "windows_winrm",
            "target": f"{host}:{port}",
            "status": "unknown",
            "value": None,
            "unit": None,
            "error": "Paquet 'pywinrm' non installé (pip install pywinrm).",
        }

    svc_ps = ",".join(f"'{s}'" for s in services_list)
    ps_script = f"""
$os = Get-CimInstance Win32_OperatingSystem
$cpu = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
$totalMem = [math]::Round($os.TotalVisibleMemorySize / 1024, 1)
$freeMem = [math]::Round($os.FreePhysicalMemory / 1024, 1)
$usedMemPct = if ($totalMem -gt 0) {{ [math]::Round((($totalMem - $freeMem) / $totalMem) * 100, 1) }} else {{ 0 }}
$uptimeSec = [math]::Round(((Get-Date) - $os.LastBootUpTime).TotalSeconds, 0)
$disks = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {{
    $usedPct = if ($_.Size -gt 0) {{ [math]::Round((($_.Size - $_.FreeSpace) / $_.Size) * 100, 1) }} else {{ 0 }}
    @{{ device=$_.DeviceID; total_gb=[math]::Round($_.Size/1GB,2); free_gb=[math]::Round($_.FreeSpace/1GB,2); used_percent=$usedPct }}
}})
$svcs = @({svc_ps} | ForEach-Object {{
    $s = Get-Service -Name $_ -ErrorAction SilentlyContinue
    @{{ name=$_; status=if ($s) {{ $s.Status.ToString() }} else {{ 'NotFound' }} }}
}})
@{{
    os_version="$($os.Caption) ($($os.Version))"
    uptime_seconds=$uptimeSec
    cpu_percent=if ($null -eq $cpu) {{ 0 }} else {{ [math]::Round($cpu, 1) }}
    memory_used_percent=$usedMemPct
    memory_total_mb=$totalMem
    disks=$disks
    services=$svcs
}} | ConvertTo-Json -Depth 4 -Compress
"""
    scheme = "https" if use_ssl else "http"
    endpoint = f"{scheme}://{host}:{port}/wsman"
    try:
        session = winrm.Session(
            endpoint,
            auth=(user, password),
            transport=transport,
            server_cert_validation="ignore" if use_ssl else "validate",
        )
        response = session.run_ps(ps_script)
        if response.status_code != 0:
            err_text = response.std_err.decode("utf-8", errors="replace").strip()
            raise RuntimeError(err_text or f"Code retour PowerShell {response.status_code}")
        data = json.loads(response.std_out.decode("utf-8", errors="replace").strip())
    except Exception as exc:
        return {
            "name": "windows_winrm",
            "target": f"{host}:{port}",
            "status": "critical",
            "value": None,
            "unit": None,
            "error": f"Échec collecte WinRM sur {host} : {exc}",
        }

    status, alerts, normalized = _evaluate_windows_payload(data, thresholds)
    return {
        "name": "windows_winrm",
        "target": f"{host}:{port}",
        "status": status,
        "value": normalized,
        "unit": None,
        "error": "; ".join(alerts) if alerts else None,
    }


def build_ubuntu_probe_code(services_list: list[str]) -> str:
    """Construit le code Python autonome exécuté sur la cible Linux via SSH."""
    safe_services = _sanitize_service_names(services_list)
    svc_json = json.dumps(safe_services)
    return (
        "import json, pathlib, shutil, subprocess, time\n"
        "os_name = 'Linux'\n"
        "p = pathlib.Path('/etc/os-release')\n"
        "if p.is_file():\n"
        "    for line in p.read_text(encoding='utf-8', errors='ignore').splitlines():\n"
        "        if line.startswith('PRETTY_NAME='):\n"
        "            os_name = line.split('=', 1)[1].strip().strip(chr(34))\n"
        "uptime = float(pathlib.Path('/proc/uptime').read_text(encoding='ascii').split()[0])\n"
        "def cpu_stat():\n"
        "    vals = [int(x) for x in pathlib.Path('/proc/stat').read_text(encoding='ascii').splitlines()[0].split()[1:]]\n"
        "    return sum(vals[:8]), vals[3] + (vals[4] if len(vals) > 4 else 0)\n"
        "t1, i1 = cpu_stat(); time.sleep(0.2); t2, i2 = cpu_stat()\n"
        "cpu_pct = round(max(0.0, min(100.0, 100.0 * (1 - (i2 - i1) / max(1, t2 - t1)))), 1)\n"
        "mem = {}\n"
        "for line in pathlib.Path('/proc/meminfo').read_text(encoding='ascii').splitlines():\n"
        "    k, v = line.split(':', 1)\n"
        "    mem[k] = int(v.split()[0])\n"
        "mem_pct = round(100.0 * (mem['MemTotal'] - mem.get('MemAvailable', 0)) / max(1, mem['MemTotal']), 1)\n"
        "du = shutil.disk_usage('/')\n"
        "disk_pct = round(100.0 * du.used / max(1, du.total), 1)\n"
        "svcs = []\n"
        f"for s in {svc_json}:\n"
        "    try:\n"
        "        r = subprocess.run(['systemctl', 'is-active', s], capture_output=True, text=True)\n"
        "        st = r.stdout.strip() or 'unknown'\n"
        "    except OSError:\n"
        "        st = 'unknown'\n"
        "    svcs.append({'name': s, 'status': st})\n"
        "print(json.dumps({\n"
        "    'os_version': os_name,\n"
        "    'uptime_seconds': round(uptime, 1),\n"
        "    'cpu_percent': cpu_pct,\n"
        "    'memory_used_percent': mem_pct,\n"
        "    'disk_root_used_percent': disk_pct,\n"
        "    'services': svcs\n"
        "}))\n"
    )


def check_ubuntu_ssh(
    host: str,
    user: str,
    password: str = "",
    key_path: str = "",
    port: int = 22,
    timeout: float = 5.0,
    thresholds: dict[str, float] | None = None,
    critical_services: list[str] | None = None,
) -> dict[str, Any]:
    """Collecte à distance (SSH) la version OS, uptime, CPU, RAM, disques et services Linux."""
    if not user or (not password and not key_path):
        return {
            "name": "ubuntu_ssh",
            "target": f"{host}:{port}",
            "status": "unknown",
            "value": None,
            "unit": None,
            "error": "Identifiants SSH manquants (NTL_SSH_USER + NTL_SSH_PASSWORD ou NTL_SSH_KEY_PATH).",
        }
    try:
        probe_code = build_ubuntu_probe_code(critical_services or ["mysql", "ssh"])
    except ValueError as exc:
        return {
            "name": "ubuntu_ssh",
            "target": f"{host}:{port}",
            "status": "unknown",
            "value": None,
            "unit": None,
            "error": str(exc),
        }
    try:
        import paramiko  # type: ignore
    except ImportError:
        return {
            "name": "ubuntu_ssh",
            "target": f"{host}:{port}",
            "status": "unknown",
            "value": None,
            "unit": None,
            "error": "Paquet 'paramiko' non installé (pip install paramiko).",
        }

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        connect_kwargs: dict[str, Any] = {
            "hostname": host,
            "port": port,
            "username": user,
            "timeout": timeout,
        }
        if key_path:
            connect_kwargs["key_filename"] = key_path
        else:
            connect_kwargs["password"] = password
        client.connect(**connect_kwargs)
        stdin, stdout, stderr = client.exec_command("python3 -", timeout=timeout + 3)
        stdin.write(probe_code)
        stdin.channel.shutdown_write()
        out = stdout.read().decode("utf-8", errors="replace").strip()
        err = stderr.read().decode("utf-8", errors="replace").strip()
        if not out:
            raise RuntimeError(err or "Sortie SSH vide.")
        data = json.loads(out)
    except Exception as exc:
        return {
            "name": "ubuntu_ssh",
            "target": f"{host}:{port}",
            "status": "critical",
            "value": None,
            "unit": None,
            "error": f"Échec collecte SSH sur {host} : {exc}",
        }
    finally:
        client.close()

    cfg_t = thresholds or {}
    alerts: list[str] = []
    status = "ok"
    cpu_lvl = evaluate_threshold(float(data.get("cpu_percent", 0)), cfg_t.get("cpu_warn", 80), cfg_t.get("cpu_crit", 95))
    mem_lvl = evaluate_threshold(float(data.get("memory_used_percent", 0)), cfg_t.get("memory_warn", 80), cfg_t.get("memory_crit", 95))
    disk_lvl = evaluate_threshold(float(data.get("disk_root_used_percent", 0)), cfg_t.get("disk_warn", 80), cfg_t.get("disk_crit", 90))
    status = _worst_status(status, cpu_lvl, mem_lvl, disk_lvl)
    if cpu_lvl != "ok":
        alerts.append(f"CPU {cpu_lvl.upper()} ({data['cpu_percent']}%)")
    if mem_lvl != "ok":
        alerts.append(f"RAM {mem_lvl.upper()} ({data['memory_used_percent']}%)")
    if disk_lvl != "ok":
        alerts.append(f"Disque / {disk_lvl.upper()} ({data['disk_root_used_percent']}%)")
    for svc in data.get("services") or []:
        if svc.get("status") != "active":
            status = _worst_status(status, "critical")
            alerts.append(f"Service {svc.get('name')} = {svc.get('status')}")

    return {
        "name": "ubuntu_ssh",
        "target": f"{host}:{port}",
        "status": status,
        "value": data,
        "unit": None,
        "error": "; ".join(alerts) if alerts else None,
    }


def run_remote_diagnostic(
    config: dict[str, Any],
    targets: list[str],
    timeout: float = 5.0,
) -> dict[str, Any]:
    """Orchestre les diagnostics distants NTL et retourne un rapport JSON normalisé."""
    checks: list[dict[str, Any]] = []
    thresholds = config.get("thresholds", {})

    for target in targets:
        if target == "local":
            local = collect_report(timeout=timeout, thresholds=thresholds)
            checks.append(
                {
                    "name": "local_system",
                    "target": local["host"]["hostname"],
                    "status": local["status"],
                    "value": local,
                    "unit": None,
                    "error": None if local["status"] == "ok" else f"État local : {local['status']}",
                }
            )
        elif target == "ad-dns":
            ad = config["ad_dns"]
            checks.append(
                check_ad_dns(
                    dc_host=ad["dc_host"],
                    domain=ad["domain"],
                    ports=ad.get("ports"),
                    timeout=timeout,
                )
            )
        elif target == "mysql":
            db = config["mysql"]
            diag_pwd = db.get("diag_password") or db.get("password", "")
            diag_usr = db.get("diag_user", "") if db.get("diag_password") else db.get("user", "")
            checks.append(
                check_mysql(
                    host=db["host"],
                    port=int(db["port"]),
                    database=db["database"],
                    user=diag_usr,
                    password=diag_pwd,
                    timeout=timeout,
                )
            )
        elif target == "windows":
            win = config["windows"]
            checks.append(
                check_windows_winrm(
                    host=win["host"],
                    user=win.get("user", ""),
                    password=win.get("password", ""),
                    port=int(win.get("winrm_port", 5985)),
                    use_ssl=bool(win.get("use_ssl", False)),
                    transport=win.get("transport", "ntlm"),
                    thresholds=thresholds,
                    critical_services=config.get("ad_dns", {}).get("critical_services"),
                )
            )
        elif target == "ubuntu":
            ub = config["ubuntu"]
            checks.append(
                check_ubuntu_ssh(
                    host=ub["host"],
                    user=ub.get("user", ""),
                    password=ub.get("password", ""),
                    key_path=ub.get("key_path", ""),
                    port=int(ub.get("ssh_port", 22)),
                    timeout=timeout,
                    thresholds=thresholds,
                    critical_services=ub.get("critical_services"),
                )
            )

    overall = _worst_status(*(c["status"] for c in checks)) if checks else "unknown"
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    return {
        "schema_version": "1.0",
        "generated_at": generated_at,
        "module": "diagnostic",
        "targets": targets,
        "status": overall,
        "exit_code": compute_exit_code(overall),
        "checks": checks,
    }
