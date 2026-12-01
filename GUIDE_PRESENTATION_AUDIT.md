# Guide de présentation — Audit d’obsolescence des systèmes

Ce document explique le prototype d’audit d’obsolescence, son fonctionnement,
ses fichiers, ses commandes et les précautions à présenter lors d’une
démonstration ou d’un oral.

## 1. Présentation du projet

### Objectif

L’objectif est d’aider un administrateur à repérer les systèmes qui risquent
d’être en fin de support ou qui sont déjà obsolètes. Le programme rassemble
deux fonctions :

1. Découvrir les hôtes joignables dans une plage IPv4 que l’on est autorisé à
   tester et produire un inventaire préliminaire.
2. Lire un inventaire CSV contenant les systèmes et leurs versions, interroger
   une source de dates de fin de vie et produire un rapport CSV.

### Pourquoi suivre la fin de support ?

Après la fin de support, un système peut ne plus recevoir les correctifs de
sécurité ou la maintenance habituelle de son éditeur. Un inventaire daté permet
de repérer les machines à étudier en priorité et de planifier une mise à niveau,
un remplacement ou une autre mesure validée par l’organisation.

### Périmètre réel du prototype

Le rapport EOL a besoin d’un nom d’OS et d’une version connus. Le scanner, lui,
ne déduit pas de manière fiable la version complète d’un système. Il propose
une estimation de famille (par exemple Linux/Unix ou Windows), qu’un
administrateur doit confirmer et compléter avant l’analyse EOL.

Le prototype ne remplace donc ni un outil d’inventaire authentifié, ni une
solution de gestion de parc, ni une analyse de vulnérabilités. Il fournit un
point de départ automatisé et explicable.

### Quel problème métier ce prototype cherche-t-il à résoudre ?

Une équipe informatique ne peut pas planifier correctement la maintenance si
elle ne sait pas quelles machines existent, quelle version elles utilisent et
quand leur support se termine. Le travail consiste à transformer une liste
d’équipements en informations de cycle de vie comparables, afin d’aider à
prioriser une vérification et une action de mise à niveau.

La démarche suit donc une chaîne simple : **découvrir → inventorier → comparer
au cycle de vie → rapporter**. Le rapport fournit une aide à la décision, pas
une décision automatique de remplacement.

## 2. Fichiers livrés

| Fichier | Rôle |
|---|---|
| `audit_obsolescence.py` | Script Python : commandes, scan, lecture CSV, recherche EOL et écriture du rapport. |
| `inventaire_exemple.csv` | Petit inventaire fictif pour tester la commande de rapport. |
| `rapport_reference.csv` | Exemple de rapport généré depuis l’inventaire fictif et l’API EOL. |
| `test_audit_obsolescence.py` | Tests automatisés des principales fonctions et cas limites. |
| `README.md` | Guide court pour installer/utiliser le script et lancer les tests. |
| `GUIDE_PRESENTATION_AUDIT.md` | Présent guide détaillé pour comprendre et présenter le travail. |

Les adresses `192.0.2.10`, `198.51.100.20` et `203.0.113.30` dans les fichiers
d’exemple appartiennent à des plages réservées à la documentation. Ce sont des
valeurs fictives, pas des machines de l’entreprise ni des adresses extraites du
cahier des charges.

## 3. Architecture et déroulement

### A. Commande `scan`

La commande reçoit une plage CIDR explicite, par exemple `192.0.2.0/29`.
Le module `ipaddress` vérifie qu’il s’agit d’une plage IPv4 et calcule les
adresses hôtes à tester. Le script refuse par défaut les plages de plus de
4 096 hôtes, afin de limiter les erreurs de saisie et les scans trop larges.

Pour chaque adresse, le programme :

1. Envoie un ping et tente d’extraire le TTL (« Time To Live ») de la réponse.
2. Teste une connexion TCP sur les ports courants `22`, `80`, `443`, `445`,
   `3389` et `5985`.
3. Garde uniquement les adresses qui répondent au ping ou à au moins un test
   TCP.
4. Enregistre les résultats dans un CSV.

Les tests réseau sont exécutés avec un nombre limité de tâches concurrentes
pour éviter de lancer tous les tests séquentiellement. Si un ping est bloqué,
un port ouvert peut quand même faire apparaître l’hôte dans l’inventaire.

#### Fingerprinting et interprétation

Le TTL sert uniquement d’indice : les valeurs jusqu’à 64 suggèrent Linux/Unix,
les valeurs jusqu’à 128 suggèrent Windows, et les valeurs supérieures suggèrent
un équipement réseau ou un autre système. Si le ping ne répond pas, les ports
445, 3389 et 5985 peuvent suggérer Windows ; le port 22 seul peut suggérer
Linux/Unix.

Ces indices sont volontairement accompagnés d’une confiance faible. Les
équipements réseau, les paramètres locaux, le routage et les pare-feux peuvent
modifier ou masquer les réponses. L’ouverture du port 22, par exemple, ne
prouve pas que la machine est Linux. Le scanner n’effectue ni connexion avec
identifiant, ni lecture du registre ou des fichiers de version.

### Pourquoi ces choix techniques ?

| Choix | Justification | Compromis ou limite |
|---|---|---|
| Python et bibliothèque standard | Faciliter la lecture, l’exécution et la reprise du prototype sans installer de dépendances tierces. | Le projet reste un outil en ligne de commande simple ; il ne bénéficie pas de fonctions d’inventaire d’un produit spécialisé. |
| Deux commandes (`scan` et `report`) | Séparer la découverte réseau de l’analyse EOL : on peut produire un rapport à partir d’un inventaire existant sans scanner le réseau. | Il faut préparer puis fournir un CSV correct entre les deux étapes. |
| Plage CIDR entrée explicitement | Cibler un réseau connu plutôt que balayer implicitement d’autres plages ; `ipaddress` valide et calcule les adresses. | Cette protection technique ne remplace pas l’autorisation du responsable du réseau. |
| Plafond de 4 096 hôtes et délais d’attente | Réduire le risque d’une saisie trop large et empêcher qu’un hôte silencieux bloque indéfiniment le processus. | Les plages plus grandes doivent être découpées ou le plafond ajusté avec une validation opérationnelle. |
| Ping **et** connexions TCP | Un hôte peut bloquer ICMP mais accepter un service TCP ; les deux indices augmentent les chances de le repérer. | Un port ouvert ne prouve pas à lui seul la présence d’un OS précis. |
| TTL et ports en guise d’empreinte légère | Donner une première indication sans identifiant ni collecte intrusive sur les machines. | Le résultat est seulement une hypothèse, à faible confiance ; il ne fournit pas la version exacte. |
| CSV pour l’entrée et la sortie | Un format simple à échanger, à vérifier et à ouvrir dans un tableur, généralement adapté à un inventaire préexistant. | Les noms de colonnes attendus doivent être respectés et les données doivent être vérifiées. |
| API publique endoflife.date | Éviter de recopier et maintenir manuellement une base de dates susceptible d’évoluer ; identifier la source dans le résultat. | La génération du rapport nécessite Internet ; vérifier les dates officielles et les conditions d’édition auprès du fournisseur. |
| Mise en cache des cycles pendant une exécution | Télécharger une seule fois les données d’un produit même si plusieurs machines partagent le même OS. | Il ne s’agit pas d’un cache persistant : l’exécution suivante interrogera de nouveau l’API. |
| Refuser une correspondance ambiguë | Empêcher l’attribution silencieuse d’une date EOL à la mauvaise édition ou au mauvais cycle. | L’opérateur doit préciser la version ou l’édition avant d’obtenir une date exploitable. |
| Tests avec réponses réseau simulées | Vérifier les règles de décision et les erreurs sans dépendre d’un réseau en service ni lancer de scan réel. | Les tests valident le comportement du code simulé, pas l’accessibilité de chaque machine du réseau cible. |

Un point important à expliquer est que le scanner **ne remplit pas à lui seul
un inventaire exploitable pour le calcul EOL** : il produit une découverte
préliminaire, puis il faut confirmer et compléter le système et sa version.
Cette séparation est volontaire et reflète les limites des observations
réseau non authentifiées.

Le CSV du scan comporte les colonnes suivantes :

| Colonne | Signification |
|---|---|
| `ip` | Adresse de l’hôte détecté. |
| `hostname` | Nom d’hôte, vide dans cette version du scanner. |
| `os` | Famille de système estimée, ou `Inconnu`. |
| `version` | Version exacte, non détectée et laissée vide. |
| `detection_method` | Indice utilisé pour proposer l’estimation. |
| `confidence` | Niveau de confiance (`Faible` pour les heuristiques). |
| `open_ports` | Ports testés qui ont accepté la connexion TCP. |

### B. Préparer et lire l’inventaire

La commande `report` attend un fichier CSV au minimum doté des colonnes :

```csv
ip,os,version
192.0.2.10,Ubuntu,20.04
```

La colonne `hostname` est facultative :

```csv
ip,hostname,os,version
192.0.2.10,serveur-ubuntu,Ubuntu,20.04
```

Le lecteur ouvre le fichier en UTF-8, accepte aussi un éventuel marqueur UTF-8
produit par un tableur et vérifie la présence des colonnes requises. Il valide
ensuite chaque adresse IP. Une colonne obligatoire manquante ou une adresse
invalide génère une erreur explicite au lieu de produire un rapport trompeur.

Après un scan, l’inventaire découvert est incomplet : il faut au minimum
compléter `os` et `version` avec des informations confirmées avant de produire
un rapport EOL fiable. Les noms de colonnes doivent rester exactement
`ip`, `os` et `version` (et éventuellement `hostname`).

### C. Chercher les cycles et dates EOL

La fonction de correspondance associe certains noms usuels d’OS à des
identifiants de produit, par exemple :

- `Ubuntu` → `ubuntu`
- `Debian` → `debian`
- `Windows Server` → `windows-server`
- `Red Hat Enterprise Linux` → `rhel`

Le programme télécharge la liste des cycles du produit depuis l’API publique
`https://endoflife.date/api/{produit}.json`. Les cycles contiennent notamment
les dates de fin de vie publiées. La réponse est mise en cache pendant la
création d’un rapport : plusieurs machines du même produit ne provoquent pas
plusieurs téléchargements.

La version saisie est comparée au cycle, au libellé de version ou à la version
la plus récente indiquée par l’API. Une version de correctif peut être
rattachée à son cycle (par exemple `22.04.5` au cycle Ubuntu `22.04`) lorsqu’il
n’existe qu’une correspondance raisonnable. Si plusieurs cycles correspondent,
le programme marque la version comme ambiguë au lieu de choisir arbitrairement.

Une date de fin de vie absente dans l’API est signalée comme indisponible : le
programme n’invente pas de date. De même, un produit ou une version inconnus
sont signalés dans le résultat. L’accès Internet en HTTPS est nécessaire à la
recherche des cycles ; une erreur réseau est remontée au lieu de fabriquer un
rapport de succès.

### D. Calculer le statut et produire le rapport

La date EOL est comparée à la date locale du jour :

- date déjà passée : `Obsolète` ;
- fin de support aujourd’hui : `Fin de support aujourd'hui` ;
- date dans les 90 prochains jours : `Fin de support sous 90 jours` ;
- date au-delà de 90 jours : `Support actif`.

Le rapport contient :

| Colonne | Signification |
|---|---|
| `ip` | Adresse IP de l’inventaire. |
| `hostname` | Nom d’hôte s’il est fourni. |
| `os` | Système déclaré dans l’inventaire. |
| `version` | Version déclarée dans l’inventaire. |
| `eol_date` | Date EOL communiquée par la source, si trouvée. |
| `status` | Statut calculé ou raison pour laquelle il n’a pas pu l’être. |
| `source` | Source EOL utilisée. |
| `notes` | Cycle trouvé ou explication complémentaire. |

Le fichier est écrit en UTF-8 avec marqueur BOM, afin de faciliter l’ouverture
des caractères accentués dans les tableurs Windows.

## 4. Lancer le projet

Python 3.10 ou ultérieur est recommandé. Le script utilise uniquement la
bibliothèque standard de Python : aucune installation de paquet tiers n’est
nécessaire.

Ouvrir PowerShell dans le dossier qui contient les fichiers puis lancer les
tests :

```powershell
py -3 -m unittest -v
```

Générer un rapport à partir des données fictives :

```powershell
py -3 audit_obsolescence.py report --inventory inventaire_exemple.csv --output rapport_obsolescence.csv
```

Le fichier `rapport_obsolescence.csv` est créé dans le dossier courant. Le
rapport `rapport_reference.csv` fourni avec le projet est un exemple déjà
généré ; les dates sont celles obtenues lors de cette génération et l’API peut
évoluer.

Exécuter le scan uniquement sur une plage autorisée :

```powershell
py -3 audit_obsolescence.py scan --cidr 192.0.2.0/29 --output inventaire_scan.csv
```

La plage CIDR ci-dessus est réservée à la documentation : elle illustre la
syntaxe et ne doit pas être présentée comme un vrai réseau. Pour un test réel,
remplacer cette plage par celle explicitement autorisée par le responsable de
l’infrastructure.

Options disponibles pour le scan :

```powershell
py -3 audit_obsolescence.py scan --help
```

- `--cidr` : plage IPv4 explicitement fournie (obligatoire).
- `--output` : CSV du scan (par défaut `inventaire_scan.csv`).
- `--timeout` : délai d’attente en secondes pour chaque test (par défaut `1.0`).
- `--max-hosts` : plafond d’hôtes accepté (par défaut `4096`).

Options disponibles pour le rapport :

```powershell
py -3 audit_obsolescence.py report --help
```

- `--inventory` : inventaire CSV source (obligatoire).
- `--output` : rapport CSV de sortie (par défaut `rapport_obsolescence.csv`).

## 5. Résultat de démonstration

L’inventaire fictif fourni contient Ubuntu 20.04, Debian 10 et Red Hat
Enterprise Linux 7. Dans le rapport de référence généré le 19 octobre 2026,
les trois versions sont signalées `Obsolète`, avec les dates publiées par
l’API lors de l’exécution :

| OS fictif | Version | Date EOL du rapport | Résultat |
|---|---:|---:|---|
| Ubuntu | 20.04 | 2025-05-31 | Obsolète |
| Debian | 10 | 2024-06-30 | Obsolète |
| Red Hat Enterprise Linux | 7 | 2024-06-30 | Obsolète |

Cette démonstration montre le traitement CSV → API EOL → rapport, mais ne
décrit pas un parc réel. Il ne faut pas déduire que ces machines ou ces
adresses IP appartiennent au réseau du sujet.

## 6. Tests automatisés

Le fichier `test_audit_obsolescence.py` utilise `unittest`. Les tests couvrent :

1. la reconnaissance de noms d’OS courants ;
2. la correspondance d’une version exacte et d’une version de correctif ;
3. la détection d’une version correspondant à plusieurs cycles ;
4. le classement des dates EOL ;
5. la lecture d’un inventaire CSV et le rejet d’une adresse invalide ;
6. le téléchargement EOL simulé et la réutilisation des données d’un produit ;
7. la production d’un état ambigu sans deviner de date ;
8. l’estimation à partir du TTL ou des ports quand le ping est bloqué ;
9. le refus d’une plage réseau dépassant le plafond d’hôtes.

Les tests du scanner remplacent les appels réseau par des réponses simulées.
L’exécution des tests ne lance donc pas de scan sur le réseau.

## 7. Sécurité, limites et améliorations possibles

### Sécurité et précautions

- Ne scanner que les réseaux pour lesquels une autorisation explicite a été
  obtenue.
- Ne pas augmenter `--max-hosts` sans examiner l’impact du scan sur le réseau.
- Le scan utilise ICMP et des connexions TCP courtes vers les ports indiqués ;
  il ne tente ni authentification ni exploitation de vulnérabilité.
- Le rapport contient des adresses et des informations système : traiter le
  fichier comme un inventaire potentiellement sensible.
- L’API est une source externe ; vérifier la date et la politique de support
  auprès de l’éditeur pour les décisions opérationnelles.

### Limites

- Le scan ne détecte pas la version exacte du système et ne résout pas les
  noms d’hôte.
- Les estimations OS par TTL et ports ne sont pas une preuve de l’OS.
- Seuls certains produits et noms usuels sont associés à un catalogue EOL.
- Une édition particulière, un support étendu ou un contrat fournisseur peut
  changer la date applicable à une machine.
- Le rapport dépend de la disponibilité et du contenu actuel de l’API.
- Il s’agit d’un prototype en ligne de commande, pas d’une application avec
  interface graphique, historique, authentification ou stockage central.

### Améliorations envisageables

- Importer un inventaire authentifié issu d’un outil de gestion de parc.
- Ajouter une source de fingerprinting autorisée qui collecte OS et version
  avec des identifiants et protocoles approuvés.
- Ajouter d’autres produits et gérer les éditions spécifiques.
- Produire un rapport HTML ou un tableau de bord avec filtres et priorités.
- Ajouter une politique de cache/historique et une date de collecte visible.
- Permettre une configuration vérifiée des ports et délais adaptés au réseau.

## 8. Proposition de présentation orale

> « J’ai développé un prototype Python pour aider au repérage des systèmes
> obsolètes, parce que connaître les équipements et leurs versions est
> nécessaire pour planifier leur maintenance avant la fin du support. J’ai
> séparé le travail en deux étapes : une commande de découverte sur une plage
> IPv4 autorisée et une commande qui analyse un inventaire CSV existant.
>
> J’ai choisi Python et le CSV pour que le prototype reste simple à lancer et
> facile à échanger avec un tableur. Pour éviter de maintenir manuellement les
> dates, le rapport interroge l’API endoflife.date, puis compare la date EOL au
> jour courant. Le rapport contient la version, la date et un statut comme
> “Support actif” ou “Obsolète”.
>
> Le scan teste un ping et quelques ports standard : j’ai choisi ces deux
> types de signaux pour conserver une chance de détecter un hôte lorsque l’un
> des protocoles est bloqué. Le TTL et les ports donnent seulement des
> heuristiques, avec une confiance faible. Ils ne détectent pas la version
> exacte ; j’ai donc séparé cette découverte du calcul EOL et il faut vérifier
> l’inventaire avant de s’appuyer sur le rapport.
>
> J’ai aussi ajouté une limite de taille à la plage et des délais d’attente
> pour réduire le risque d’un scan accidentellement trop large ou bloqué.
> Enfin, les versions ambiguës sont signalées au lieu de choisir une date au
> hasard, et les tests simulent les réponses réseau pour vérifier la logique
> sans contacter un réseau réel.
>
> Pour la démonstration, j’utilise uniquement un inventaire fictif. Aucun scan
> réseau réel n’a été fait. Pour un usage réel, il faudrait une autorisation,
> des versions confirmées et une validation des dates par les éditeurs. »

### Démonstration courte

1. Montrer `inventaire_exemple.csv` et préciser que les adresses sont
   fictives/réservées à la documentation.
2. Lancer la commande `report` avec cet inventaire.
3. Ouvrir le CSV produit et expliquer les colonnes `eol_date`, `status`,
   `source` et `notes`.
4. Lancer `py -3 -m unittest -v` pour montrer les tests sans scanner le réseau.
5. Expliquer le scan et son autorisation requise sans le lancer sur une plage
   réelle pendant l’oral.
