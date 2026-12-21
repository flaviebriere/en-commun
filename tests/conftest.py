"""Fixtures et aides partagées pour les tests de l'application."""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
if str(RACINE) not in sys.path:
    sys.path.insert(0, str(RACINE))

from en_commun import create_app  # noqa: E402
from en_commun.db import get_db  # noqa: E402


@pytest.fixture
def app(tmp_path):
    application = create_app(
        {
            "TESTING": True,
            "DATABASE": str(tmp_path / "test.sqlite3"),
            "SECRET_KEY": "cle-de-test",
            "BASE_URL": "",
        }
    )
    yield application


@pytest.fixture
def client(app):
    return app.test_client()


# ---------------------------------------------------------------------------
#  Accès à la base
# ---------------------------------------------------------------------------
def lignes(app, sql: str, params=()) -> list[dict]:
    with app.app_context():
        return [dict(ligne) for ligne in get_db().execute(sql, params).fetchall()]


def valeur(app, sql: str, params=()):
    with app.app_context():
        ligne = get_db().execute(sql, params).fetchone()
        return None if ligne is None else ligne[0]


def executer(app, sql: str, params=()):
    with app.app_context():
        base = get_db()
        curseur = base.execute(sql, params)
        base.commit()
        return curseur.lastrowid


# ---------------------------------------------------------------------------
#  Requêtes HTTP avec jeton CSRF
# ---------------------------------------------------------------------------
def jeton(client, chemin: str = "/") -> str:
    """Récupère le jeton CSRF de la session (après une requête GET)."""
    client.get(chemin)
    with client.session_transaction() as session:
        return session["csrf_token"]


def poster(client, url: str, donnees: dict | None = None, suivre: bool = True):
    """POST authentifié avec le jeton CSRF courant."""
    with client.session_transaction() as session:
        jeton_courant = session.get("csrf_token")
        if not jeton_courant:
            jeton_courant = "jeton-de-test"
            session["csrf_token"] = jeton_courant
    donnees = dict(donnees or {})
    donnees.setdefault("csrf_token", jeton_courant)
    return client.post(url, data=donnees, follow_redirects=suivre)


def inscrire(
    client,
    email: str = "alice@example.com",
    prenom: str = "Alice",
    nom: str = "Dupont",
    mot_de_passe: str = "motdepasse1",
    suivant: str | None = None,
    suivre: bool = True,
):
    client.get("/inscription")
    with client.session_transaction() as session:
        jeton_courant = session["csrf_token"]
    donnees = {
        "csrf_token": jeton_courant,
        "prenom": prenom,
        "nom": nom,
        "email": email,
        "mot_de_passe": mot_de_passe,
        "confirmation": mot_de_passe,
    }
    if suivant:
        donnees["next"] = suivant
    return client.post("/inscription", data=donnees, follow_redirects=suivre)


def connecter(
    client,
    email: str = "alice@example.com",
    mot_de_passe: str = "motdepasse1",
    suivant: str | None = None,
    suivre: bool = True,
):
    client.get("/connexion")
    with client.session_transaction() as session:
        jeton_courant = session["csrf_token"]
    donnees = {
        "csrf_token": jeton_courant,
        "email": email,
        "mot_de_passe": mot_de_passe,
    }
    if suivant:
        donnees["next"] = suivant
    return client.post("/connexion", data=donnees, follow_redirects=suivre)


def deconnecter(client):
    return poster(client, "/deconnexion")


# ---------------------------------------------------------------------------
#  Scénarios métier réutilisables
# ---------------------------------------------------------------------------
def creer_evenement_configuration(client, nom: str = "Cinéma du samedi soir") -> int:
    """Crée un événement via l'interface et retourne son identifiant (en configuration)."""
    reponse = poster(client, "/evenements/creer", {"nom": nom})
    assert reponse.status_code == 200
    correspondance = re.search(r"/evenements/(\d+)/configuration", reponse.request.path)
    assert correspondance, "La redirection vers la configuration est attendue"
    return int(correspondance.group(1))


def ajouter_proposition(client, id_evenement: int, type_proposition: str, libelle: str, montant=None, devise=None):
    donnees = {"type": type_proposition, "libelle": libelle}
    if montant is not None:
        donnees["montant"] = str(montant)
    if devise is not None:
        donnees["devise"] = devise
    return poster(client, f"/evenements/{id_evenement}/propositions", donnees)


def creer_evenement_pret(app, client, nom: str = "Cinéma du samedi soir") -> dict:
    """Crée un événement complet via l'interface et retourne ses identifiants."""
    id_evenement = creer_evenement_configuration(client, nom)
    ajouter_proposition(client, id_evenement, "ACTIVITE", "Cinéma")
    ajouter_proposition(client, id_evenement, "ACTIVITE", "Bowling")
    ajouter_proposition(client, id_evenement, "DATE", "Samedi 12 décembre 2026 (soirée)")
    ajouter_proposition(client, id_evenement, "DATE", "Dimanche 13 décembre 2026 (après-midi)")
    ajouter_proposition(client, id_evenement, "BUDGET", "Petit budget", "20", "EUR")
    ajouter_proposition(client, id_evenement, "BUDGET", "Budget confort", "40", "EUR")
    reponse = poster(client, f"/evenements/{id_evenement}/terminer")
    assert reponse.status_code == 200

    evenement = lignes(app, "SELECT * FROM evenement WHERE id_evenement = ?", (id_evenement,))[0]
    propositions = lignes(
        app,
        "SELECT * FROM proposition WHERE id_evenement = ? ORDER BY id_proposition",
        (id_evenement,),
    )
    ids = {"ACTIVITE": [], "DATE": [], "BUDGET": []}
    for proposition in propositions:
        ids[proposition["type"]].append(proposition["id_proposition"])
    return {
        "id": id_evenement,
        "token": evenement["lien_invitation"],
        "propositions": ids,
    }


def rejoindre(client, token: str, suivre: bool = True):
    return client.get(f"/invitation/{token}", follow_redirects=suivre)


def voter(client, id_evenement: int, activites, dates, budgets, suivre: bool = True):
    donnees = {
        "activites": [str(i) for i in activites],
        "dates": [str(i) for i in dates],
        "budget": [str(i) for i in budgets],
    }
    return poster(client, f"/evenements/{id_evenement}/vote", donnees, suivre=suivre)


def creer_evenement_avec_participant(app, organisateur, participant, nom="Cinéma du samedi soir"):
    """Crée un événement prêt, inscrit un participant et retourne (infos, id_participation)."""
    infos = creer_evenement_pret(app, organisateur, nom)
    inscrire(participant, email="bob@example.com", prenom="Bob", nom="Martin")
    reponse = rejoindre(participant, infos["token"])
    assert reponse.status_code == 200
    id_participation = valeur(
        app,
        """
        SELECT p.id_participation
        FROM participation p
        JOIN utilisateur u ON u.id_utilisateur = p.id_utilisateur
        WHERE p.id_evenement = ? AND u.email = 'bob@example.com'
        """,
        (infos["id"],),
    )
    infos["id_participation_bob"] = id_participation
    return infos
