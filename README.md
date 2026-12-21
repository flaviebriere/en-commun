# En commun — organisation de sorties en groupe

**En commun** est une application web qui centralise l'organisation d'une sortie entre plusieurs
personnes : l'organisateur crée un événement, propose des activités, des dates et des budgets,
partage un lien d'invitation ; chaque participant vote ; l'organisateur confirme l'événement et
les résultats définitifs sont affichés.

Ce dépôt contient la **V1 utilisable** du projet décrit dans le compte-rendu :

- 📖 [Compte-rendu — version lisible en ligne](docs/compte-rendu-projet.md) (les 28 pages
  reproduites sur GitHub, sans téléchargement) ;
- 📄 [Compte-rendu — PDF original](https://github.com/flaviebriere/en-commun/raw/refs/heads/main/docs/compte-rendu-projet.pdf)
  (téléchargement direct ; le fichier est aussi dans [`docs/compte-rendu-projet.pdf`](docs/compte-rendu-projet.pdf)).

L'application repose sur :

- **Python** (Flask) pour le serveur (ADR-002) ;
- **SQLite** pour la base de données (ADR-003), avec le script SQL du rapport repris dans
  [`en_commun/schema.sql`](en_commun/schema.sql) : tables, contraintes, index, triggers et vues
  `vue_etat_votes` / `vue_resultats_votes` ;
- un **site web** adapté aux ordinateurs, tablettes et smartphones (ADR-001), sans dépendance
  front-end externe (CSS et JavaScript maison).

## Sommaire

1. [Fonctionnalités de la V1](#fonctionnalités-de-la-v1)
2. [Démarrage rapide](#démarrage-rapide)
3. [Comptes de démonstration](#comptes-de-démonstration)
4. [Configuration](#configuration)
5. [Tests](#tests)
6. [Règles métier et base de données](#règles-métier-et-base-de-données)
7. [Sécurité](#sécurité)
8. [Structure du dépôt](#structure-du-dépôt)
9. [Limites de la V1 et perspectives](#limites-de-la-v1-et-perspectives)
10. [Document de référence](#document-de-référence)

## Fonctionnalités de la V1

- **Comptes obligatoires** (ADR-004) : inscription (nom, prénom, e-mail unique, mot de passe),
  connexion, déconnexion. Toutes les pages métier exigent un compte.
- **Tableau de bord** : événements auxquels l'utilisateur participe (comme organisateur ou
  participant), avec leur statut (création en cours, en préparation, confirmé), le nombre de
  participants et de votes complets. Possibilité de coller un lien ou un code d'invitation.
- **Création d'un événement** : nom de l'événement et génération automatique d'un lien
  d'invitation unique. Le créateur devient l'organisateur et participe à son propre événement.
- **Configuration des propositions** : l'organisateur ajoute ou retire des propositions
  `ACTIVITE`, `DATE` et `BUDGET` (intitulé, montant et devise pour les budgets), sans limite de
  nombre. « Terminer la création » verrouille les propositions ; il faut au moins une activité,
  une date et un budget.
- **Invitation par lien de partage** (ADR-006) : lien à copier depuis la page de l'événement, ou
  code à coller dans le tableau de bord. La personne doit être connectée ou créer un compte pour
  rejoindre l'événement. Le lien est refusé tant que la création n'est pas terminée et devient
  inactif une fois l'événement confirmé.
- **Vote** : cases à cocher pour les activités et les dates (plusieurs choix possibles), boutons
  radio pour le budget (un seul choix). Un vote est complet et pris en compte après validation
  avec **au moins une activité, au moins une date et exactement un budget**. Le vote peut être
  modifié tant que l'événement est en préparation ; toute modification le remet en attente
  jusqu'à sa nouvelle validation.
- **Résultats en direct** : calculés par catégorie (activités, dates, budgets) uniquement à
  partir des votes complets et validés. Les propositions en tête sont mises en avant, avec
  barres de progression ; en cas d'égalité, toutes les propositions à égalité sont conservées.
  Après confirmation, les résultats deviennent définitifs.
- **Avancement des votes** : liste des participants avec leur rôle et l'état de leur vote
  (en attente / validé), compteur de votes complets et badge « Vote global complet » lorsque
  toutes les participations ont un vote complet.
- **Confirmation** : réservée à l'organisateur. Elle verrouille les invitations et les votes
  (les propositions le sont déjà depuis la fin de la création) et fige les résultats. Les
  participations sans vote complet sont signalées et ne comptent pas dans les résultats.
- **Quitter / supprimer** : un participant peut quitter un événement tant qu'il est en
  préparation (sa participation et ses choix sont supprimés). L'organisateur ne peut pas quitter
  son événement, mais peut le supprimer : toutes les données liées sont supprimées en cascade.
- **Jeu de démonstration** : une commande pour découvrir l'application avec 5 comptes et
  3 événements (en préparation, confirmé, en cours de création).

## Démarrage rapide

### Prérequis

- Python 3.10 ou plus récent (testé avec Python 3.14) ;
- SQLite est intégré à Python (module standard `sqlite3`), rien d'autre à installer ;
- aucune base de données à créer manuellement : le fichier `instance/en-commun.sqlite3` est créé
  et initialisé avec `en_commun/schema.sql` au premier démarrage.

### Installation et lancement

**Windows (PowerShell)** — depuis la racine du dépôt :

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

**macOS / Linux** :

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python app.py
```

Ouvrez ensuite <http://127.0.0.1:5000> dans un navigateur. Pour arrêter le serveur, utilisez
`Ctrl+C`.

### Charger le jeu de démonstration

Dans un second terminal (ou avant de lancer l'application) :

```powershell
.venv\Scripts\python -m flask --app app seed-demo
```

La commande est sans effet si les données de démonstration existent déjà. Elle crée les comptes
et événements ci-dessous **sans contourner les règles** : les triggers et contraintes du schéma
s'appliquent comme dans l'application.

## Comptes de démonstration

Mot de passe commun : **`demo1234`**.

| Compte | Rôle dans le jeu de démonstration |
| --- | --- |
| `alice@example.com` | Organisatrice de « Cinéma du samedi soir » (en préparation) et de « Anniversaire de Chloé » (création en cours) |
| `bob@example.com` | Participant à « Cinéma du samedi soir », organisateur de « Randonnée au parc » (confirmé) |
| `chloe@example.com` | Participante à « Cinéma du samedi soir » et à « Randonnée au parc » |
| `david@example.com` | A rejoint « Cinéma du samedi soir » mais n'a pas voté |
| `emma@example.com` | Participante à « Randonnée au parc » |

Sur une base neuve, trois événements sont créés :

1. **Cinéma du samedi soir** — en préparation, 4 participants, 3 votes complets (David n'a pas
   voté) : permet de tester la modification d'un vote, l'invitation et la confirmation.
2. **Randonnée au parc** — confirmé, avec 4 votes complets : permet de consulter des résultats
   définitifs et de vérifier que tout est verrouillé.
3. **Anniversaire de Chloé** — création en cours pour Alice : permet de tester la configuration
   des propositions et la fin de création.

## Configuration

L'application se configure par variables d'environnement (facultatif pour un lancement local) :

| Variable | Rôle | Valeur par défaut |
| --- | --- | --- |
| `SECRET_KEY` | Clé de signature des sessions et des jetons CSRF | Générée au premier démarrage et enregistrée dans `instance/secret_key` (hors Git) |
| `DATABASE` | Chemin du fichier SQLite | `instance/en-commun.sqlite3` |
| `BASE_URL` | URL publique de l'application utilisée pour construire les liens d'invitation (ex. `https://en-commun.exemple.fr`) | URL de la requête en cours |
| `HOST` | Interface d'écoute de `python app.py` | `127.0.0.1` |
| `PORT` | Port d'écoute de `python app.py` | `5000` |
| `FLASK_DEBUG` | `1` pour activer le mode débogage de Flask | `0` |

Exemple sous PowerShell :

```powershell
$env:SECRET_KEY = "une-chaine-aleatoire-longue-et-secrete"
$env:BASE_URL = "https://en-commun.exemple.fr"
.venv\Scripts\python app.py
```

Pour une mise en ligne publique, définissez au minimum `SECRET_KEY` et `BASE_URL`, désactivez
le mode débogage et placez l'application derrière un serveur WSGI et HTTPS.

Commandes Flask utiles :

| Commande | Effet |
| --- | --- |
| `.venv\Scripts\python -m flask --app app init-db` | Initialise la base si elle n'existe pas encore |
| `.venv\Scripts\python -m flask --app app seed-demo` | Insère le jeu de démonstration (sans effet s'il existe déjà) |

## Tests

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest -q
```

La suite compte **30 tests** (environ 20 secondes) :

- `tests/test_schema.py` (16 tests) : vérifie directement le schéma SQLite — contraintes,
  triggers et vues — en dehors de l'application (propositions obligatoires dans les trois
  catégories, verrouillages, unicité de l'organisateur, budget unique, invalidation d'un vote
  modifié, résultats calculés sur les seuls votes complets, cascades de suppression…) ;
- `tests/test_app.py` (14 tests) : parcours complets via le client de test Flask — comptes et
  mots de passe hachés, protection CSRF, redirections internes, création d'événement et
  configuration, invitations, vote et résultats en direct, départ, confirmation et suppression,
  données de démonstration, liens d'invitation avec `BASE_URL`.

Un workflow GitHub Actions (`.github/workflows/tests.yml`) exécute automatiquement ces tests à
chaque `push` et à chaque `pull request`.

## Règles métier et base de données

- Le script SQL du rapport (pages 16 à 28) est repris tel quel dans
  [`en_commun/schema.sql`](en_commun/schema.sql) : c'est lui qui fait foi.
- Les règles de gestion **RG01 à RG46** (pages 15 et 16 du rapport) sont garanties à deux
  niveaux : par le schéma SQLite (contraintes, triggers, vues) et, pour les contrôles d'accès et
  de saisie, par l'application. Les erreurs remontées par les triggers sont interceptées et
  affichées à l'utilisateur.
- Le tableau de traçabilité complet est dans [`docs/regles-metier.md`](docs/regles-metier.md) :
  pour chaque règle, la contrainte ou le trigger correspondant et le contrôle applicatif associé.
- Vue `vue_etat_votes` : état automatique de chaque vote (`COMPLET` ou `VIDE`).
- Vue `vue_resultats_votes` : nombre de sélections par proposition, calculé uniquement sur les
  votes complets.

## Sécurité

- Mots de passe hachés avec Werkzeug (jamais stockés ni affichés en clair).
- Requêtes SQL paramétrées et échappement automatique des gabarits Jinja.
- Jeton CSRF vérifié sur chaque requête `POST` (comparaison à temps constant) ; session
  régénérée à la connexion.
- Cookie de session `HttpOnly` et `SameSite=Lax` ; clé secrète conservée dans `instance/`
  (ignoré par Git).
- Autorisations vérifiées côté serveur à chaque action : appartenance à l'événement et rôle
  `ORGANISATEUR` pour la configuration, la confirmation et la suppression.
- Redirections limitées à des chemins internes (pas de redirection ouverte).
- Jetons d'invitation aléatoires (`secrets.token_urlsafe`, environ 192 bits) et uniques.
- Taille des requêtes limitée à 1 Mo ; validation et normalisation des saisies (longueurs,
  format d'e-mail, montants, devises).
- Les fichiers locaux (`instance/`, `.venv/`, caches, fichiers `.env`) sont exclus du dépôt par
  `.gitignore`.

## Structure du dépôt

```text
en-commun/
├── app.py                       # point d'entrée (python app.py)
├── requirements.txt             # Flask
├── requirements-dev.txt         # Flask + pytest
├── README.md
├── docs/
│   ├── compte-rendu-projet.md   # compte-rendu lisible en ligne (28 pages en images)
│   ├── compte-rendu-projet.pdf  # compte-rendu original (PDF)
│   ├── compte-rendu/
│   │   └── pages/               # images des 28 pages du compte-rendu
│   └── regles-metier.md         # traçabilité RG01 à RG46
├── .github/
│   └── workflows/
│       └── tests.yml            # intégration continue (pytest)
├── en_commun/
│   ├── __init__.py              # fabrique Flask, CSRF, utilisateur courant, pages d'erreur
│   ├── auth.py                  # inscription, connexion, déconnexion
│   ├── db.py                    # connexion SQLite, commandes init-db et seed-demo
│   ├── demo.py                  # jeu de démonstration
│   ├── events.py                # événements, propositions, invitations, votes, résultats
│   ├── formatage.py             # libellés et formatage des montants
│   ├── schema.sql               # script SQL du rapport (tables, triggers, vues)
│   ├── static/
│   │   ├── style.css            # feuille de style responsive
│   │   └── app.js               # copie du lien, confirmations, petits plus d'interface
│   └── templates/               # gabarits Jinja (accueil, auth, événements, erreurs)
└── tests/
    ├── conftest.py              # fixtures (base temporaire, client HTTP, CSRF)
    ├── test_schema.py           # tests du schéma SQL
    └── test_app.py              # tests d'intégration des parcours
```

## Limites de la V1 et perspectives

**Hors périmètre de la V1 :**

- messagerie entre participants (US15), notifications (US14) et calendrier unifié (US13) ;
- application mobile native : la V1 est un site web responsive utilisable sur smartphone
  (ADR-001) ;
- météo, répartition des dépenses, récupération de mot de passe par e-mail, modification du
  profil ou suppression de compte.

**Choix et limites à connaître :**

- **Dépouillement** : conformément au script SQL du rapport, le « croisement » des réponses est
  un vote majoritaire par proposition : chaque participant sélectionne les activités et dates
  qui lui conviennent et un budget, et chaque catégorie est dépouillée séparément sur les votes
  complets. Il n'y a ni algorithme de suggestion avancé, ni intelligence artificielle.
- **Égalités (RG45)** : le rapport laisse la règle de départage à définir ultérieurement. La V1
  applique une règle provisoire : toutes les propositions à égalité du meilleur score sont
  signalées « En tête » (en préparation) ou « Retenu » (confirmé), sans départage automatique.
- **Lien d'invitation** : il n'est pas révocable ni renouvelable dans la V1 ; il reste actif
  jusqu'à la confirmation de l'événement. Toute personne qui dispose du lien et d'un compte
  peut rejoindre l'événement.
- **Déploiement** : le lancement documenté utilise le serveur de développement Flask, adapté à
  une démonstration locale ou à un petit groupe. Pour une ouverture sur Internet, prévoir un
  serveur WSGI, HTTPS, `SECRET_KEY` et `BASE_URL`.
- **Base de données** : SQLite convient à l'usage visé (fichier unique, petits groupes) ; il
  n'y a pas de migrations versionnées, le schéma est créé à partir de `en_commun/schema.sql`.
- **Suppression d'un événement confirmé** : l'organisateur peut toujours supprimer son
  événement ; les données liées (participations, propositions, choix) sont supprimées avec lui,
  les comptes utilisateurs sont conservés.

## Document de référence

Le compte-rendu du projet ([PDF original](https://github.com/flaviebriere/en-commun/raw/refs/heads/main/docs/compte-rendu-projet.pdf),
[`docs/compte-rendu-projet.pdf`](docs/compte-rendu-projet.pdf)) contient l'analyse des besoins,
les User Stories, les ADR (ADR-001 à ADR-006), l'architecture C4, les règles de gestion RG01 à
RG46 et le script SQL de la base (pages 16 à 28).

> **Lecture du PDF sur GitHub** : l'aperçu PDF intégré de GitHub ne s'affiche pas toujours selon
> le navigateur (page vide ou erreur de sécurité). Pour lire le compte-rendu directement dans
> GitHub, ouvrez la [version lisible en ligne](docs/compte-rendu-projet.md) : chaque page du PDF
> y est reproduite. Pour le PDF original, utilisez le
> [lien de téléchargement direct](https://github.com/flaviebriere/en-commun/raw/refs/heads/main/docs/compte-rendu-projet.pdf)
> (ou, une fois le dépôt cloné, le fichier `docs/compte-rendu-projet.pdf`).
