# Audit d'obsolescence des systèmes

Outil autonome en Python 3.10+ pour découvrir les hôtes joignables d'une plage
IPv4 autorisée, lire un inventaire CSV et produire un rapport CSV de fin de vie.
Il n'installe aucune dépendance tierce.

## Découverte et fingerprinting

Avant tout scan, vérifier l'autorisation explicite du propriétaire du réseau.
Le scanner ne contacte que les adresses de la plage CIDR donnée et teste un
ensemble limité de ports TCP courants (22, 80, 443, 445, 3389 et 5985), ainsi
qu'un ping. Il refuse par défaut les plages de plus de 4 096 adresses.

```powershell
py -3 audit_obsolescence.py scan --cidr 192.0.2.0/29 --output inventaire_scan.csv
```

Les adresses dans la plage de documentation `192.0.2.0/29` ci-dessus sont un
exemple à remplacer par une plage dont le scan est autorisé. Le fingerprinting du système repose sur le TTL ICMP et quelques ports courants
(SMB/RDP/WinRM ou SSH) et reste indicatif : les pare-feux, le routage et les
valeurs TTL personnalisées peuvent induire une mauvaise classification.
Le scan ne déduit pas la version exacte de l'OS ; la renseigner dans l'inventaire
avant de demander le rapport.

## Inventaire CSV et rapport EOL

L'inventaire doit contenir `ip`, `os` et `version`. La colonne `hostname` est
facultative. La version doit correspondre au cycle publié par endoflife.date
(par exemple `22.04` pour Ubuntu). Une version ambiguë est signalée plutôt que
de sélectionner arbitrairement une date.

```powershell
py -3 audit_obsolescence.py report --inventory inventaire_exemple.csv --output rapport_obsolescence.csv
```

Le rapport contient l'adresse, le nom, l'OS, la version, la date EOL, l'état et
la source. Il faut un accès HTTPS à `endoflife.date` pour charger les cycles ;
les erreurs réseau ou réponses invalides sont signalées et interrompent la
génération. Les OS ou versions non reconnus sont indiqués dans le rapport.

`inventaire_exemple.csv` utilise exclusivement des adresses réservées à la
documentation et des versions d'exemple : ce n'est pas un inventaire réel.

## Tests

```powershell
py -3 -m unittest -v
```
