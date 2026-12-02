"""Découverte réseau autorisée, liste des versions EOL et rapport d'obsolescence des systèmes."""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timezone
import ipaddress
import json
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any


API_URL = "https://endoflife.date/api/{product}.json"
API_SOURCE = "https://endoflife.date"
DEFAULT_OFFLINE_CATALOG = Path(__file__).resolve().parent / "data" / "eol_catalog.json"
DEFAULT_PORTS = (22, 80, 443, 445, 3389, 5985)
MAX_HOSTS = 4096
SCAN_FIELDS = (
    "ip",
    "hostname",
    "os",
    "version",
    "detection_method",
    "confidence",
    "open_ports",
)
REPORT_FIELDS = (
    "ip",
    "hostname",
    "os",
    "version",
    "eol_date",
    "status",
    "source",
    "notes",
)

PRODUCT_ALIASES = (
    ("windows-server", "windows-server"),
    ("windows server", "windows-server"),
    ("red hat enterprise linux", "rhel"),
    ("rhel", "rhel"),
    ("ubuntu", "ubuntu"),
    ("debian", "debian"),
    ("windows", "windows"),
    ("centos", "centos"),
    ("rocky linux", "rocky-linux"),
    ("almalinux", "almalinux"),
    ("fedora", "fedora"),
    ("vmware esxi", "esxi"),
    ("esxi", "esxi"),
    ("mysql", "mysql"),
    ("fortigate", "fortigate"),
    ("draytek-vigor", "draytek-vigor"),
    ("draytek", "draytek-vigor"),
)


def product_for_os(os_name: str) -> str | None:
    """Associe un nom d'OS courant à un produit endoflife.date ou catalogue connu."""
    normalized = " ".join(os_name.casefold().split())
    for alias, product in PRODUCT_ALIASES:
        if re.search(rf"(?<![\w]){re.escape(alias)}(?![\w])", normalized):
            return product
    return None


def fetch_releases(product: str, timeout: float = 10.0) -> list[dict[str, Any]]:
    """Télécharge les cycles d'un produit depuis l'API publique endoflife.date."""
    request = urllib.request.Request(
        API_URL.format(product=product),
        headers={"User-Agent": "AuditObsolescence/1.0"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.load(response)
    if not isinstance(payload, list) or not all(
        isinstance(release, dict) for release in payload
    ):
        raise ValueError(f"Réponse EOL invalide pour le produit « {product} ».")
    return payload


def load_offline_releases(
    product: str,
    catalog_path: Path | None = None,
) -> tuple[list[dict[str, Any]], str]:
    """Charge les cycles EOL depuis le catalogue local de secours (mode hors-ligne)."""
    path = catalog_path or DEFAULT_OFFLINE_CATALOG
    if not path.is_file():
        raise FileNotFoundError(f"Catalogue EOL hors-ligne introuvable : {path}")
    payload = json.loads(path.read_text(encoding="utf-8"))
    products = payload.get("products", {})
    entry = products.get(product)
    if not isinstance(entry, dict) or not isinstance(entry.get("cycles"), list):
        raise ValueError(f"Produit « {product} » absent du catalogue hors-ligne {path}.")
    source_url = str(entry.get("source_url") or f"catalogue-local:{path.name}")
    return entry["cycles"], source_url


def match_release(version: str, releases: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Retrouve un cycle sans choisir arbitrairement entre plusieurs résultats."""
    normalized_version = re.sub(r"[^a-z0-9]", "", version.casefold())
    if not normalized_version:
        return None

    exact_matches = [
        release
        for release in releases
        if any(
            isinstance(value, str)
            and re.sub(r"[^a-z0-9]", "", value.casefold()) == normalized_version
            for value in (release.get("cycle"), release.get("releaseLabel"), release.get("latest"))
        )
    ]
    if len(exact_matches) == 1:
        return exact_matches[0]
    if len(exact_matches) > 1:
        raise ValueError(f"Version ambiguë : « {version} » correspond à plusieurs cycles.")

    prefix_matches: list[dict[str, Any]] = []
    for release in releases:
        cycle = release.get("cycle")
        if not isinstance(cycle, str):
            continue
        candidate = cycle.casefold()
        normalized_cycle = re.sub(r"[^a-z0-9]", "", candidate)
        version_has_patch = version.casefold().startswith(candidate) and len(version) > len(candidate)
        if version_has_patch and version[len(candidate)] in ".+- ":
            prefix_matches.append(release)
        elif len(normalized_cycle) > len(normalized_version) and normalized_cycle.startswith(
            normalized_version
        ):
            prefix_matches.append(release)
    if len(prefix_matches) == 1:
        return prefix_matches[0]
    if len(prefix_matches) > 1:
        raise ValueError(f"Version ambiguë : « {version} » correspond à plusieurs cycles.")
    return None


def eol_status(eol_value: Any, today: date | None = None) -> tuple[str, str]:
    """Produit un état lisible à partir de la date EOL renvoyée par l'API."""
    if not isinstance(eol_value, str) or not eol_value.strip():
        return "", "Aucune date de fin de vie communiquée"
    try:
        eol_date = date.fromisoformat(eol_value)
    except ValueError as exc:
        raise ValueError(f"Date EOL invalide renvoyée par l'API : {eol_value!r}.") from exc

    reference_date = today or date.today()
    if eol_date < reference_date:
        status = "Obsolète"
    elif eol_date == reference_date:
        status = "Fin de support aujourd'hui"
    elif (eol_date - reference_date).days <= 90:
        status = "Fin de support sous 90 jours"
    else:
        status = "Support actif"
    return eol_date.isoformat(), status


def list_os_versions(
    os_name: str,
    offline: bool = False,
    catalog_path: Path | None = None,
    today: date | None = None,
) -> dict[str, Any]:
    """Liste toutes les versions connues d'un OS et leurs dates de fin de vie (EOL)."""
    product = product_for_os(os_name)
    if not product:
        raise ValueError(
            f"OS non pris en charge : {os_name!r}. "
            "Exemples : Ubuntu, Debian, CentOS, Windows Server, Windows, ESXi, MySQL."
        )
    if offline:
        releases, source = load_offline_releases(product, catalog_path)
    else:
        try:
            releases = fetch_releases(product)
            source = API_SOURCE
        except (OSError, urllib.error.URLError, ValueError):
            releases, source = load_offline_releases(product, catalog_path)

    items: list[dict[str, Any]] = []
    for rel in releases:
        eol_date, status = eol_status(rel.get("eol"), today)
        items.append(
            {
                "cycle": str(rel.get("cycle", "")),
                "release_date": str(rel.get("releaseDate") or ""),
                "eol_date": eol_date,
                "extended_support": str(rel.get("extendedSupport") or ""),
                "lts": bool(rel.get("lts", False)),
                "status": status,
            }
        )
    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "module": "audit_versions",
        "os_requested": os_name,
        "product": product,
        "source": source,
        "count": len(items),
        "versions": items,
    }


def load_inventory(path: Path) -> list[dict[str, str]]:
    """Lit et valide l'inventaire CSV fourni par l'utilisateur (IP unique ou plage CIDR)."""
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        required = {"ip", "os", "version"}
        headers = set(reader.fieldnames or ())
        missing = required - headers
        if missing:
            names = ", ".join(sorted(missing))
            raise ValueError(f"Colonnes obligatoires manquantes dans le CSV : {names}.")

        rows: list[dict[str, str]] = []
        for line_number, row in enumerate(reader, start=2):
            ip_value = (row.get("ip") or "").strip()
            valid_ip = False
            try:
                ipaddress.ip_address(ip_value)
                valid_ip = True
            except ValueError:
                if "/" in ip_value:
                    try:
                        ipaddress.ip_network(ip_value, strict=False)
                        valid_ip = True
                    except ValueError:
                        valid_ip = False
            if not valid_ip:
                raise ValueError(f"Adresse IP invalide à la ligne {line_number} : {ip_value!r}.")
            rows.append(
                {
                    "ip": ip_value,
                    "hostname": (row.get("hostname") or "").strip(),
                    "os": (row.get("os") or "").strip(),
                    "version": (row.get("version") or "").strip(),
                }
            )
    return rows


def create_report(
    inventory: list[dict[str, str]],
    today: date | None = None,
    offline: bool = False,
    catalog_path: Path | None = None,
) -> list[dict[str, str]]:
    """Enrichit un inventaire à l'aide des dates publiées par endoflife.date (ou catalogue local)."""
    releases_by_product: dict[str, tuple[list[dict[str, Any]], str]] = {}
    results: list[dict[str, str]] = []
    for item in inventory:
        product = product_for_os(item["os"])
        result = {field: item.get(field, "") for field in REPORT_FIELDS}
        if not product:
            result.update(
                eol_date="",
                status="Produit non pris en charge",
                source="",
                notes="OS non associé à un produit endoflife.date",
            )
            results.append(result)
            continue

        if product not in releases_by_product:
            if offline:
                releases_by_product[product] = load_offline_releases(product, catalog_path)
            else:
                releases_by_product[product] = (fetch_releases(product), API_SOURCE)
        releases, source = releases_by_product[product]
        try:
            release = match_release(item["version"], releases)
        except ValueError as exc:
            result.update(
                eol_date="",
                status="Version ambiguë",
                source=source,
                notes=str(exc),
            )
            results.append(result)
            continue
        if release is None:
            result.update(
                eol_date="",
                status="Version non trouvée",
                source=source,
                notes=f"Aucun cycle correspondant à « {item['version']} »",
            )
        else:
            eol_date, status = eol_status(release.get("eol"), today)
            cycle = str(release.get("cycle", ""))
            label = str(release.get("releaseLabel", "")).strip()
            result.update(
                eol_date=eol_date,
                status=status,
                source=source,
                notes=f"Cycle {cycle}" + (f" — {label}" if label else ""),
            )
        results.append(result)
    return results


def summarize_report(rows: list[dict[str, str]]) -> dict[str, Any]:
    """Construit une synthèse JSON horodatée et un code retour supervision (0/1/2)."""
    obsolete = sum(1 for r in rows if r.get("status") == "Obsolète")
    expiring = sum(1 for r in rows if "Fin de support" in r.get("status", ""))
    supported = sum(1 for r in rows if r.get("status") == "Support actif")
    unknown = len(rows) - obsolete - expiring - supported

    if obsolete > 0:
        status = "critical"
        exit_code = 2
    elif expiring > 0 or unknown > 0:
        status = "warning"
        exit_code = 1
    else:
        status = "ok"
        exit_code = 0

    return {
        "schema_version": "1.0",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "module": "audit_obsolescence",
        "status": status,
        "exit_code": exit_code,
        "summary": {
            "total": len(rows),
            "obsolete": obsolete,
            "expiring_soon": expiring,
            "supported": supported,
            "unknown_or_ambiguous": unknown,
        },
        "items": rows,
    }


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    """Écrit un CSV lisible par tableur, avec encodage UTF-8."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def write_json_file(path: Path, payload: dict[str, Any]) -> None:
    """Écrit un document JSON UTF-8 indenté en créant les dossiers parents si nécessaire."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def ping_ttl(address: str, timeout: float) -> int | None:
    """Envoie un ping unique et extrait le TTL, sans dépendance externe."""
    if sys.platform == "win32":
        command = ["ping", "-n", "1", "-w", str(max(1, int(timeout * 1000))), address]
    else:
        command = ["ping", "-c", "1", "-W", str(max(1, int(timeout))), address]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=timeout + 1,
            check=False,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("La commande ping est introuvable sur ce système.") from exc
    except subprocess.TimeoutExpired:
        return None
    match = re.search(r"\bttl\s*[=:]\s*(\d+)", completed.stdout + completed.stderr, re.IGNORECASE)
    return int(match.group(1)) if completed.returncode == 0 and match else None


def port_is_open(address: str, port: int, timeout: float) -> bool:
    """Teste une connexion TCP sur un port standard de découverte."""
    try:
        with socket.create_connection((address, port), timeout=timeout):
            return True
    except OSError:
        return False


def fingerprint_host(address: str, timeout: float) -> dict[str, str] | None:
    """Réalise une empreinte légère d'un hôte et retourne les hôtes joignables."""
    ttl = ping_ttl(address, timeout)
    open_ports = [
        port for port in DEFAULT_PORTS if port_is_open(address, port, timeout)
    ]
    if ttl is None and not open_ports:
        return None

    if ttl is None and any(port in open_ports for port in (445, 3389, 5985)):
        os_guess = "Windows (estimé)"
        confidence = "Faible"
        method = "Ports TCP indicatifs (SMB/RDP/WinRM)"
    elif ttl is None and 22 in open_ports and not any(
        port in open_ports for port in (445, 3389, 5985)
    ):
        os_guess = "Linux/Unix (estimé)"
        confidence = "Faible"
        method = "Port SSH ouvert (heuristique)"
    elif ttl is None:
        os_guess = "Inconnu"
        confidence = "Aucune"
        method = "Ports TCP uniquement"
    elif ttl <= 64:
        os_guess = "Linux/Unix (estimé)"
        confidence = "Faible"
        method = f"TTL ICMP ({ttl}, heuristique)"
    elif ttl <= 128:
        os_guess = "Windows (estimé)"
        confidence = "Faible"
        method = f"TTL ICMP ({ttl}, heuristique)"
    else:
        os_guess = "Équipement réseau/autre (estimé)"
        confidence = "Faible"
        method = f"TTL ICMP ({ttl}, heuristique)"

    return {
        "ip": address,
        "hostname": "",
        "os": os_guess,
        "version": "",
        "detection_method": method,
        "confidence": confidence,
        "open_ports": ";".join(map(str, open_ports)),
    }


def scan_network(network: str, timeout: float, max_hosts: int) -> list[dict[str, str]]:
    """Scanne une plage IPv4 explicite, avec un nombre limité de workers."""
    try:
        parsed_network = ipaddress.ip_network(network, strict=False)
    except ValueError as exc:
        raise ValueError(f"Plage CIDR invalide : {network!r}.") from exc
    if parsed_network.version != 4:
        raise ValueError("Seules les plages IPv4 sont prises en charge.")
    host_count = parsed_network.num_addresses
    if parsed_network.prefixlen < 31:
        host_count -= 2
    if host_count > max_hosts:
        raise ValueError(
            f"La plage contient {host_count} hôtes (limite : {max_hosts}). "
            "Réduisez le CIDR ou augmentez --max-hosts."
        )

    addresses = [str(address) for address in parsed_network.hosts()]
    with ThreadPoolExecutor(max_workers=32) as executor:
        fingerprints = executor.map(
            lambda address: fingerprint_host(address, timeout), addresses
        )
        return [fingerprint for fingerprint in fingerprints if fingerprint is not None]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Découverte IPv4 autorisée, versions EOL et rapport d'obsolescence des OS."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    scan = commands.add_parser("scan", help="Découvrir les hôtes d'une plage IPv4")
    scan.add_argument("--cidr", required=True, help="Plage autorisée, par ex. 192.168.10.0/24")
    scan.add_argument("--output", type=Path, default=Path("inventaire_scan.csv"))
    scan.add_argument("--json-output", type=Path, default=None, help="Export JSON horodaté optionnel")
    scan.add_argument("--timeout", type=float, default=1.0)
    scan.add_argument("--max-hosts", type=int, default=MAX_HOSTS)

    versions = commands.add_parser("versions", help="Lister les versions et dates EOL d'un OS donné")
    versions.add_argument("--os", dest="os_name", required=True, help="Ex. Ubuntu, Windows Server, ESXi, CentOS")
    versions.add_argument("--offline", action="store_true", help="Utiliser le catalogue local data/eol_catalog.json")
    versions.add_argument("--catalog", type=Path, default=None, help="Chemin d'un catalogue EOL JSON personnalisé")
    versions.add_argument("--json-output", type=Path, default=None, help="Enregistrer la sortie au format JSON")

    report = commands.add_parser("report", help="Générer un rapport EOL depuis un inventaire CSV")
    report.add_argument("--inventory", type=Path, required=True)
    report.add_argument("--output", type=Path, default=Path("rapport_obsolescence.csv"))
    report.add_argument("--json-output", type=Path, default=None, help="Export JSON horodaté avec synthèse")
    report.add_argument("--offline", action="store_true", help="Utiliser le catalogue EOL local hors-ligne")
    report.add_argument("--catalog", type=Path, default=None, help="Chemin d'un catalogue EOL JSON personnalisé")
    report.add_argument(
        "--supervision-exit",
        action="store_true",
        help="Retourner le code supervision (0=OK, 1=WARNING, 2=CRITICAL si équipement obsolète).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "scan":
            if args.timeout <= 0:
                raise ValueError("--timeout doit être supérieur à zéro.")
            if args.max_hosts < 1:
                raise ValueError("--max-hosts doit être supérieur à zéro.")
            rows = scan_network(args.cidr, args.timeout, args.max_hosts)
            write_csv(args.output, SCAN_FIELDS, rows)
            if args.json_output is not None:
                payload = {
                    "schema_version": "1.0",
                    "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                    "module": "audit_scan",
                    "cidr": args.cidr,
                    "host_count": len(rows),
                    "hosts": rows,
                }
                write_json_file(args.json_output, payload)
            print(f"{len(rows)} hôte(s) joignable(s) écrit(s) dans {args.output}.")
        elif args.command == "versions":
            payload = list_os_versions(args.os_name, offline=args.offline, catalog_path=args.catalog)
            if args.json_output is not None:
                write_json_file(args.json_output, payload)
                print(f"{payload['count']} version(s) de {payload['product']} écrites dans {args.json_output}.")
            else:
                print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            inventory = load_inventory(args.inventory)
            rows = create_report(inventory, offline=args.offline, catalog_path=args.catalog)
            write_csv(args.output, REPORT_FIELDS, rows)
            summary = summarize_report(rows)
            if args.json_output is not None:
                write_json_file(args.json_output, summary)
            print(
                f"Rapport de {len(rows)} équipement(s) écrit dans {args.output} "
                f"(obsolètes={summary['summary']['obsolete']}, "
                f"supportés={summary['summary']['supported']}, "
                f"inconnus={summary['summary']['unknown_or_ambiguous']})."
            )
            if args.supervision_exit:
                return int(summary["exit_code"])
    except (OSError, RuntimeError, urllib.error.URLError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
