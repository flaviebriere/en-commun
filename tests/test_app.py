"""Tests d'intégration de l'application (parcours utilisateurs et règles métier)."""
from __future__ import annotations

from html import unescape
from urllib.parse import unquote

from conftest import (
    ajouter_proposition,
    connecter,
    creer_evenement_avec_participant,
    creer_evenement_configuration,
    creer_evenement_pret,
    deconnecter,
    executer,
    inscrire,
    jeton,
    lignes,
    poster,
    rejoindre,
    valeur,
    voter,
)
from en_commun import create_app


def texte(reponse) -> str:
    return unescape(reponse.get_data(as_text=True))


def resultats(app, id_evenement: int) -> dict[str, int]:
    return {
        ligne["libelle"]: ligne["nombre_votes"]
        for ligne in lignes(
            app,
            "SELECT libelle, nombre_votes FROM vue_resultats_votes WHERE id_evenement = ?",
            (id_evenement,),
        )
    }


def etats_votes(app, id_evenement: int) -> dict[str, int]:
    return {
        ligne["etat_vote"]: ligne["n"]
        for ligne in lignes(
            app,
            "SELECT etat_vote, COUNT(*) AS n FROM vue_etat_votes WHERE id_evenement = ? GROUP BY etat_vote",
            (id_evenement,),
        )
    }


# ---------------------------------------------------------------------------
#  Pages publiques, comptes et sécurité
# ---------------------------------------------------------------------------
def test_pages_publiques_et_acces_protege(client):
    reponse = client.get("/")
    assert reponse.status_code == 200
    page = texte(reponse)
    assert "enfin simples à organiser" in page
    assert "Créer un compte" in page

    assert client.get("/connexion").status_code == 200
    assert client.get("/inscription").status_code == 200

    reponse = client.get("/evenements")
    assert reponse.status_code == 302
    assert "/connexion" in reponse.headers["Location"]
    assert "next=" in reponse.headers["Location"]

    reponse = client.get("/page-inexistante")
    assert reponse.status_code == 404
    assert "Page introuvable" in texte(reponse)


def test_inscription_connexion_deconnexion_et_mot_de_passe_hache(app, client):
    # Mot de passe trop court.
    reponse = inscrire(client, mot_de_passe="court")
    assert reponse.status_code == 400
    assert "au moins 8 caractères" in texte(reponse)

    # Confirmation différente.
    jeton_csrf = jeton(client, "/inscription")
    reponse = client.post(
        "/inscription",
        data={
            "csrf_token": jeton_csrf,
            "prenom": "Alice",
            "nom": "Dupont",
            "email": "alice@example.com",
            "mot_de_passe": "motdepasse1",
            "confirmation": "autre-chose",
        },
    )
    assert reponse.status_code == 400
    assert "ne correspondent pas" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM utilisateur") == 0

    # Inscription valide.
    reponse = inscrire(client, email="alice@example.com", prenom="Alice", nom="Dupont")
    assert reponse.status_code == 200
    assert reponse.request.path == "/evenements"
    page = texte(reponse)
    assert "Bonjour Alice" in page
    assert "Aucun événement pour le moment" in page

    utilisateur = lignes(app, "SELECT * FROM utilisateur")[0]
    assert utilisateur["email"] == "alice@example.com"
    assert utilisateur["mot_de_passe"] != "motdepasse1"
    assert utilisateur["mot_de_passe"].startswith(("scrypt:", "pbkdf2:"))

    # Un e-mail déjà utilisé est refusé, sans tenir compte de la casse.
    autre = app.test_client()
    reponse = inscrire(autre, email="ALICE@EXAMPLE.COM", prenom="Alice2", nom="Bis")
    assert reponse.status_code == 400
    assert "existe déjà" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM utilisateur") == 1

    # Déconnexion (POST uniquement).
    reponse = deconnecter(client)
    assert reponse.status_code == 200
    assert client.get("/evenements").status_code == 302

    # Mauvais mot de passe.
    reponse = connecter(client, email="alice@example.com", mot_de_passe="mauvais-mdp")
    assert reponse.status_code == 401
    assert "incorrect" in texte(reponse)

    # Bon mot de passe, e-mail insensible à la casse.
    reponse = connecter(client, email="ALICE@EXAMPLE.COM")
    assert reponse.status_code == 200
    assert "Bonjour Alice" in texte(reponse)


def test_protection_csrf_et_redirections_internes(app, client):
    inscrire(client)
    deconnecter(client)

    client.get("/connexion")
    reponse = client.post(
        "/connexion",
        data={
            "csrf_token": "jeton-invalide",
            "email": "alice@example.com",
            "mot_de_passe": "motdepasse1",
        },
    )
    assert reponse.status_code == 400
    assert "Jeton de sécurité" in texte(reponse)

    with client.session_transaction() as session:
        jeton_csrf = session["csrf_token"]

    # Tentative de redirection ouverte : ignorée.
    reponse = client.post(
        "/connexion",
        data={
            "csrf_token": jeton_csrf,
            "email": "alice@example.com",
            "mot_de_passe": "motdepasse1",
            "next": "//evil.example/vol",
        },
    )
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/evenements"

    deconnecter(client)
    client.get("/connexion")
    with client.session_transaction() as session:
        jeton_csrf = session["csrf_token"]

    # Redirection interne autorisée (retour vers la page demandée).
    reponse = client.post(
        "/connexion",
        data={
            "csrf_token": jeton_csrf,
            "email": "alice@example.com",
            "mot_de_passe": "motdepasse1",
            "next": "/evenements?filtre=mes-sorties",
        },
    )
    assert reponse.status_code == 302
    assert reponse.headers["Location"] == "/evenements?filtre=mes-sorties"


# ---------------------------------------------------------------------------
#  Création d'un événement et de ses propositions
# ---------------------------------------------------------------------------
def test_creation_evenement_et_configuration_des_propositions(app, client):
    inscrire(client)

    # Nom vide refusé.
    reponse = poster(client, "/evenements/creer", {"nom": "   "})
    assert reponse.status_code == 200
    assert "nom de l'événement est obligatoire" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM evenement") == 0

    id_evenement = creer_evenement_configuration(client, "Cinéma du samedi soir")
    evenement = lignes(app, "SELECT * FROM evenement WHERE id_evenement = ?", (id_evenement,))[0]
    assert evenement["statut_evenement"] == "EN_PREPARATION"
    assert evenement["creation_terminee"] == 0
    assert len(evenement["lien_invitation"]) >= 24
    participation = lignes(
        app, "SELECT * FROM participation WHERE id_evenement = ?", (id_evenement,)
    )
    assert len(participation) == 1
    assert participation[0]["role"] == "ORGANISATEUR"
    assert participation[0]["vote_valide"] == 0

    page = texte(client.get(f"/evenements/{id_evenement}/configuration"))
    assert "Création en cours" in page
    assert "Ajouter une activité" in page
    assert "Terminer la création" in page

    # Impossible de terminer sans les trois types de propositions.
    reponse = poster(client, f"/evenements/{id_evenement}/terminer")
    page = texte(reponse)
    assert "au moins une activité" in page
    assert "au moins une date" in page
    assert "au moins un budget" in page
    assert valeur(app, "SELECT creation_terminee FROM evenement WHERE id_evenement = ?", (id_evenement,)) == 0

    # Validations des propositions.
    reponse = ajouter_proposition(client, id_evenement, "ACTIVITE", "   ")
    assert "intitulé de la proposition est obligatoire" in texte(reponse)
    reponse = ajouter_proposition(client, id_evenement, "BUDGET", "Petit budget", "abc", "EUR")
    assert "montant du budget" in texte(reponse)
    reponse = ajouter_proposition(client, id_evenement, "BUDGET", "Petit budget", "-5", "EUR")
    assert "montant du budget" in texte(reponse)
    reponse = ajouter_proposition(client, id_evenement, "BUDGET", "Petit budget", "20", "EURO")
    assert "devise" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM proposition WHERE id_evenement = ?", (id_evenement,)) == 0

    # Ajouts valides.
    reponse = ajouter_proposition(client, id_evenement, "ACTIVITE", "Cinéma")
    assert "Proposition ajoutée" in texte(reponse)
    ajouter_proposition(client, id_evenement, "ACTIVITE", "Bowling")
    ajouter_proposition(client, id_evenement, "DATE", "Samedi 12 décembre 2026 (soirée)")
    ajouter_proposition(client, id_evenement, "DATE", "Dimanche 13 décembre 2026 (après-midi)")
    ajouter_proposition(client, id_evenement, "BUDGET", "Petit budget", "20", "EUR")
    reponse = ajouter_proposition(client, id_evenement, "BUDGET", "Budget confort", "40,50", "EUR")
    assert reponse.status_code == 200

    budgets = {
        ligne["libelle"]: ligne
        for ligne in lignes(
            app, "SELECT * FROM proposition WHERE id_evenement = ? AND type = 'BUDGET'", (id_evenement,)
        )
    }
    assert budgets["Petit budget"]["montant_centimes"] == 2000
    assert budgets["Petit budget"]["devise"] == "EUR"
    assert budgets["Budget confort"]["montant_centimes"] == 4050

    # Suppression d'une proposition pendant la configuration.
    bowling = valeur(
        app,
        "SELECT id_proposition FROM proposition WHERE id_evenement = ? AND libelle = 'Bowling'",
        (id_evenement,),
    )
    reponse = poster(client, f"/evenements/{id_evenement}/propositions/{bowling}/supprimer")
    assert "Proposition supprimée" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM proposition WHERE id_proposition = ?", (bowling,)) == 0

    # Fin de la création : le lien d'invitation devient actif.
    reponse = poster(client, f"/evenements/{id_evenement}/terminer")
    assert reponse.status_code == 200
    assert reponse.request.path == f"/evenements/{id_evenement}"
    page = texte(reponse)
    assert "Création terminée" in page
    assert "Cinéma" in page
    assert "Samedi 12 décembre 2026 (soirée)" in page
    assert "20,00 €" in page
    assert "40,50 €" in page
    jeton_invitation = valeur(
        app, "SELECT lien_invitation FROM evenement WHERE id_evenement = ?", (id_evenement,)
    )
    assert f"/invitation/{jeton_invitation}" in page
    assert valeur(app, "SELECT creation_terminee FROM evenement WHERE id_evenement = ?", (id_evenement,)) == 1

    # Les propositions sont verrouillées après la fin de création (RG26).
    nombre_propositions = valeur(
        app, "SELECT COUNT(*) FROM proposition WHERE id_evenement = ?", (id_evenement,)
    )
    reponse = ajouter_proposition(client, id_evenement, "ACTIVITE", "Musée")
    assert "verrouillées" in texte(reponse)
    reponse = poster(client, f"/evenements/{id_evenement}/propositions/{bowling}/supprimer")
    assert "verrouillées" in texte(reponse)
    assert (
        valeur(app, "SELECT COUNT(*) FROM proposition WHERE id_evenement = ?", (id_evenement,))
        == nombre_propositions
    )
    reponse = poster(client, f"/evenements/{id_evenement}/terminer")
    assert "déjà terminée" in texte(reponse)

    # La page de configuration renvoie vers le détail une fois terminée.
    reponse = client.get(f"/evenements/{id_evenement}/configuration")
    assert reponse.status_code == 302
    assert reponse.headers["Location"].endswith(f"/evenements/{id_evenement}")


def test_acces_refuse_aux_non_participants_et_evenements_inexistants(app):
    alice = app.test_client()
    inscrire(alice)
    infos = creer_evenement_pret(app, alice, "Sortie privée")
    id_evenement = infos["id"]

    bob = app.test_client()
    inscrire(bob, email="bob@example.com", prenom="Bob", nom="Martin")

    assert bob.get(f"/evenements/{id_evenement}").status_code == 403
    assert bob.get(f"/evenements/{id_evenement}/configuration").status_code == 403
    assert bob.get("/evenements/9999").status_code == 404
    assert alice.get("/evenements/9999/configuration").status_code == 404

    p = infos["propositions"]
    reponse = poster(
        bob,
        f"/evenements/{id_evenement}/vote",
        {
            "activites": [str(p["ACTIVITE"][0])],
            "dates": [str(p["DATE"][0])],
            "budget": [str(p["BUDGET"][0])],
        },
    )
    assert reponse.status_code == 403
    assert poster(bob, f"/evenements/{id_evenement}/quitter").status_code == 403
    assert poster(bob, f"/evenements/{id_evenement}/confirmer").status_code == 403
    assert poster(bob, f"/evenements/{id_evenement}/supprimer").status_code == 403
    assert poster(bob, f"/evenements/{id_evenement}/terminer").status_code == 403
    assert (
        poster(
            bob,
            f"/evenements/{id_evenement}/propositions",
            {"type": "ACTIVITE", "libelle": "Pirate"},
        ).status_code
        == 403
    )

    # Aucune donnée n'a été modifiée.
    assert valeur(app, "SELECT statut_evenement FROM evenement WHERE id_evenement = ?", (id_evenement,)) == "EN_PREPARATION"
    assert valeur(app, "SELECT COUNT(*) FROM proposition WHERE id_evenement = ?", (id_evenement,)) == 6
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (id_evenement,)) == 1
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_evenement = ?", (id_evenement,)) == 0

    # Un visiteur non connecté est redirigé vers la connexion.
    anonyme = app.test_client()
    reponse = anonyme.get(f"/evenements/{id_evenement}")
    assert reponse.status_code == 302
    assert "/connexion" in reponse.headers["Location"]


# ---------------------------------------------------------------------------
#  Invitation par lien (ADR-006)
# ---------------------------------------------------------------------------
def test_invitation_redirection_connexion_puis_inscription_et_jonction(app):
    alice = app.test_client()
    inscrire(alice)
    infos = creer_evenement_pret(app, alice)
    id_evenement, token = infos["id"], infos["token"]

    # Visiteur non connecté : redirigé vers la connexion en conservant la destination.
    bob = app.test_client()
    reponse = bob.get(f"/invitation/{token}")
    assert reponse.status_code == 302
    assert "/connexion" in reponse.headers["Location"]
    assert f"/invitation/{token}" in unquote(reponse.headers["Location"])

    # Inscription avec « next » : Bob est automatiquement inscrit à l'événement.
    reponse = inscrire(
        bob,
        email="bob@example.com",
        prenom="Bob",
        nom="Martin",
        suivant=f"/invitation/{token}",
    )
    assert reponse.status_code == 200
    assert reponse.request.path == f"/evenements/{id_evenement}"
    page = texte(reponse)
    assert "Vous avez rejoint l'événement" in page
    assert "Cinéma du samedi soir" in page
    assert "Participant" in page

    participations = lignes(
        app, "SELECT * FROM participation WHERE id_evenement = ? ORDER BY id_participation", (id_evenement,)
    )
    assert [p["role"] for p in participations] == ["ORGANISATEUR", "PARTICIPANT"]
    assert participations[1]["vote_valide"] == 0
    assert valeur(app, "SELECT COUNT(*) FROM utilisateur") == 2

    # Cliquer à nouveau sur le lien ne crée pas de doublon (RG13).
    reponse = rejoindre(bob, token)
    assert reponse.status_code == 200
    assert reponse.request.path == f"/evenements/{id_evenement}"
    assert "déjà partie" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (id_evenement,)) == 2

    # L'organisateur qui ouvre son propre lien ne crée pas de doublon non plus.
    reponse = rejoindre(alice, token)
    assert reponse.status_code == 200
    assert "déjà partie" in texte(reponse)

    # Lien inconnu.
    assert rejoindre(bob, "jeton-qui-nexiste-pas").status_code == 404


def test_invitation_refusee_si_creation_non_terminee_ou_evenement_confirme(app):
    alice = app.test_client()
    inscrire(alice)

    # Événement encore en cours de création.
    id_brouillon = creer_evenement_configuration(alice, "Anniversaire en préparation")
    token_brouillon = valeur(
        app, "SELECT lien_invitation FROM evenement WHERE id_evenement = ?", (id_brouillon,)
    )
    alex = app.test_client()
    inscrire(alex, email="alex@example.com", prenom="Alex", nom="Durand")
    reponse = rejoindre(alex, token_brouillon)
    assert reponse.status_code == 200
    assert reponse.request.path == "/evenements"
    assert "encore en cours de création" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (id_brouillon,)) == 1

    # Événement prêt puis confirmé.
    infos = creer_evenement_pret(app, alice, "Sortie confirmée")
    avis = poster(alice, f"/evenements/{infos['id']}/confirmer")
    assert avis.status_code == 200

    nouveau = app.test_client()
    inscrire(nouveau, email="charlie@example.com", prenom="Charlie", nom="Moreau")
    reponse = rejoindre(nouveau, infos["token"])
    assert reponse.status_code == 200
    assert reponse.request.path == "/evenements"
    assert "plus possible de le rejoindre" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (infos["id"],)) == 1


def test_rejoindre_en_collant_un_lien_ou_un_code(app):
    alice = app.test_client()
    inscrire(alice)
    infos = creer_evenement_pret(app, alice)
    token = infos["token"]

    bob = app.test_client()
    inscrire(bob, email="bob@example.com", prenom="Bob", nom="Martin")

    # Lien complet collé depuis le tableau de bord.
    reponse = poster(
        bob, "/evenements/rejoindre", {"lien": f"http://localhost:5000/invitation/{token}?source=mail"}
    )
    assert reponse.status_code == 200
    assert reponse.request.path == f"/evenements/{infos['id']}"
    assert "Vous avez rejoint l'événement" in texte(reponse)

    # Code seul, déjà membre.
    reponse = poster(bob, "/evenements/rejoindre", {"lien": token})
    assert reponse.request.path == f"/evenements/{infos['id']}"
    assert "déjà partie" in texte(reponse)

    # Lien invalide.
    reponse = poster(bob, "/evenements/rejoindre", {"lien": "pas-un-lien"})
    assert reponse.request.path == "/evenements"
    assert "pas valide" in texte(reponse)


# ---------------------------------------------------------------------------
#  Votes et résultats
# ---------------------------------------------------------------------------
def test_vote_validation_resultats_en_direct_et_modification(app):
    alice = app.test_client()
    inscrire(alice)
    bob = app.test_client()
    infos = creer_evenement_avec_participant(app, alice, bob)
    id_evenement = infos["id"]
    p = infos["propositions"]
    id_participation_bob = infos["id_participation_bob"]

    page = texte(bob.get(f"/evenements/{id_evenement}"))
    assert "Mon vote" in page
    assert "Résultats en direct" in page
    assert "0 votes complets / 2" in page
    assert "Aucun vote complet pour l'instant" in page
    assert "Vote en attente" in page

    # Vote incomplet : il manque une date et un budget.
    reponse = voter(bob, id_evenement, [p["ACTIVITE"][0]], [], [])
    page = texte(reponse)
    assert "Sélectionnez au moins une date." in page
    assert "Sélectionnez exactement un budget." in page
    assert valeur(app, "SELECT vote_valide FROM participation WHERE id_participation = ?", (id_participation_bob,)) == 0
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 0

    # Deux budgets envoyés : refusé.
    reponse = voter(bob, id_evenement, [p["ACTIVITE"][0]], [p["DATE"][0]], [p["BUDGET"][0], p["BUDGET"][1]])
    assert "Sélectionnez exactement un budget." in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 0

    # Identifiants de propositions appartenant à un autre événement : ignorés.
    autre = creer_evenement_pret(app, alice, "Autre événement")
    reponse = voter(
        bob,
        id_evenement,
        [autre["propositions"]["ACTIVITE"][0]],
        [p["DATE"][0]],
        [p["BUDGET"][0]],
    )
    assert "Sélectionnez au moins une activité." in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 0

    # Vote valide de Bob : Cinéma + Samedi + Petit budget.
    reponse = voter(bob, id_evenement, [p["ACTIVITE"][0]], [p["DATE"][0]], [p["BUDGET"][0]])
    page = texte(reponse)
    assert reponse.status_code == 200
    assert "Votre vote est validé" in page
    assert "1 vote complet / 2" in page
    assert "En tête" in page
    assert "Vote global incomplet" in page
    assert valeur(app, "SELECT vote_valide FROM participation WHERE id_participation = ?", (id_participation_bob,)) == 1
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 3
    assert etats_votes(app, id_evenement) == {"COMPLET": 1, "VIDE": 1}
    assert resultats(app, id_evenement) == {
        "Cinéma": 1,
        "Bowling": 0,
        "Samedi 12 décembre 2026 (soirée)": 1,
        "Dimanche 13 décembre 2026 (après-midi)": 0,
        "Petit budget": 1,
        "Budget confort": 0,
    }

    # Bob modifie son vote : Bowling + les deux dates + Budget confort.
    reponse = voter(
        bob,
        id_evenement,
        [p["ACTIVITE"][1]],
        [p["DATE"][1], p["DATE"][0]],
        [p["BUDGET"][1]],
    )
    page = texte(reponse)
    assert "Votre vote est validé" in page
    assert "Mettre à jour mon vote" in page
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 4
    assert etats_votes(app, id_evenement) == {"COMPLET": 1, "VIDE": 1}
    assert resultats(app, id_evenement) == {
        "Cinéma": 0,
        "Bowling": 1,
        "Samedi 12 décembre 2026 (soirée)": 1,
        "Dimanche 13 décembre 2026 (après-midi)": 1,
        "Petit budget": 0,
        "Budget confort": 1,
    }

    # Alice (organisatrice, RG27) vote à son tour : Cinéma + Samedi + Budget confort.
    reponse = voter(alice, id_evenement, [p["ACTIVITE"][0]], [p["DATE"][0]], [p["BUDGET"][1]])
    page = texte(reponse)
    assert "Votre vote est validé" in page
    assert "2 votes complets / 2" in page
    assert "Vote global complet" in page
    assert etats_votes(app, id_evenement) == {"COMPLET": 2}
    assert resultats(app, id_evenement) == {
        "Cinéma": 1,
        "Bowling": 1,  # égalité : les deux activités sont en tête
        "Samedi 12 décembre 2026 (soirée)": 2,
        "Dimanche 13 décembre 2026 (après-midi)": 1,
        "Petit budget": 0,
        "Budget confort": 2,
    }

    page = texte(alice.get(f"/evenements/{id_evenement}"))
    assert "Vote global complet" in page
    assert "Vote validé" in page
    assert "Mettre à jour mon vote" in page
    assert page.count("badge-gagnant") == 4  # 2 activités à égalité + 1 date + 1 budget
    assert "2</strong> voix" in page


# ---------------------------------------------------------------------------
#  Départ, confirmation, verrouillage, suppression
# ---------------------------------------------------------------------------
def test_quitter_evenement_supprime_participation_et_choix(app):
    alice = app.test_client()
    inscrire(alice)
    bob = app.test_client()
    infos = creer_evenement_avec_participant(app, alice, bob)
    id_evenement, p = infos["id"], infos["propositions"]
    id_participation_bob = infos["id_participation_bob"]

    voter(bob, id_evenement, [p["ACTIVITE"][0]], [p["DATE"][0]], [p["BUDGET"][0]])
    assert etats_votes(app, id_evenement) == {"COMPLET": 1, "VIDE": 1}
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 3

    # L'organisateur ne peut pas quitter son propre événement (RG16).
    reponse = poster(alice, f"/evenements/{id_evenement}/quitter")
    assert reponse.request.path == f"/evenements/{id_evenement}"
    assert "organisateur ne peut pas quitter" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (id_evenement,)) == 2

    # Bob quitte l'événement : sa participation et ses choix sont supprimés (RG15, RG17).
    reponse = poster(bob, f"/evenements/{id_evenement}/quitter")
    assert reponse.status_code == 200
    assert reponse.request.path == "/evenements"
    page = texte(reponse)
    assert "Vous avez quitté l'événement" in page
    assert "Cinéma du samedi soir" in page
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_participation = ?", (id_participation_bob,)) == 0
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 0
    assert etats_votes(app, id_evenement) == {"VIDE": 1}
    assert all(nombre == 0 for nombre in resultats(app, id_evenement).values())

    # Bob n'a plus accès au détail…
    assert bob.get(f"/evenements/{id_evenement}").status_code == 403

    # … mais peut revenir via le lien d'invitation tant que l'événement est en préparation.
    reponse = rejoindre(bob, infos["token"])
    assert reponse.status_code == 200
    assert "Vous avez rejoint l'événement" in texte(reponse)
    assert etats_votes(app, id_evenement) == {"VIDE": 2}
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_evenement = ?", (id_evenement,)) == 0


def test_confirmation_verrouille_tout_puis_suppression_en_cascade(app):
    alice = app.test_client()
    inscrire(alice)
    bob = app.test_client()
    infos = creer_evenement_avec_participant(app, alice, bob)
    id_evenement, p = infos["id"], infos["propositions"]
    id_participation_bob = infos["id_participation_bob"]

    # Seul Bob a voté : 1 vote complet sur 2 participations.
    voter(bob, id_evenement, [p["ACTIVITE"][0]], [p["DATE"][0]], [p["BUDGET"][0]])

    # Un participant ne peut ni confirmer ni supprimer.
    assert poster(bob, f"/evenements/{id_evenement}/confirmer").status_code == 403
    assert poster(bob, f"/evenements/{id_evenement}/supprimer").status_code == 403

    # L'organisateur confirme : les résultats deviennent définitifs.
    reponse = poster(alice, f"/evenements/{id_evenement}/confirmer")
    page = texte(reponse)
    assert reponse.status_code == 200
    assert "est confirmé" in page
    assert "verrouillés" in page
    assert "seuls les votes complets sont pris en compte" in page
    assert "Résultats finaux" in page
    assert "Retenu" in page
    assert "1 vote complet / 2" in page
    assert "Vote global incomplet" in page
    assert "Confirmé" in page
    assert valeur(app, "SELECT statut_evenement FROM evenement WHERE id_evenement = ?", (id_evenement,)) == "CONFIRME"

    # Plus aucun vote ne peut être modifié (RG10).
    reponse = voter(bob, id_evenement, [p["ACTIVITE"][1]], [p["DATE"][1]], [p["BUDGET"][1]])
    assert "verrouillés" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation_bob,)) == 3
    assert resultats(app, id_evenement)["Cinéma"] == 1
    assert resultats(app, id_evenement)["Bowling"] == 0

    # Un participant ne peut plus quitter un événement confirmé.
    reponse = poster(bob, f"/evenements/{id_evenement}/quitter")
    assert "ne peut plus être quitté" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (id_evenement,)) == 2

    # Confirmer à nouveau ne change rien.
    reponse = poster(alice, f"/evenements/{id_evenement}/confirmer")
    assert "déjà confirmé" in texte(reponse)

    # Un nouveau venu ne peut plus rejoindre l'événement (RG09).
    charlie = app.test_client()
    inscrire(charlie, email="charlie@example.com", prenom="Charlie", nom="Moreau")
    reponse = rejoindre(charlie, infos["token"])
    assert reponse.request.path == "/evenements"
    assert "plus possible de le rejoindre" in texte(reponse)
    assert valeur(app, "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (id_evenement,)) == 2

    # Un participant déjà inscrit qui rouvre le lien retrouve l'événement.
    reponse = rejoindre(bob, infos["token"])
    assert reponse.status_code == 200
    assert reponse.request.path == f"/evenements/{id_evenement}"

    # L'organisateur peut supprimer l'événement (RG11) : tout est effacé (RG12).
    reponse = poster(alice, f"/evenements/{id_evenement}/supprimer")
    assert reponse.status_code == 200
    assert reponse.request.path == "/evenements"
    assert "a été supprimé" in texte(reponse)
    for table in ("evenement", "participation", "proposition", "choix"):
        assert valeur(app, f"SELECT COUNT(*) FROM {table}") == 0
    # Les comptes utilisateurs (Alice, Bob et Charlie) sont conservés.
    assert valeur(app, "SELECT COUNT(*) FROM utilisateur") == 3
    assert bob.get(f"/evenements/{id_evenement}").status_code == 404


# ---------------------------------------------------------------------------
#  Jeu de démonstration, tableau de bord et lien public
# ---------------------------------------------------------------------------
def test_donnees_demo_tableau_de_bord_et_pages(app):
    runner = app.test_cli_runner()
    resultat = runner.invoke(args=["seed-demo"])
    assert resultat.exit_code == 0, resultat.output
    assert "Données de démonstration créées" in resultat.output

    # Deuxième exécution sans doublon.
    resultat = runner.invoke(args=["seed-demo"])
    assert resultat.exit_code == 0
    assert "existent déjà" in resultat.output
    assert valeur(app, "SELECT COUNT(*) FROM utilisateur") == 5
    assert valeur(app, "SELECT COUNT(*) FROM evenement") == 3

    ev1 = valeur(app, "SELECT id_evenement FROM evenement WHERE nom = 'Cinéma du samedi soir'")
    ev2 = valeur(app, "SELECT id_evenement FROM evenement WHERE nom = 'Randonnée au parc'")
    ev3 = valeur(app, "SELECT id_evenement FROM evenement WHERE nom = 'Anniversaire de Chloé'")

    assert valeur(app, "SELECT creation_terminee FROM evenement WHERE id_evenement = ?", (ev3,)) == 0
    assert valeur(app, "SELECT statut_evenement FROM evenement WHERE id_evenement = ?", (ev2,)) == "CONFIRME"
    assert etats_votes(app, ev1) == {"COMPLET": 3, "VIDE": 1}
    assert etats_votes(app, ev2) == {"COMPLET": 4}
    res_ev2 = resultats(app, ev2)
    assert res_ev2["Randonnée"] == 3
    assert res_ev2["Pique-nique"] == 1
    assert res_ev2["Musée"] == 0
    assert res_ev2["Pique-nique partagé"] == 4
    assert res_ev2["Budget confort"] == 0

    # Alice voit ses trois événements dans trois états différents.
    alice = app.test_client()
    reponse = connecter(alice, email="alice@example.com", mot_de_passe="demo1234")
    page = texte(reponse)
    assert "Bonjour Alice" in page
    for nom in ("Cinéma du samedi soir", "Randonnée au parc", "Anniversaire de Chloé"):
        assert nom in page
    assert "En préparation" in page
    assert "Confirmé" in page
    assert "En création" in page
    assert "3 / 4 votes validés" in page

    # Configuration en cours de l'événement 3.
    page = texte(alice.get(f"/evenements/{ev3}/configuration"))
    assert "Soirée jeux de société" in page
    assert "Il manque au moins une date" in page
    assert "Il manque au moins un budget" in page

    # Événement 1 : en préparation, 3 votes complets sur 4.
    page = texte(alice.get(f"/evenements/{ev1}"))
    assert "Résultats en direct" in page
    assert "3 votes complets / 4" in page
    assert "Vote global incomplet" in page
    assert "Budget confort" in page and "40,00 €" in page
    assert "Vote validé" in page
    assert "Confirmer l'événement" in page
    assert "En tête" in page

    # Événement 2 : confirmé, verrouillé, avec résultats finaux.
    page = texte(alice.get(f"/evenements/{ev2}"))
    assert "Événement confirmé" in page
    assert "Résultats finaux" in page
    assert "Retenu" in page
    assert "Les votes sont verrouillés depuis la confirmation" in page
    assert "Randonnée" in page
    assert "Confirmer l'événement" not in page
    assert "lien-invitation" not in page  # plus de lien d'invitation actif

    # Bob ne voit que les deux événements auxquels il participe.
    bob = app.test_client()
    connecter(bob, email="bob@example.com", mot_de_passe="demo1234")
    page = texte(bob.get("/evenements"))
    assert "Cinéma du samedi soir" in page
    assert "Randonnée au parc" in page
    assert "Anniversaire de Chloé" not in page
    assert "Organisateur" in page and "Participant" in page


def test_liens_invitation_avec_base_url_publique(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "base.sqlite3"),
            "SECRET_KEY": "cle-de-test-base-url",
            "BASE_URL": "https://en-commun.example.org/",
        }
    )
    client = application.test_client()
    inscrire(client)
    infos = creer_evenement_pret(application, client)
    page = texte(client.get(f"/evenements/{infos['id']}"))
    assert f"https://en-commun.example.org/invitation/{infos['token']}" in page


def test_base_sqlite_creee_et_schema_complet(app):
    with app.app_context():
        from en_commun.db import get_db

        base = get_db()
        tables = {
            ligne[0]
            for ligne in base.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            ).fetchall()
        }
        assert tables == {"utilisateur", "evenement", "participation", "proposition", "choix"}
        vues = {
            ligne[0]
            for ligne in base.execute("SELECT name FROM sqlite_master WHERE type = 'view'").fetchall()
        }
        assert vues == {"vue_etat_votes", "vue_resultats_votes"}
        triggers = {
            ligne[0]
            for ligne in base.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall()
        }
        attendus = {
            "verifier_creation_participation",
            "verifier_fin_creation_evenement",
            "bloquer_ajout_proposition",
            "bloquer_modification_proposition",
            "verifier_confirmation_evenement",
            "bloquer_retour_preparation",
            "bloquer_nouvelle_participation",
            "bloquer_ajout_choix",
            "bloquer_suppression_choix",
            "bloquer_modification_choix",
            "limiter_budget",
            "invalider_vote_apres_ajout",
            "invalider_vote_apres_suppression",
            "invalider_vote_apres_modification",
            "verifier_validation_vote",
        }
        assert attendus <= triggers
        assert base.execute("PRAGMA foreign_keys").fetchone()[0] == 1
