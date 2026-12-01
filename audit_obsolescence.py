"""Découverte réseau autorisée et rapport d'obsolescence des systèmes."""

from __future__ import annotations

import argparse
import csv
import ipaddress
import json
import re
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any


API_URL = "https://endoflife.date/api/{product}.json"
API_SOURCE = "https://endoflife.date"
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
)


def product_for_os(os_name: str) -> str | None:
    """Associe un nom d'OS courant à un produit endoflife.date connu."""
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


def load_inventory(path: Path) -> list[dict[str, str]]:
    """Lit et valide l'inventaire CSV fourni par l'utilisateur."""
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
            try:
                ipaddress.ip_address(ip_value)
            except ValueError as exc:
                raise ValueError(f"Adresse IP invalide à la ligne {line_number} : {ip_value!r}.") from exc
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
) -> list[dict[str, str]]:
    """Enrichit un inventaire à l'aide des dates publiées par endoflife.date."""
    releases_by_product: dict[str, list[dict[str, Any]]] = {}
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
            releases_by_product[product] = fetch_releases(product)
        releases = releases_by_product[product]
        try:
            release = match_release(item["version"], releases)
        except ValueError as exc:
            result.update(
                eol_date="",
                status="Version ambiguë",
                source=API_SOURCE,
                notes=str(exc),
            )
            results.append(result)
            continue
        if release is None:
            result.update(
                eol_date="",
                status="Version non trouvée",
                source=API_SOURCE,
                notes=f"Aucun cycle correspondant à « {item['version']} »",
            )
        else:
            eol_date, status = eol_status(release.get("eol"), today)
            cycle = str(release.get("cycle", ""))
            label = str(release.get("releaseLabel", "")).strip()
            result.update(
                eol_date=eol_date,
                status=status,
                source=API_SOURCE,
                notes=f"Cycle {cycle}" + (f" — {label}" if label else ""),
            )
        results.append(result)
    return results


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    """Écrit un CSV lisible par tableur, avec encodage UTF-8."""
    with path.open("w", encoding="utf-8-sig", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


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
        description="Découverte IPv4 autorisée et rapport d'obsolescence des OS."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    scan = commands.add_parser("scan", help="Découvrir les hôtes d'une plage IPv4")
    scan.add_argument("--cidr", required=True, help="Plage autorisée, par ex. 192.0.2.0/29")
    scan.add_argument("--output", type=Path, default=Path("inventaire_scan.csv"))
    scan.add_argument("--timeout", type=float, default=1.0)
    scan.add_argument("--max-hosts", type=int, default=MAX_HOSTS)

    report = commands.add_parser("report", help="Générer un rapport EOL depuis un inventaire CSV")
    report.add_argument("--inventory", type=Path, required=True)
    report.add_argument("--output", type=Path, default=Path("rapport_obsolescence.csv"))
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
            print(f"{len(rows)} hôte(s) joignable(s) écrit(s) dans {args.output}.")
        else:
            inventory = load_inventory(args.inventory)
            rows = create_report(inventory)
            write_csv(args.output, REPORT_FIELDS, rows)
            print(f"Rapport de {len(rows)} équipement(s) écrit dans {args.output}.")
    except (OSError, RuntimeError, urllib.error.URLError, ValueError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
