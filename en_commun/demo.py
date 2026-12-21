"""Jeu de données de démonstration pour découvrir l'application rapidement.

Utilisation :
    flask --app app seed-demo
ou :
    python -m en_commun.demo

Tous les comptes de démonstration utilisent le mot de passe « demo1234 ».
Les données sont créées en respectant les triggers du schéma SQL (aucun
contournement : les mêmes règles s'appliquent que dans l'application).
"""
from __future__ import annotations

import secrets
from datetime import date, timedelta

from werkzeug.security import generate_password_hash

from .db import get_db

MOT_DE_PASSE_DEMO = "demo1234"

_JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
_MOIS = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]


def _date_fr(jour: date) -> str:
    return f"{_JOURS[jour.weekday()]} {jour.day} {_MOIS[jour.month - 1]} {jour.year}"


def _creer_utilisateur(base, hash_: str, prenom: str, nom: str, email: str) -> int:
    curseur = base.execute(
        "INSERT INTO utilisateur (nom, prenom, email, mot_de_passe) VALUES (?, ?, ?, ?)",
        (nom, prenom, email, hash_),
    )
    return curseur.lastrowid


def _creer_evenement_termine(
    base,
    id_organisateur: int,
    nom: str,
    activites: list[str],
    dates: list[str],
    budgets: list[tuple[str, int, str]],
) -> tuple[int, dict[str, list[int]]]:
    curseur = base.execute(
        "INSERT INTO evenement (nom, lien_invitation) VALUES (?, ?)",
        (nom, secrets.token_urlsafe(24)),
    )
    id_evenement = curseur.lastrowid
    base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'ORGANISATEUR')",
        (id_organisateur, id_evenement),
    )
    ids: dict[str, list[int]] = {"ACTIVITE": [], "DATE": [], "BUDGET": []}
    for libelle in activites:
        curseur = base.execute(
            "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'ACTIVITE', ?)",
            (id_evenement, libelle),
        )
        ids["ACTIVITE"].append(curseur.lastrowid)
    for libelle in dates:
        curseur = base.execute(
            "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'DATE', ?)",
            (id_evenement, libelle),
        )
        ids["DATE"].append(curseur.lastrowid)
    for libelle, montant_centimes, devise in budgets:
        curseur = base.execute(
            """
            INSERT INTO proposition (id_evenement, type, libelle, montant_centimes, devise)
            VALUES (?, 'BUDGET', ?, ?, ?)
            """,
            (id_evenement, libelle, montant_centimes, devise),
        )
        ids["BUDGET"].append(curseur.lastrowid)
    base.execute(
        "UPDATE evenement SET creation_terminee = 1 WHERE id_evenement = ?",
        (id_evenement,),
    )
    return id_evenement, ids


def _inscrire(base, id_evenement: int, id_utilisateur: int, role: str = "PARTICIPANT") -> int:
    curseur = base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, ?)",
        (id_utilisateur, id_evenement, role),
    )
    return curseur.lastrowid


def _voter(base, id_evenement: int, id_participation: int, choix: list[int]) -> None:
    for id_proposition in choix:
        base.execute(
            "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
            (id_participation, id_proposition, id_evenement),
        )
    base.execute(
        "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
        (id_participation,),
    )


def creer_donnees_demo() -> str:
    """Insère les comptes et événements de démonstration ; retourne un résumé lisible."""
    base = get_db()
    if base.execute(
        "SELECT 1 FROM utilisateur WHERE email = 'alice@example.com'"
    ).fetchone():
        return "Les données de démonstration existent déjà (alice@example.com trouvé)."

    hash_ = generate_password_hash(MOT_DE_PASSE_DEMO)

    alice = _creer_utilisateur(base, hash_, "Alice", "Dupont", "alice@example.com")
    bob = _creer_utilisateur(base, hash_, "Bob", "Martin", "bob@example.com")
    chloe = _creer_utilisateur(base, hash_, "Chloé", "Bernard", "chloe@example.com")
    david = _creer_utilisateur(base, hash_, "David", "Petit", "david@example.com")
    emma = _creer_utilisateur(base, hash_, "Emma", "Robert", "emma@example.com")

    aujourd_hui = date.today()
    samedi = aujourd_hui + timedelta(days=(5 - aujourd_hui.weekday()) % 7 or 7)
    dimanche = samedi + timedelta(days=1)
    vendredi = samedi + timedelta(days=6)
    prochain_dimanche = samedi + timedelta(days=8)

    # ------------------------------------------------------------------
    # Événement 1 : EN_PREPARATION, votes en cours (un vote incomplet)
    # ------------------------------------------------------------------
    id_evenement_1, ids_1 = _creer_evenement_termine(
        base,
        alice,
        "Cinéma du samedi soir",
        ["Cinéma", "Bowling", "Restaurant"],
        [
            f"{_date_fr(samedi)} (soirée)",
            f"{_date_fr(dimanche)} (après-midi)",
            f"{_date_fr(vendredi)} (soirée)",
        ],
        [
            ("Petit budget", 2000, "EUR"),
            ("Budget confort", 4000, "EUR"),
            ("Grand budget", 7000, "EUR"),
        ],
    )
    p_alice_1 = base.execute(
        "SELECT id_participation FROM participation WHERE id_utilisateur = ? AND id_evenement = ?",
        (alice, id_evenement_1),
    ).fetchone()["id_participation"]
    p_bob_1 = _inscrire(base, id_evenement_1, bob)
    p_chloe_1 = _inscrire(base, id_evenement_1, chloe)
    _inscrire(base, id_evenement_1, david)  # David a rejoint mais n'a pas encore voté.

    _voter(base, id_evenement_1, p_alice_1, [ids_1["ACTIVITE"][0], ids_1["DATE"][0], ids_1["BUDGET"][1]])
    _voter(base, id_evenement_1, p_bob_1, [ids_1["ACTIVITE"][0], ids_1["DATE"][0], ids_1["BUDGET"][0]])
    _voter(base, id_evenement_1, p_chloe_1, [ids_1["ACTIVITE"][2], ids_1["DATE"][0], ids_1["BUDGET"][1]])

    # ------------------------------------------------------------------
    # Événement 2 : CONFIRMÉ, résultats définitifs
    # ------------------------------------------------------------------
    id_evenement_2, ids_2 = _creer_evenement_termine(
        base,
        bob,
        "Randonnée au parc",
        ["Randonnée", "Pique-nique", "Musée"],
        [f"{_date_fr(prochain_dimanche)} (matin)", f"{_date_fr(prochain_dimanche + timedelta(days=7))} (matin)"],
        [("Pique-nique partagé", 1000, "EUR"), ("Budget confort", 2500, "EUR")],
    )
    p_bob_2 = base.execute(
        "SELECT id_participation FROM participation WHERE id_utilisateur = ? AND id_evenement = ?",
        (bob, id_evenement_2),
    ).fetchone()["id_participation"]
    p_alice_2 = _inscrire(base, id_evenement_2, alice)
    p_chloe_2 = _inscrire(base, id_evenement_2, chloe)
    p_emma_2 = _inscrire(base, id_evenement_2, emma)

    _voter(base, id_evenement_2, p_bob_2, [ids_2["ACTIVITE"][0], ids_2["DATE"][0], ids_2["BUDGET"][0]])
    _voter(base, id_evenement_2, p_alice_2, [ids_2["ACTIVITE"][0], ids_2["DATE"][0], ids_2["BUDGET"][0]])
    _voter(base, id_evenement_2, p_chloe_2, [ids_2["ACTIVITE"][1], ids_2["DATE"][0], ids_2["BUDGET"][0]])
    _voter(base, id_evenement_2, p_emma_2, [ids_2["ACTIVITE"][0], ids_2["DATE"][1], ids_2["BUDGET"][0]])
    base.execute(
        "UPDATE evenement SET statut_evenement = 'CONFIRME' WHERE id_evenement = ?",
        (id_evenement_2,),
    )

    # ------------------------------------------------------------------
    # Événement 3 : création en cours (propositions non terminées)
    # ------------------------------------------------------------------
    curseur = base.execute(
        "INSERT INTO evenement (nom, lien_invitation) VALUES (?, ?)",
        ("Anniversaire de Chloé", secrets.token_urlsafe(24)),
    )
    id_evenement_3 = curseur.lastrowid
    base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'ORGANISATEUR')",
        (alice, id_evenement_3),
    )
    base.execute(
        "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'ACTIVITE', ?)",
        (id_evenement_3, "Soirée jeux de société"),
    )

    base.commit()

    return (
        "Données de démonstration créées.\n"
        f"  Mot de passe pour tous les comptes : {MOT_DE_PASSE_DEMO}\n"
        "  Comptes :\n"
        "    - alice@example.com  (organisatrice de « Cinéma du samedi soir » et « Anniversaire de Chloé »)\n"
        "    - bob@example.com    (participant à « Cinéma du samedi soir », organisateur de « Randonnée au parc »)\n"
        "    - chloe@example.com  (participante aux deux premiers événements)\n"
        "    - david@example.com  (a rejoint « Cinéma du samedi soir » sans avoir voté)\n"
        "    - emma@example.com   (a voté pour « Randonnée au parc »)\n"
        "  Événements :\n"
        f"    #{id_evenement_1} « Cinéma du samedi soir » — en préparation, 3 votes complets / 4 participants\n"
        f"    #{id_evenement_2} « Randonnée au parc » — confirmé, résultats définitifs\n"
        f"    #{id_evenement_3} « Anniversaire de Chloé » — création en cours pour Alice"
    )


if __name__ == "__main__":
    from . import create_app

    application = create_app()
    with application.app_context():
        print(creer_donnees_demo())
