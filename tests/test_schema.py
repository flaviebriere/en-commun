"""Tests du schéma SQL : tables, contraintes, triggers et vues (règles RG*)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

SCHEMA = (Path(__file__).resolve().parents[1] / "en_commun" / "schema.sql").read_text(
    encoding="utf-8"
)


@pytest.fixture
def base():
    connexion = sqlite3.connect(":memory:")
    connexion.row_factory = sqlite3.Row
    connexion.executescript(SCHEMA)
    connexion.execute("PRAGMA foreign_keys = ON")
    yield connexion
    connexion.close()


def utilisateur(base, email="alice@example.com", nom="Dupont", prenom="Alice") -> int:
    curseur = base.execute(
        "INSERT INTO utilisateur (nom, prenom, email, mot_de_passe) VALUES (?, ?, ?, 'hash')",
        (nom, prenom, email),
    )
    return curseur.lastrowid


def _creer_evenement(
    base,
    id_organisateur,
    nom="Cinéma du samedi",
    activites=("Cinéma",),
    dates=("Samedi 12 décembre",),
    budgets=(("Confort", 2500, "EUR"),),
):
    """Crée un événement complet avec les propositions fournies puis termine la création."""
    curseur = base.execute(
        "INSERT INTO evenement (nom, lien_invitation) VALUES (?, ?)",
        (nom, f"jeton-{nom}-{id_organisateur}"),
    )
    id_evenement = curseur.lastrowid
    base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'ORGANISATEUR')",
        (id_organisateur, id_evenement),
    )
    ids = {"ACTIVITE": [], "DATE": [], "BUDGET": []}
    for libelle in activites:
        ids["ACTIVITE"].append(
            base.execute(
                "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'ACTIVITE', ?)",
                (id_evenement, libelle),
            ).lastrowid
        )
    for libelle in dates:
        ids["DATE"].append(
            base.execute(
                "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'DATE', ?)",
                (id_evenement, libelle),
            ).lastrowid
        )
    for libelle, montant, devise in budgets:
        ids["BUDGET"].append(
            base.execute(
                "INSERT INTO proposition (id_evenement, type, libelle, montant_centimes, devise) VALUES (?, 'BUDGET', ?, ?, ?)",
                (id_evenement, libelle, montant, devise),
            ).lastrowid
        )
    base.execute(
        "UPDATE evenement SET creation_terminee = 1 WHERE id_evenement = ?",
        (id_evenement,),
    )
    return id_evenement, ids


def evenement_en_preparation(base, id_organisateur, nom="Cinéma du samedi"):
    """Crée un événement complet (1 activité, 1 date, 1 budget) et retourne (id, ids)."""
    id_evenement, ids = _creer_evenement(base, id_organisateur, nom)
    return id_evenement, {type_p: valeurs[0] for type_p, valeurs in ids.items()}


def inscrire_participant(base, id_utilisateur, id_evenement) -> int:
    curseur = base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'PARTICIPANT')",
        (id_utilisateur, id_evenement),
    )
    return curseur.lastrowid


def voter(base, id_evenement, id_participation, ids_choisis):
    for id_proposition in ids_choisis:
        base.execute(
            "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
            (id_participation, id_proposition, id_evenement),
        )
    base.execute(
        "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
        (id_participation,),
    )
    base.commit()


# ---------------------------------------------------------------------------
#  Création de l'événement et des propositions
# ---------------------------------------------------------------------------
def test_creation_evenement_exige_les_trois_types_de_propositions(base):
    alice = utilisateur(base)
    curseur = base.execute(
        "INSERT INTO evenement (nom, lien_invitation) VALUES ('Sortie', 'jeton-1')"
    )
    id_evenement = curseur.lastrowid
    base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'ORGANISATEUR')",
        (alice, id_evenement),
    )

    with pytest.raises(sqlite3.IntegrityError, match="ACTIVITE"):
        base.execute(
            "UPDATE evenement SET creation_terminee = 1 WHERE id_evenement = ?",
            (id_evenement,),
        )

    base.execute(
        "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'ACTIVITE', 'Bowling')",
        (id_evenement,),
    )
    with pytest.raises(sqlite3.IntegrityError, match="DATE"):
        base.execute(
            "UPDATE evenement SET creation_terminee = 1 WHERE id_evenement = ?",
            (id_evenement,),
        )

    base.execute(
        "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'DATE', 'Samedi')",
        (id_evenement,),
    )
    with pytest.raises(sqlite3.IntegrityError, match="BUDGET"):
        base.execute(
            "UPDATE evenement SET creation_terminee = 1 WHERE id_evenement = ?",
            (id_evenement,),
        )

    base.execute(
        "INSERT INTO proposition (id_evenement, type, libelle, montant_centimes, devise) VALUES (?, 'BUDGET', 'Confort', 2500, 'EUR')",
        (id_evenement,),
    )
    base.execute(
        "UPDATE evenement SET creation_terminee = 1 WHERE id_evenement = ?",
        (id_evenement,),
    )
    assert (
        base.execute(
            "SELECT creation_terminee FROM evenement WHERE id_evenement = ?",
            (id_evenement,),
        ).fetchone()[0]
        == 1
    )


def test_participant_ne_peut_rejoindre_avant_fin_creation(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement = base.execute(
        "INSERT INTO evenement (nom, lien_invitation) VALUES ('Sortie', 'jeton-1')"
    ).lastrowid
    base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'ORGANISATEUR')",
        (alice, id_evenement),
    )

    with pytest.raises(sqlite3.IntegrityError, match="pas terminee"):
        inscrire_participant(base, bob, id_evenement)


def test_propositions_verrouillees_apres_fin_creation(base):
    alice = utilisateur(base)
    id_evenement, ids = evenement_en_preparation(base, alice)
    base.commit()

    with pytest.raises(sqlite3.IntegrityError, match="verrouillees"):
        base.execute(
            "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'ACTIVITE', 'Musée')",
            (id_evenement,),
        )

    with pytest.raises(sqlite3.IntegrityError, match="verrouillees"):
        base.execute(
            "UPDATE proposition SET libelle = 'Autre' WHERE id_proposition = ?",
            (ids["ACTIVITE"],),
        )


def test_un_seul_organisateur_par_evenement(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, _ = evenement_en_preparation(base, alice)

    with pytest.raises(sqlite3.IntegrityError):
        base.execute(
            "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'ORGANISATEUR')",
            (bob, id_evenement),
        )


def test_un_utilisateur_ne_participe_qu_une_fois(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, _ = evenement_en_preparation(base, alice)
    inscrire_participant(base, bob, id_evenement)

    with pytest.raises(sqlite3.IntegrityError):
        inscrire_participant(base, bob, id_evenement)


def test_email_unique_sans_casse(base):
    utilisateur(base, "alice@example.com")
    with pytest.raises(sqlite3.IntegrityError):
        utilisateur(base, "ALICE@example.com", "Autre", "Personne")


# ---------------------------------------------------------------------------
#  Contraintes sur les propositions
# ---------------------------------------------------------------------------
def test_budget_exige_montant_et_devise_de_trois_caracteres(base):
    alice = utilisateur(base)
    id_evenement = base.execute(
        "INSERT INTO evenement (nom, lien_invitation) VALUES ('Sortie', 'jeton-1')"
    ).lastrowid

    with pytest.raises(sqlite3.IntegrityError):
        base.execute(
            "INSERT INTO proposition (id_evenement, type, libelle) VALUES (?, 'BUDGET', 'Sans montant')",
            (id_evenement,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        base.execute(
            "INSERT INTO proposition (id_evenement, type, libelle, montant_centimes, devise) VALUES (?, 'BUDGET', 'Devise invalide', 1000, 'EURO')",
            (id_evenement,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        base.execute(
            "INSERT INTO proposition (id_evenement, type, libelle, montant_centimes, devise) VALUES (?, 'BUDGET', 'Montant négatif', -100, 'EUR')",
            (id_evenement,),
        )
    with pytest.raises(sqlite3.IntegrityError):
        base.execute(
            "INSERT INTO proposition (id_evenement, type, libelle, montant_centimes, devise) VALUES (?, 'ACTIVITE', 'Avec montant', 1000, 'EUR')",
            (id_evenement,),
        )

    base.execute(
        "INSERT INTO proposition (id_evenement, type, libelle, montant_centimes, devise) VALUES (?, 'BUDGET', 'Gratuit', 0, 'EUR')",
        (id_evenement,),
    )


# ---------------------------------------------------------------------------
#  Votes : validation, invalidation, unicité du budget
# ---------------------------------------------------------------------------
def test_validation_vote_exige_activite_date_et_un_seul_budget(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, ids = evenement_en_preparation(base, alice)
    id_participation = inscrire_participant(base, bob, id_evenement)

    with pytest.raises(sqlite3.IntegrityError, match="activite"):
        base.execute(
            "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
            (id_participation,),
        )

    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (id_participation, ids["ACTIVITE"], id_evenement),
    )
    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (id_participation, ids["DATE"], id_evenement),
    )
    with pytest.raises(sqlite3.IntegrityError, match="budget"):
        base.execute(
            "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
            (id_participation,),
        )

    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (id_participation, ids["BUDGET"], id_evenement),
    )
    base.execute(
        "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
        (id_participation,),
    )
    etat = base.execute(
        "SELECT etat_vote FROM vue_etat_votes WHERE id_participation = ?",
        (id_participation,),
    ).fetchone()[0]
    assert etat == "COMPLET"


def test_un_seul_budget_par_participation(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, ids = _creer_evenement(
        base,
        alice,
        budgets=[("Confort", 2500, "EUR"), ("Économique", 1000, "EUR")],
    )
    id_participation = inscrire_participant(base, bob, id_evenement)
    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (id_participation, ids["BUDGET"][0], id_evenement),
    )

    with pytest.raises(sqlite3.IntegrityError, match="seul budget"):
        base.execute(
            "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
            (id_participation, ids["BUDGET"][1], id_evenement),
        )


def test_modifier_un_choix_invalide_le_vote(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, ids = _creer_evenement(
        base, alice, activites=["Cinéma", "Bowling"]
    )
    id_participation = inscrire_participant(base, bob, id_evenement)
    voter(
        base,
        id_evenement,
        id_participation,
        [ids["ACTIVITE"][0], ids["DATE"][0], ids["BUDGET"][0]],
    )
    seconde_activite = ids["ACTIVITE"][1]
    assert (
        base.execute(
            "SELECT vote_valide FROM participation WHERE id_participation = ?",
            (id_participation,),
        ).fetchone()[0]
        == 1
    )

    # Ajout d'une activité : le vote redevient « en attente » (RG39).
    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (id_participation, seconde_activite, id_evenement),
    )
    assert (
        base.execute(
            "SELECT vote_valide FROM participation WHERE id_participation = ?",
            (id_participation,),
        ).fetchone()[0]
        == 0
    )
    assert (
        base.execute(
            "SELECT etat_vote FROM vue_etat_votes WHERE id_participation = ?",
            (id_participation,),
        ).fetchone()[0]
        == "VIDE"
    )

    # Suppression d'un choix : le vote reste « en attente » puis revalidable.
    base.execute(
        "DELETE FROM choix WHERE id_participation = ? AND id_proposition = ?",
        (id_participation, seconde_activite),
    )
    base.execute(
        "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
        (id_participation,),
    )
    assert (
        base.execute(
            "SELECT etat_vote FROM vue_etat_votes WHERE id_participation = ?",
            (id_participation,),
        ).fetchone()[0]
        == "COMPLET"
    )


def test_resultats_comptent_uniquement_les_votes_complets(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    chloe = utilisateur(base, "chloe@example.com", "Bernard", "Chloé")
    id_evenement, ids = _creer_evenement(
        base,
        alice,
        activites=["Cinéma", "Bowling"],
        dates=["Samedi 12 décembre", "Dimanche 13 décembre"],
        budgets=[("Confort", 2500, "EUR"), ("Économique", 1000, "EUR")],
    )
    bowling = ids["ACTIVITE"][1]
    date_2 = ids["DATE"][1]
    budget_2 = ids["BUDGET"][1]

    p_alice = base.execute(
        "SELECT id_participation FROM participation WHERE id_utilisateur = ? AND id_evenement = ?",
        (alice, id_evenement),
    ).fetchone()[0]
    p_bob = inscrire_participant(base, bob, id_evenement)
    p_chloe = inscrire_participant(base, chloe, id_evenement)

    # Alice : vote complet sur Cinéma + Samedi + Confort.
    voter(
        base,
        id_evenement,
        p_alice,
        [ids["ACTIVITE"][0], ids["DATE"][0], ids["BUDGET"][0]],
    )
    # Bob : vote complet sur Bowling + Samedi + Économique.
    voter(base, id_evenement, p_bob, [bowling, ids["DATE"][0], budget_2])
    # Chloé : choix saisis mais vote NON validé (VIDE).
    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (p_chloe, bowling, id_evenement),
    )
    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (p_chloe, date_2, id_evenement),
    )
    base.execute(
        "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
        (p_chloe, ids["BUDGET"][0], id_evenement),
    )
    base.commit()

    resultats = {
        ligne["libelle"]: ligne["nombre_votes"]
        for ligne in base.execute(
            "SELECT libelle, nombre_votes FROM vue_resultats_votes WHERE id_evenement = ?",
            (id_evenement,),
        ).fetchall()
    }
    assert resultats["Cinéma"] == 1
    assert resultats["Bowling"] == 1  # le choix de Chloé (vote vide) n'est pas compté
    assert resultats["Samedi 12 décembre"] == 2
    assert resultats["Dimanche 13 décembre"] == 0
    assert resultats["Confort"] == 1
    assert resultats["Économique"] == 1


# ---------------------------------------------------------------------------
#  Confirmation, verrouillage, suppression en cascade
# ---------------------------------------------------------------------------
def test_confirmation_verrouille_invitations_et_votes(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    chloe = utilisateur(base, "chloe@example.com", "Bernard", "Chloé")
    id_evenement, ids = evenement_en_preparation(base, alice)
    id_participation_bob = inscrire_participant(base, bob, id_evenement)
    voter(
        base,
        id_evenement,
        id_participation_bob,
        [ids["ACTIVITE"], ids["DATE"], ids["BUDGET"]],
    )

    base.execute(
        "UPDATE evenement SET statut_evenement = 'CONFIRME' WHERE id_evenement = ?",
        (id_evenement,),
    )
    base.commit()

    # Plus de nouvel arrivant.
    with pytest.raises(sqlite3.IntegrityError, match="deja confirme"):
        inscrire_participant(base, chloe, id_evenement)

    # Plus de modification de vote (ajout, suppression, validation).
    with pytest.raises(sqlite3.IntegrityError, match="verrouilles"):
        base.execute(
            "DELETE FROM choix WHERE id_participation = ?",
            (id_participation_bob,),
        )
    with pytest.raises(sqlite3.IntegrityError, match="verrouilles"):
        base.execute(
            "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
            (id_participation_bob, ids["ACTIVITE"], id_evenement),
        )

    # Impossibilité de revenir en arrière.
    with pytest.raises(sqlite3.IntegrityError, match="ne peut plus etre modifie"):
        base.execute(
            "UPDATE evenement SET statut_evenement = 'EN_PREPARATION' WHERE id_evenement = ?",
            (id_evenement,),
        )


def test_validation_vote_impossible_sur_evenement_confirme(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, ids = evenement_en_preparation(base, alice)
    id_participation = inscrire_participant(base, bob, id_evenement)
    for id_proposition in ids.values():
        base.execute(
            "INSERT INTO choix (id_participation, id_proposition, id_evenement) VALUES (?, ?, ?)",
            (id_participation, id_proposition, id_evenement),
        )
    base.execute(
        "UPDATE evenement SET statut_evenement = 'CONFIRME' WHERE id_evenement = ?",
        (id_evenement,),
    )

    with pytest.raises(sqlite3.IntegrityError, match="confirme"):
        base.execute(
            "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
            (id_participation,),
        )


def test_confirmation_impossible_avant_fin_creation(base):
    alice = utilisateur(base)
    id_evenement = base.execute(
        "INSERT INTO evenement (nom, lien_invitation) VALUES ('Sortie', 'jeton-1')"
    ).lastrowid
    base.execute(
        "INSERT INTO participation (id_utilisateur, id_evenement, role) VALUES (?, ?, 'ORGANISATEUR')",
        (alice, id_evenement),
    )

    with pytest.raises(sqlite3.IntegrityError, match="terminee"):
        base.execute(
            "UPDATE evenement SET statut_evenement = 'CONFIRME' WHERE id_evenement = ?",
            (id_evenement,),
        )


def test_depart_participant_supprime_ses_choix(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, ids = evenement_en_preparation(base, alice)
    id_participation = inscrire_participant(base, bob, id_evenement)
    voter(
        base,
        id_evenement,
        id_participation,
        [ids["ACTIVITE"], ids["DATE"], ids["BUDGET"]],
    )

    base.execute("DELETE FROM participation WHERE id_participation = ?", (id_participation,))
    base.commit()
    assert (
        base.execute(
            "SELECT COUNT(*) FROM choix WHERE id_participation = ?", (id_participation,)
        ).fetchone()[0]
        == 0
    )
    assert base.execute("SELECT COUNT(*) FROM participation").fetchone()[0] == 1


def test_suppression_evenement_entraine_tout_en_cascade(base):
    alice = utilisateur(base)
    bob = utilisateur(base, "bob@example.com", "Martin", "Bob")
    id_evenement, ids = evenement_en_preparation(base, alice)
    id_participation = inscrire_participant(base, bob, id_evenement)
    voter(
        base,
        id_evenement,
        id_participation,
        [ids["ACTIVITE"], ids["DATE"], ids["BUDGET"]],
    )
    base.execute(
        "UPDATE evenement SET statut_evenement = 'CONFIRME' WHERE id_evenement = ?",
        (id_evenement,),
    )
    base.commit()

    base.execute("DELETE FROM evenement WHERE id_evenement = ?", (id_evenement,))
    base.commit()

    for table in ("participation", "proposition", "choix"):
        assert base.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    # Les utilisateurs ne sont pas supprimés avec l'événement.
    assert base.execute("SELECT COUNT(*) FROM utilisateur").fetchone()[0] == 2
