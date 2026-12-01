
## Diagnostic local et supervision

Le package `diagnostic` sépare l'orchestration (`core.py`), les services locaux
(`services.py`), les métriques (`metrics.py`), la sérialisation (`output.py`) et
la CLI (`cli.py`). Il n'effectue aucun scan réseau. Les services locaux sont
pris en charge sur Windows et Linux; CPU, mémoire et disponibilité sont mesurés
sur ces systèmes, et l'espace disque utilise le volume système (Windows) ou `/`
(Linux). Une fonction non prise en charge ou inaccessible est signalée comme
une erreur dans le rapport, sans valeur inventée.

La CLI écrit par défaut un document JSON sur la sortie standard :

```powershell
py -3 -m diagnostic
py -3 -m diagnostic --metrics cpu,memory,disk,uptime --output diagnostic.json
py -3 -m diagnostic --no-services --metrics cpu,disk
```

Le JSON est versionné (`schema_version`) et contient l'horodatage UTC, l'hôte,
l'état global (`ok`, `degraded` ou `error`) et un tableau `checks`. Chaque
contrôle comprend `name`, `status`, `value`, `unit` et `error`; une erreur
partielle apparaît donc dans le document machine-readable. La CLI renvoie le
code 0 si tous les contrôles réussissent, 1 si le rapport contient une erreur,
et 2 pour une erreur d'argument ou d'écriture. Les métriques CPU et mémoire
sont des pourcentages/valeurs en octets; le disque et la mémoire fournissent
également capacité, usage et espace disponible; l'uptime est en secondes.

Les tests du diagnostic sont inclus dans la suite existante :

```powershell
py -3 -m unittest -v
```
