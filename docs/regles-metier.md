# Règles de gestion (RG01 à RG46) — traçabilité

Le compte-rendu ([version lisible en ligne](compte-rendu-projet.md),
[PDF original](https://github.com/flaviebriere/en-commun/raw/refs/heads/main/docs/compte-rendu-projet.pdf))
définit 46 règles de gestion aux pages 15 et 16, puis fournit le script SQL de la base aux
pages 16 à 28.

Ce document indique, pour chaque règle, où et comment elle est garantie dans la V1 :

- **Base de données** : [`en_commun/schema.sql`](../en_commun/schema.sql), repris tel quel du
  rapport (contraintes, index, triggers, vues `vue_etat_votes` et `vue_resultats_votes`).
- **Application** : contrôles de rôle, de statut et de saisie dans `en_commun/auth.py` et
  `en_commun/events.py`, effectués avant d'écrire en base. Les refus des triggers
  (`sqlite3.IntegrityError`) sont interceptés, la transaction est annulée et le message est
  affiché à l'utilisateur.

Les tests vérifient ces règles : `tests/test_schema.py` attaque directement la base SQLite
(contraintes, triggers, vues, cascades) et `tests/test_app.py` déroule les parcours complets via
l'application.

## 1. Gestion des utilisateurs

| Règle | Énoncé | Mise en œuvre |
| --- | --- | --- |
| **RG01** | Chaque utilisateur possède un compte identifié par un identifiant unique. | `utilisateur.id_utilisateur INTEGER PRIMARY KEY AUTOINCREMENT`. La session stocke `user_id` et l'utilisateur est rechargé à chaque requête (`en_commun/__init__.py`). Toutes les pages métier sont protégées par `login_required` (`en_commun/auth.py`). |
| **RG02** | L'inscription nécessite un nom, un prénom, une adresse email et un mot de passe. | Colonnes `nom`, `prenom`, `email`, `mot_de_passe` en `NOT NULL`. `auth.register` exige les quatre champs, un e-mail valide et un mot de passe d'au moins 8 caractères (saisi deux fois). Le mot de passe est stocké haché (`generate_password_hash`). |
| **RG03** | L'adresse email doit être unique. | `email TEXT NOT NULL COLLATE NOCASE UNIQUE` (unicité insensible à la casse). `auth.register` intercepte l'erreur d'intégrité et affiche « Un compte existe déjà avec cette adresse e-mail. » |
| **RG04** | Un utilisateur peut participer à plusieurs événements. | Aucune contrainte d'unicité sur `participation.id_utilisateur` seul : l'unicité porte sur le couple `(id_utilisateur, id_evenement)`. `events.dashboard` liste tous les événements de l'utilisateur, comme organisateur ou participant. |

## 2. Gestion des événements

| Règle | Énoncé | Mise en œuvre |
| --- | --- | --- |
| **RG05** | Un événement est créé par un seul organisateur. | `events.creer_evenement` crée l'événement et la participation `ORGANISATEUR` de son créateur dans la même transaction. L'index unique partiel `unique_organisateur_par_evenement` (`WHERE role = 'ORGANISATEUR'`) interdit un second organisateur ; le trigger `verifier_fin_creation_evenement` exige exactement un organisateur. |
| **RG06** | Chaque événement possède un lien d'invitation unique. | `lien_invitation TEXT NOT NULL UNIQUE` ; valeur aléatoire `secrets.token_urlsafe(24)` générée par `events.creer_evenement`. |
| **RG07** | Un événement possède deux statuts possibles : EN_PREPARATION ou CONFIRME. | `statut_evenement TEXT NOT NULL DEFAULT 'EN_PREPARATION' CHECK (statut_evenement IN ('EN_PREPARATION', 'CONFIRME'))`. Le trigger `bloquer_retour_preparation` interdit tout retour en arrière. |
| **RG08** | Seul l'organisateur peut confirmer un événement. | `events.confirmer_evenement` vérifie `role = 'ORGANISATEUR'` (réponse 403 sinon). Le trigger `verifier_confirmation_evenement` exige en plus que la création soit terminée et qu'un organisateur existe. Le bouton n'est affiché qu'à l'organisateur. |
| **RG09** | Un événement confirmé ne peut plus recevoir de nouveaux participants. | Trigger `bloquer_nouvelle_participation` : toute insertion dans `participation` pour un événement `CONFIRME` est refusée. `events.rejoindre` vérifie aussi le statut et redirige avec un message. |
| **RG10** | Un événement confirmé ne permet plus de modifier les votes. | Triggers `bloquer_ajout_choix`, `bloquer_suppression_choix`, `bloquer_modification_choix` sur `choix`, et `verifier_validation_vote` (validation impossible si l'événement n'est pas en préparation). `events.voter` refuse aussi la requête ; `events.quitter_evenement` interdit à un participant de quitter un événement confirmé, ce qui supprimerait ses choix. |
| **RG11** | Seul l'organisateur peut supprimer son événement. | `events.supprimer_evenement` vérifie `role = 'ORGANISATEUR'` (réponse 403 sinon). Le bouton n'est affiché qu'à l'organisateur. |
| **RG12** | La suppression d'un événement entraîne la suppression de toutes les données qui lui sont associées. | Clés étrangères `ON DELETE CASCADE` : `participation` et `proposition` référencent `evenement`, `choix` référence `participation` et `proposition` par clés composites. `PRAGMA foreign_keys = ON` est exécuté à chaque connexion (`db.get_db`). `events.supprimer_evenement` exécute `DELETE FROM evenement`. Les comptes utilisateurs sont conservés. |

## 3. Gestion des participations

| Règle | Énoncé | Mise en œuvre |
| --- | --- | --- |
| **RG13** | Un utilisateur ne peut participer qu'une seule fois au même événement. | `UNIQUE (id_utilisateur, id_evenement)` sur `participation`. `events.rejoindre` vérifie aussi l'absence de participation existante et redirige vers l'événement. |
| **RG14** | Un événement possède au minimum un organisateur, qui est également considéré comme participant. | L'organisateur est une ligne `participation` (`role = 'ORGANISATEUR'`) créée avec l'événement : il figure parmi les participants, peut voter (RG27) et est compté dans l'avancement des votes. `verifier_fin_creation_evenement` et `verifier_confirmation_evenement` exigent la présence d'un organisateur. |
| **RG15** | Un participant peut quitter un événement tant que celui-ci n'est pas confirmé. | `events.quitter_evenement` refuse si le rôle est `ORGANISATEUR` ou si le statut n'est pas `EN_PREPARATION`, puis supprime la participation. Le bouton « Quitter l'événement » n'apparaît que pour un participant d'un événement en préparation. |
| **RG16** | L'organisateur ne peut pas quitter son propre événement. | `events.quitter_evenement` renvoie un message d'erreur sans rien supprimer si `role = 'ORGANISATEUR'`. Aucun bouton n'est affiché pour l'organisateur. |
| **RG17** | Lorsqu'un participant quitte un événement, sa participation et ses choix sont supprimés. | La clé étrangère `(id_participation, id_evenement)` de `choix` référence `participation` avec `ON DELETE CASCADE` : supprimer la participation supprime automatiquement ses choix. |
| **RG18** | Le rôle d'un utilisateur dans une participation est soit ORGANISATEUR, soit PARTICIPANT. | `role TEXT NOT NULL CHECK (role IN ('ORGANISATEUR', 'PARTICIPANT'))`. |

## 4. Gestion des propositions

| Règle | Énoncé | Mise en œuvre |
| --- | --- | --- |
| **RG19** | Chaque événement possède des propositions dans les trois thématiques : ACTIVITE, DATE et BUDGET. | Trigger `verifier_fin_creation_evenement` : le passage de `creation_terminee` à 1 échoue s'il n'existe pas au moins une proposition `ACTIVITE`, une `DATE` et une `BUDGET`. `events.terminer_creation` effectue le même contrôle avant l'`UPDATE` pour afficher un message précis. |
| **RG20** | Seul l'organisateur peut créer les propositions lors de la création de l'événement. | `events.ajouter_proposition`, `events.supprimer_proposition` et `events.terminer_creation` vérifient `role = 'ORGANISATEUR'` (réponse 403 sinon). La page de configuration (`events.configuration`) est réservée à l'organisateur. |
| **RG21** | Il n'existe aucune limite au nombre de propositions lors de la création de l'événement. | Aucune contrainte de comptage dans le schéma ni dans `events.ajouter_proposition` : l'organisateur peut ajouter autant de propositions qu'il le souhaite (seule la taille de requête est limitée à 1 Mo). |
| **RG22** | Une proposition appartient à un seul événement. | `proposition.id_evenement NOT NULL` référençant `evenement`. La clé `UNIQUE (id_proposition, id_evenement)` et la clé étrangère composite de `choix` garantissent qu'un choix associe une proposition et une participation du même événement. |
| **RG23** | Une proposition possède un type : ACTIVITE, DATE ou BUDGET. | `type TEXT NOT NULL CHECK (type IN ('ACTIVITE', 'DATE', 'BUDGET'))` ; `events.ajouter_proposition` vérifie le type reçu. |
| **RG24** | Chaque proposition possède un intitulé librement renseigné par l'organisateur. | `libelle TEXT NOT NULL`, sans contrainte d'unicité. `events.ajouter_proposition` normalise les espaces et limite l'intitulé à 160 caractères. |
| **RG25** | Une proposition de type BUDGET possède un montant et une devise. | Contrainte `CHECK` sur `proposition` : pour `BUDGET`, `montant_centimes` non nul et supérieur ou égal à 0, `devise` non nulle de 3 caractères ; pour `ACTIVITE` et `DATE`, `montant_centimes` et `devise` doivent être nuls. `events.ajouter_proposition` convertit le montant saisi (positif, deux décimales maximum, stocké en centimes) et vérifie un code devise de trois lettres (`EUR`, `USD`, etc.). |
| **RG26** | Les propositions ne peuvent plus être ajoutées, modifiées ou supprimées après la création de l'événement. | Triggers `bloquer_ajout_proposition` et `bloquer_modification_proposition` dès que `creation_terminee = 1`. Côté application, `events.ajouter_proposition` et `events.supprimer_proposition` refusent aussi toute opération quand `creation_terminee = 1` (voir « Points de vigilance » pour la suppression). |

## 5. Gestion des choix et des votes

| Règle | Énoncé | Mise en œuvre |
| --- | --- | --- |
| **RG27** | L'organisateur participe également au vote de son événement. | L'organisateur possède une ligne `participation` comme les autres participants : `events.detail` lui affiche le même formulaire de vote et `events.voter` accepte son vote. |
| **RG28** | Un participant peut sélectionner plusieurs propositions de type ACTIVITE. | Le trigger `verifier_validation_vote` exige au moins une `ACTIVITE`, sans maximum ; le trigger `limiter_budget` ne restreint que les budgets. Le formulaire utilise des cases à cocher `activites`. |
| **RG29** | Un participant peut sélectionner plusieurs propositions de type DATE. | Le trigger `verifier_validation_vote` exige au moins une `DATE`, sans maximum. Le formulaire utilise des cases à cocher `dates`. |
| **RG30** | Un participant doit sélectionner exactement une proposition de type BUDGET pour compléter son vote. | Trigger `limiter_budget` : un second choix `BUDGET` pour une même participation est refusé. Trigger `verifier_validation_vote` : la validation exige exactement un `BUDGET`. `events.voter` n'accepte qu'un seul budget (boutons radio `budget`) et le vérifie. |
| **RG31** | Un choix associe une participation à une proposition. | Table `choix (id_participation, id_proposition, id_evenement)` avec clés étrangères composites vers `participation` et `proposition`. `events.voter` enregistre les choix du participant. |
| **RG32** | Une participation peut effectuer zéro à plusieurs choix. | Aucune contrainte n'impose au moins un `choix` à une participation : un participant peut avoir rejoint l'événement sans voter (par exemple David dans la démonstration). |
| **RG33** | Une proposition peut faire l'objet de zéro à plusieurs choix. | Aucune contrainte sur `choix.id_proposition` seul ; seule l'unicité `(id_participation, id_proposition)` s'applique. La vue `vue_resultats_votes` renvoie 0 sélection pour une proposition jamais choisie. |
| **RG34** | Un participant ne peut sélectionner une même proposition qu'une seule fois. | `UNIQUE (id_participation, id_proposition)` sur `choix`. |
| **RG35** | L'état du vote individuel est soit VIDE, soit COMPLET. | Vue `vue_etat_votes` : `etat_vote` vaut `'COMPLET'` ou `'VIDE'` pour chaque participation. L'interface affiche « Vote validé » ou « Vote en attente », et « Vote complet » ou « Vote en attente » dans l'avancement. |
| **RG36** | Un vote est COMPLET lorsque le participant a sélectionné au moins une activité, au moins une date et exactement un budget, puis validé son vote. | Trigger `verifier_validation_vote` (contrôle des trois conditions au moment où `vote_valide` passe à 1) et vue `vue_etat_votes` (mêmes conditions avec `vote_valide = 1`). `events.voter` enregistre les choix et valide le vote dans la même transaction. |
| **RG37** | Un vote reste VIDE tant que le participant n'a pas validé ses préférences complètes. | `vote_valide INTEGER NOT NULL DEFAULT 0`. `events.voter` refuse un vote incomplet (messages d'erreur, aucune écriture) et n'écrit `vote_valide = 1` qu'après avoir enregistré des choix complets. La vue `vue_etat_votes` renvoie `'VIDE'` tant que `vote_valide = 0`, même si des choix sont présents. |
| **RG38** | Un participant peut modifier ses choix tant que l'événement est en préparation. | `events.voter` remplace les choix existants (`DELETE` puis `INSERT`) tant que `statut_evenement = 'EN_PREPARATION'` ; le formulaire est prérempli avec les choix actuels (`mes_choix`, `mon_budget`). Les triggers de verrouillage empêchent toute modification dès la confirmation. |
| **RG39** | Toute modification d'un vote COMPLET entraîne son retour à VIDE jusqu'à sa nouvelle validation. | Triggers `invalider_vote_apres_ajout`, `invalider_vote_apres_suppression` et `invalider_vote_apres_modification` : toute écriture sur `choix` remet `vote_valide = 0`. Lors d'une modification par l'application, le vote est revalidé immédiatement si les nouveaux choix sont complets ; si la saisie est incomplète, la requête est refusée avant toute écriture et le vote précédent reste inchangé. |
| **RG40** | Les choix d'un vote VIDE ne sont pas pris en compte dans le calcul des résultats. | Vue `vue_resultats_votes` : `COUNT(CASE WHEN ev.etat_vote = 'COMPLET' THEN c.id_choix END)`. |
| **RG41** | Les participants peuvent consulter l'avancement des votes de l'événement. | `events.detail` liste chaque participation avec son rôle et son état (`vue_etat_votes`), le compteur de votes complets, la barre de progression et le badge « Vote global complet » ou « Vote global incomplet ». |

## 6. Gestion des résultats

| Règle | Énoncé | Mise en œuvre |
| --- | --- | --- |
| **RG42** | Les résultats sont calculés uniquement à partir des votes COMPLETS. | Vue `vue_resultats_votes`, qui ne compte que les choix dont la participation a `etat_vote = 'COMPLET'` dans `vue_etat_votes`. `events.detail` lit cette vue pour les résultats en direct comme pour les résultats finaux. |
| **RG43** | La proposition gagnante est celle qui obtient le plus de sélections, selon la règle de majorité relative. | `events.detail` trie chaque catégorie par `nombre_votes` décroissant ; les propositions au meilleur score (supérieur à 0) reçoivent l'indicateur `en_tete` et sont affichées « En tête » (en préparation) ou « Retenu » (confirmé), avec une barre proportionnelle au nombre de votes complets. |
| **RG44** | Les résultats sont calculés séparément pour les activités, les dates et les budgets. | `events.detail` regroupe les lignes de `vue_resultats_votes` par `type` et calcule un meilleur score par catégorie ; le gabarit affiche trois blocs distincts : Activités, Dates, Budgets. |
| **RG45** | En cas d'égalité, plusieurs propositions peuvent être retenues. La règle précise de gestion des égalités sera définie ultérieurement. | Toutes les propositions ayant le score maximal de leur catégorie sont marquées « En tête » ou « Retenu » (aucun départage automatique). Le détail des voix reste visible pour chaque proposition. |
| **RG46** | Le vote global de l'événement est considéré comme COMPLET lorsque toutes les participations actives ont un vote COMPLET. | `events.detail` calcule `vote_global_complet` : toutes les lignes de `participation` de l'événement ont `etat_vote = 'COMPLET'` dans `vue_etat_votes`. Le badge « Vote global complet » et le compteur « x / y votes complets » sont affichés. Avant confirmation, l'organisateur est averti du nombre de votes incomplets qui ne seront pas comptés. |

## Points de vigilance

Le script SQL du rapport fait foi et est repris tel quel. Lorsque les triggers ne couvrent pas
entièrement une règle, l'application assure le complément ; ces points sont signalés ici pour
transparence.

- **RG26 — suppression d'une proposition** : le script contient `bloquer_ajout_proposition` et
  `bloquer_modification_proposition`, mais pas de trigger `BEFORE DELETE` sur `proposition`.
  La suppression après la fin de la création est donc empêchée par l'application
  (`events.supprimer_proposition` refuse si `creation_terminee = 1`, et le bouton n'est plus
  affiché), pas par un trigger.
- **RG10 — départ d'un participant d'un événement confirmé** : les triggers bloquent l'ajout,
  la modification et la suppression de `choix` ainsi que la validation d'un vote sur un
  événement confirmé, mais aucune contrainte SQL n'empêche `DELETE FROM participation` sur un
  événement confirmé (ce qui supprimerait ses choix par cascade). L'application l'interdit dans
  `events.quitter_evenement` (refus dès que le statut n'est pas `EN_PREPARATION`).
- **RG15, RG16 — départ d'un participant ou de l'organisateur** : ces règles sont garanties par
  les contrôles de `events.quitter_evenement` (rôle et statut), sans trigger SQL dédié dans le
  script du rapport.
- **RG08, RG11, RG20 — contrôle du rôle** : le rôle `ORGANISATEUR` est vérifié par
  l'application (réponse 403) ; la base garantit la structure (un seul organisateur par
  événement, confirmation impossible avant la fin de la création ou sans organisateur).
- **RG05 et RG14 — nombre d'organisateurs** : le rapport exprime « un seul organisateur »
  (RG05) et « au minimum un organisateur » (RG14). Le script les traduit par l'index unique
  partiel `unique_organisateur_par_evenement` et le trigger `verifier_fin_creation_evenement`,
  soit exactement un organisateur par événement.
- **RG45 — égalités** : la règle de départage n'étant pas définie dans le rapport, la V1
  applique la règle provisoire « toutes les propositions à égalité du meilleur score sont
  retenues ».
