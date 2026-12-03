# Politique de sécurité — NTL-SysToolbox

## Gestion des secrets

- **Aucun secret en clair** (mots de passe, clés privées SSH, certificats, fichiers `.env`, `config.ini`, `config/config.json`, dumps `.sql`/`.sql.gz`, exports CSV métier) ne doit être committé dans ce dépôt.
- Les secrets sont injectés exclusivement par variables d'environnement ou fichier `.env` local (exclu via `.gitignore`).
- Lors de l'exécution de `mysqldump` / `mysql`, les identifiants ne sont jamais passés en argument de ligne de commande (utilisation de `MYSQL_PWD` ou fichier temporaire supprimé immédiatement).
- Les comptes MariaDB/MySQL dédiés appliquent le principe de moindre privilège : `ntl_backup` (`SELECT, LOCK TABLES, SHOW VIEW, TRIGGER, EVENT ON wms.*`) pour la sauvegarde et `ntl_diag` (`SELECT ON wms.*` uniquement) pour le diagnostic.

## Réseau & Audit

- La découverte réseau (`audit scan`) ne doit être exécutée que sur des plages IPv4 explicitement autorisées par la DSI (limite par défaut : 4 096 hôtes).
- En environnement de production, activer **WinRM HTTPS (port 5986)** avec certificat PKI interne et privilégier l'authentification SSH par clé Ed25519.

## Signalement d'une vulnérabilité

Si vous détectez une fuite de secret ou une faille de sécurité :
1. Révoquez immédiatement le secret exposé (rotation du mot de passe / clé).
2. Contactez le référent Git/Sécurité de l'équipe sans exposer le secret dans une issue publique.
