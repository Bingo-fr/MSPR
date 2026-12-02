# Guide de contribution — NTL-SysToolbox (MSPR TPRE511)

Ce document définit les règles Git, de sécurité et de qualité appliquées par l'équipe sur le dépôt **NTL-SysToolbox**.

## 1. Workflow Git (branches)

- `main` : branche stable et démontrable (versions validées, taguées `v1.0.0`, etc.). **Aucun push direct** sans relecture.
- `develop` : branche d'intégration regroupant les fonctionnalités validées avant merge vers `main`.
- `feature/<module>-<sujet>` : développement d'une fonctionnalité (ex. `feature/backup-mysql`, `feature/diagnostic-winrm`).
- `fix/<module>-<sujet>` : correction d'un bug.
- `docs/<sujet>` : ajout ou mise à jour de documentation.

> Éviter les accents, espaces et majuscules dans les noms de branches pour garantir la compatibilité entre Windows, Linux et les outils CI.

## 2. Convention de commits (Conventional Commits)

Format attendu : `<type>(<portée>): <description courte>`

Types recommandés :
- `feat` : nouvelle fonctionnalité (`feat(backup): ajout export CSV par table`)
- `fix` : correction de bug (`fix(diagnostic): utilisation use_last_error sous Windows`)
- `docs` : documentation (`docs(readme): ajout guide d'installation`)
- `test` : ajout ou correction de tests (`test(audit): ajout test commande versions`)
- `refactor` : refactorisation sans changement fonctionnel
- `chore` : outillage, configuration, `.gitignore`

## 3. Sécurité et gestion des secrets

- **Interdiction absolue** de committer des mots de passe, tokens, clés SSH/TLS, fichiers `.env` ou dumps de production (`*.sql`, `*.csv` contenant des données sensibles).
- Tous les identifiants sont injectés via des **variables d'environnement** ou un fichier `.env` local (ignoré par `.gitignore`), documenté dans `.env.example`.
- Ne jamais versionner de code dans une archive `.zip` : toujours committer les fichiers sources directement pour permettre la revue de code (`git diff`).

## 4. Qualité et Pull Requests

Avant d'ouvrir une Pull Request vers `develop` ou `main` :
1. Exécuter l'ensemble des tests unitaires :
   ```bash
   python3 -m unittest discover -v
   ```
2. Vérifier `git status` et `git diff` afin de s'assurer qu'aucun fichier sensible ou temporaire n'est inclus.
3. Mettre à jour `README.md` (ou la documentation correspondante dans `docs/`) si une commande ou une option CLI change.
4. Faire relire la PR par au moins un autre membre du groupe avant le merge.
