
## NTL-SysToolbox

L'outil est destiné à Windows et Linux. Il combine un menu interactif, le
diagnostic local, la sauvegarde SQL MySQL du WMS, l'export CSV d'une table et
le rapport d'obsolescence depuis un inventaire CSV. Les modules existants
restent aussi exécutables séparément.

### Installation et configuration

Python 3.10 ou plus récent est nécessaire. Pour les fonctions WMS, installez
les outils client MySQL (`mysql` et `mysqldump`) et rendez-les accessibles dans
`PATH`. Le serveur configuré est une base MySQL.

Copiez `config.example.ini` vers `config.ini`, puis renseignez l'utilisateur et
le nom de la base. `config.ini`, les mots de passe, les dumps `.sql` et les
exports créés dans `backups/` ou `exports/` sont exclus de Git. Ne placez jamais
de secret dans un commit ou dans un ticket.

Les variables suivantes remplacent les valeurs du fichier local :
`NTL_DB_HOST`, `NTL_DB_PORT`, `NTL_DB_USER`, `NTL_DB_PASSWORD`,
`NTL_DB_NAME`, `NTL_BACKUP_DIR` et `NTL_EXPORT_DIR`. Les variables
d'environnement sont adaptées aux environnements automatisés; le mot de passe
n'est jamais passé en argument aux exécutables MySQL. S'il est absent en mode
interactif, il est demandé sans affichage et conservé dans un fichier de
configuration temporaire supprimé après l'opération.

### Utilisation

```powershell
py -3 systoolbox.py
```

Le menu propose le diagnostic local, un dump SQL du WMS, l'export CSV d'une
table et le rapport d'obsolescence depuis un inventaire. Le dump utilise un
snapshot transactionnel pour les tables InnoDB; vérifiez le moteur des tables
avant de considérer l'export comme cohérent pour l'ensemble de la base. Les
dumps et exports sont horodatés en UTC et refusent d'écraser un fichier
existant. Le client MySQL doit autoriser les opérations demandées; aucun mot de
passe ou donnée exportée n'est inclus dans le dépôt.

### Gouvernance Git

Travaillez sur des branches courtes nommées `feat/`, `fix/` ou `docs/`, puis
ouvrez une pull request vers la branche d'intégration. Gardez les commits
atomiques avec un message descriptif; ne réécrivez pas l'historique partagé et
ne poussez jamais de fichier de configuration local, de dump ou d'export.
Pour une livraison, créez un tag annoté suivant le numéro de version
(par exemple `git tag -a v1.0.0 -m "Version 1.0.0"`).
La pull request comporte une checklist et GitHub Actions exécute la suite de
tests sous Windows et Linux. Pour une branche protégée, configurez côté GitHub
la revue obligatoire et le contrôle de cette action; cette règle d'interface
GitHub ne peut pas être activée par un fichier du dépôt.

Les tests locaux se lancent avec :

```powershell
py -3 -m unittest -v
```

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

Les tests du diagnostic sont inclus dans la suite :

```powershell
py -3 -m unittest -v
```
