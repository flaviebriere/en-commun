"""Événements, propositions, invitations, votes et résultats.

Le cycle de vie d'un événement (règles RG01 à RG46 du rapport) :
1. l'organisateur crée l'événement (EN_PREPARATION, création non terminée) ;
2. il ajoute ses propositions ACTIVITE / DATE / BUDGET, puis termine la création ;
3. les participants rejoignent via le lien d'invitation et valident leur vote ;
4. l'organisateur confirme l'événement : votes et invitations sont verrouillés ;
5. les résultats définitifs sont calculés sur les seuls votes COMPLETS.
"""
from __future__ import annotations

import re
import secrets
import sqlite3
from decimal import Decimal, InvalidOperation

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from .auth import login_required
from .db import get_db

bp = Blueprint("events", __name__)

TYPES_PROPOSITION = ("ACTIVITE", "DATE", "BUDGET")
ANCRES = {"ACTIVITE": "activites", "DATE": "dates", "BUDGET": "budgets"}
DEVISES_PROPOSEES = ("EUR", "USD", "GBP", "CHF", "CAD", "JPY")
MONTANT_MAX_CENTIMES = 100_000_000  # 1 000 000,00 en unité de la devise


# ---------------------------------------------------------------------------
#  Accueil et tableau de bord
# ---------------------------------------------------------------------------
@bp.get("/")
def accueil():
    if g.user is not None:
        return redirect(url_for("events.dashboard"))
    return render_template("accueil.html")


@bp.get("/evenements")
@login_required
def dashboard():
    evenements = get_db().execute(
        """
        SELECT
            e.*,
            p.role AS mon_role,
            (
                SELECT COUNT(*)
                FROM participation pa
                WHERE pa.id_evenement = e.id_evenement
            ) AS nb_participants,
            (
                SELECT COUNT(*)
                FROM vue_etat_votes ev
                WHERE ev.id_evenement = e.id_evenement
                  AND ev.etat_vote = 'COMPLET'
            ) AS nb_votes_complets
        FROM evenement e
        JOIN participation p
          ON p.id_evenement = e.id_evenement
         AND p.id_utilisateur = ?
        ORDER BY
            CASE
                WHEN e.statut_evenement = 'CONFIRME' THEN 2
                WHEN e.creation_terminee = 0 THEN 0
                ELSE 1
            END,
            e.id_evenement DESC
        """,
        (g.user["id_utilisateur"],),
    ).fetchall()
    return render_template("events/dashboard.html", evenements=evenements)


@bp.post("/evenements/creer")
@login_required
def creer_evenement():
    nom = " ".join((request.form.get("nom") or "").split())
    if not nom:
        flash("Le nom de l'événement est obligatoire.", "error")
        return redirect(url_for("events.dashboard"))
    if len(nom) > 120:
        flash("Le nom de l'événement est trop long (120 caractères maximum).", "error")
        return redirect(url_for("events.dashboard"))

    base = get_db()
    jeton = secrets.token_urlsafe(24)
    try:
        curseur = base.execute(
            "INSERT INTO evenement (nom, lien_invitation) VALUES (?, ?)",
            (nom, jeton),
        )
        id_evenement = curseur.lastrowid
        # L'organisateur est lui-même participant à son événement (RG14).
        base.execute(
            """
            INSERT INTO participation (id_utilisateur, id_evenement, role)
            VALUES (?, ?, 'ORGANISATEUR')
            """,
            (g.user["id_utilisateur"], id_evenement),
        )
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Impossible de créer l'événement : {erreur}", "error")
        return redirect(url_for("events.dashboard"))

    flash(
        "Événement créé ! Ajoutez au moins une activité, une date et un budget, "
        "puis terminez la création pour activer le lien d'invitation.",
        "info",
    )
    return redirect(url_for("events.configuration", event_id=id_evenement))


@bp.post("/evenements/rejoindre")
@login_required
def rejoindre_par_lien():
    """Permet de coller un lien d'invitation complet ou son code depuis le tableau de bord."""
    brut = (request.form.get("lien") or "").strip()
    correspondance = re.search(r"(?:/invitation/)?([A-Za-z0-9_-]{16,128})/?(?:[?#].*)?$", brut)
    if not correspondance:
        flash("Le lien ou le code d'invitation saisi n'est pas valide.", "error")
        return redirect(url_for("events.dashboard"))
    return redirect(url_for("events.rejoindre", token=correspondance.group(1)))


# ---------------------------------------------------------------------------
#  Aides internes
# ---------------------------------------------------------------------------
def _get_evenement(id_evenement: int):
    evenement = get_db().execute(
        "SELECT * FROM evenement WHERE id_evenement = ?", (id_evenement,)
    ).fetchone()
    if evenement is None:
        abort(404)
    return evenement


def _get_participation(id_evenement: int, id_utilisateur: int | None = None):
    if id_utilisateur is None:
        id_utilisateur = g.user["id_utilisateur"]
    return get_db().execute(
        "SELECT * FROM participation WHERE id_evenement = ? AND id_utilisateur = ?",
        (id_evenement, id_utilisateur),
    ).fetchone()


def _evenement_et_participation(id_evenement: int):
    evenement = _get_evenement(id_evenement)
    participation = _get_participation(id_evenement)
    if participation is None:
        abort(403)
    return evenement, participation


def _lien_invitation(evenement) -> str:
    chemin = url_for("events.rejoindre", token=evenement["lien_invitation"])
    base_publique = (current_app.config.get("BASE_URL") or "").strip()
    if base_publique:
        return base_publique.rstrip("/") + chemin
    return url_for("events.rejoindre", token=evenement["lien_invitation"], _external=True)


def _etat_votes_evenement(id_evenement: int) -> tuple[int, int]:
    """Retourne (nombre de participations, nombre de votes COMPLETS)."""
    base = get_db()
    total = base.execute(
        "SELECT COUNT(*) FROM participation WHERE id_evenement = ?", (id_evenement,)
    ).fetchone()[0]
    complets = base.execute(
        """
        SELECT COUNT(*) FROM vue_etat_votes
        WHERE id_evenement = ? AND etat_vote = 'COMPLET'
        """,
        (id_evenement,),
    ).fetchone()[0]
    return total, complets


# ---------------------------------------------------------------------------
#  Configuration de l'événement (création des propositions)
# ---------------------------------------------------------------------------
@bp.get("/evenements/<int:event_id>/configuration")
@login_required
def configuration(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if participation["role"] != "ORGANISATEUR":
        abort(403)
    if evenement["creation_terminee"] == 1:
        return redirect(url_for("events.detail", event_id=event_id))

    propositions = get_db().execute(
        "SELECT * FROM proposition WHERE id_evenement = ? ORDER BY id_proposition",
        (event_id,),
    ).fetchall()
    groupes: dict[str, list] = {type_p: [] for type_p in TYPES_PROPOSITION}
    for proposition in propositions:
        groupes[proposition["type"]].append(proposition)

    return render_template(
        "events/configuration.html",
        evenement=evenement,
        groupes=groupes,
        devises=DEVISES_PROPOSEES,
    )


@bp.post("/evenements/<int:event_id>/propositions")
@login_required
def ajouter_proposition(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if participation["role"] != "ORGANISATEUR":
        abort(403)
    if evenement["creation_terminee"] == 1:
        flash("La création est terminée : les propositions sont verrouillées.", "error")
        return redirect(url_for("events.detail", event_id=event_id))

    type_proposition = (request.form.get("type") or "").strip().upper()
    if type_proposition not in TYPES_PROPOSITION:
        abort(400, description="Type de proposition inconnu.")

    libelle = " ".join((request.form.get("libelle") or "").split())
    if not libelle:
        flash("L'intitulé de la proposition est obligatoire.", "error")
        return redirect(
            url_for("events.configuration", event_id=event_id)
            + f"#{ANCRES[type_proposition]}"
        )
    if len(libelle) > 160:
        flash("L'intitulé est trop long (160 caractères maximum).", "error")
        return redirect(
            url_for("events.configuration", event_id=event_id)
            + f"#{ANCRES[type_proposition]}"
        )

    montant_centimes = None
    devise = None
    if type_proposition == "BUDGET":
        montant_brut = (
            (request.form.get("montant") or "")
            .strip()
            .replace(" ", "")
            .replace(",", ".")
        )
        if not re.fullmatch(r"\d+(\.\d{1,2})?", montant_brut):
            flash(
                "Le montant du budget doit être un nombre positif "
                "(deux décimales maximum, par exemple 25 ou 19,50).",
                "error",
            )
            return redirect(url_for("events.configuration", event_id=event_id) + "#budgets")
        try:
            montant = Decimal(montant_brut).quantize(Decimal("0.01"))
        except InvalidOperation:
            flash("Le montant du budget n'est pas valide.", "error")
            return redirect(url_for("events.configuration", event_id=event_id) + "#budgets")
        montant_centimes = int(montant * 100)
        if montant_centimes > MONTANT_MAX_CENTIMES:
            flash("Le montant du budget est trop élevé.", "error")
            return redirect(url_for("events.configuration", event_id=event_id) + "#budgets")

        devise = (request.form.get("devise") or "").strip().upper()
        if not re.fullmatch(r"[A-Z]{3}", devise):
            flash(
                "La devise doit être un code à trois lettres (par exemple EUR).",
                "error",
            )
            return redirect(url_for("events.configuration", event_id=event_id) + "#budgets")

    base = get_db()
    try:
        base.execute(
            """
            INSERT INTO proposition
                (id_evenement, type, libelle, montant_centimes, devise)
            VALUES (?, ?, ?, ?, ?)
            """,
            (event_id, type_proposition, libelle, montant_centimes, devise),
        )
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Ajout impossible : {erreur}", "error")
    else:
        flash("Proposition ajoutée.", "success")

    return redirect(
        url_for("events.configuration", event_id=event_id)
        + f"#{ANCRES[type_proposition]}"
    )


@bp.post("/evenements/<int:event_id>/propositions/<int:proposition_id>/supprimer")
@login_required
def supprimer_proposition(event_id: int, proposition_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if participation["role"] != "ORGANISATEUR":
        abort(403)
    if evenement["creation_terminee"] == 1:
        flash("La création est terminée : les propositions sont verrouillées.", "error")
        return redirect(url_for("events.detail", event_id=event_id))

    base = get_db()
    proposition = base.execute(
        "SELECT * FROM proposition WHERE id_proposition = ? AND id_evenement = ?",
        (proposition_id, event_id),
    ).fetchone()
    if proposition is None:
        abort(404)

    base.execute(
        "DELETE FROM proposition WHERE id_proposition = ? AND id_evenement = ?",
        (proposition_id, event_id),
    )
    base.commit()
    flash("Proposition supprimée.", "info")
    return redirect(
        url_for("events.configuration", event_id=event_id)
        + f"#{ANCRES[proposition['type']]}"
    )


@bp.post("/evenements/<int:event_id>/terminer")
@login_required
def terminer_creation(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if participation["role"] != "ORGANISATEUR":
        abort(403)
    if evenement["creation_terminee"] == 1:
        flash("La création de cet événement est déjà terminée.", "info")
        return redirect(url_for("events.detail", event_id=event_id))

    base = get_db()
    comptes = {type_p: 0 for type_p in TYPES_PROPOSITION}
    for ligne in base.execute(
        "SELECT type, COUNT(*) AS total FROM proposition WHERE id_evenement = ? GROUP BY type",
        (event_id,),
    ).fetchall():
        comptes[ligne["type"]] = ligne["total"]

    manquants = []
    if comptes["ACTIVITE"] == 0:
        manquants.append("au moins une activité")
    if comptes["DATE"] == 0:
        manquants.append("au moins une date")
    if comptes["BUDGET"] == 0:
        manquants.append("au moins un budget")
    if manquants:
        flash(
            "Pour terminer la création, ajoutez " + ", ".join(manquants) + ".",
            "error",
        )
        return redirect(url_for("events.configuration", event_id=event_id))

    try:
        base.execute(
            """
            UPDATE evenement
               SET creation_terminee = 1
             WHERE id_evenement = ? AND creation_terminee = 0
            """,
            (event_id,),
        )
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Impossible de terminer la création : {erreur}", "error")
        return redirect(url_for("events.configuration", event_id=event_id))

    flash(
        "Création terminée ! Le lien d'invitation est actif : partagez-le aux personnes "
        "que vous souhaitez inviter.",
        "success",
    )
    return redirect(url_for("events.detail", event_id=event_id))


# ---------------------------------------------------------------------------
#  Invitation (ADR-006) et détail de l'événement
# ---------------------------------------------------------------------------
@bp.get("/invitation/<token>")
def rejoindre(token: str):
    base = get_db()
    evenement = base.execute(
        "SELECT * FROM evenement WHERE lien_invitation = ?", (token,)
    ).fetchone()
    if evenement is None:
        abort(
            404,
            description="Ce lien d'invitation n'existe pas ou n'est plus valide.",
        )

    if g.user is None:
        flash(
            "Connectez-vous ou créez un compte pour rejoindre l'événement.",
            "info",
        )
        return redirect(
            url_for(
                "auth.login",
                next=url_for("events.rejoindre", token=token),
            )
        )

    id_evenement = evenement["id_evenement"]
    if _get_participation(id_evenement) is not None:
        flash("Vous faites déjà partie de cet événement.", "info")
        return redirect(url_for("events.detail", event_id=id_evenement))

    if evenement["creation_terminee"] == 0:
        flash(
            "Cet événement est encore en cours de création. "
            "Réessayez quand l'organisateur l'aura terminé.",
            "error",
        )
        return redirect(url_for("events.dashboard"))

    if evenement["statut_evenement"] == "CONFIRME":
        flash(
            "Cet événement est confirmé : il n'est plus possible de le rejoindre.",
            "error",
        )
        return redirect(url_for("events.dashboard"))

    try:
        base.execute(
            """
            INSERT INTO participation (id_utilisateur, id_evenement, role)
            VALUES (?, ?, 'PARTICIPANT')
            """,
            (g.user["id_utilisateur"], id_evenement),
        )
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Impossible de rejoindre l'événement : {erreur}", "error")
        return redirect(url_for("events.dashboard"))

    flash(
        f"Vous avez rejoint l'événement « {evenement['nom']} ». "
        "Vous pouvez maintenant voter !",
        "success",
    )
    return redirect(url_for("events.detail", event_id=id_evenement))


@bp.get("/evenements/<int:event_id>")
@login_required
def detail(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if evenement["creation_terminee"] == 0:
        if participation["role"] == "ORGANISATEUR":
            return redirect(url_for("events.configuration", event_id=event_id))
        abort(403)

    base = get_db()

    # Résultats par proposition, calculés par la vue SQL sur les votes COMPLETS.
    lignes = base.execute(
        "SELECT * FROM vue_resultats_votes WHERE id_evenement = ? ORDER BY id_proposition",
        (event_id,),
    ).fetchall()
    groupes: dict[str, list] = {type_p: [] for type_p in TYPES_PROPOSITION}
    for ligne in lignes:
        groupes[ligne["type"]].append(ligne)

    resultats: dict[str, list[dict]] = {}
    for type_p in TYPES_PROPOSITION:
        triees = sorted(
            groupes[type_p],
            key=lambda ligne: (-ligne["nombre_votes"], ligne["id_proposition"]),
        )
        meilleur_score = triees[0]["nombre_votes"] if triees else 0
        resultats[type_p] = [
            {
                "id_proposition": ligne["id_proposition"],
                "libelle": ligne["libelle"],
                "montant_centimes": ligne["montant_centimes"],
                "devise": ligne["devise"],
                "nombre_votes": ligne["nombre_votes"],
                "en_tete": meilleur_score > 0
                and ligne["nombre_votes"] == meilleur_score,
            }
            for ligne in triees
        ]

    # Avancement des votes (RG41) : chaque participant et l'état de son vote.
    participants = base.execute(
        """
        SELECT
            pa.id_participation,
            pa.role,
            pa.vote_valide,
            u.nom,
            u.prenom,
            COALESCE(ev.etat_vote, 'VIDE') AS etat_vote
        FROM participation pa
        JOIN utilisateur u ON u.id_utilisateur = pa.id_utilisateur
        LEFT JOIN vue_etat_votes ev ON ev.id_participation = pa.id_participation
        WHERE pa.id_evenement = ?
        ORDER BY
            CASE pa.role WHEN 'ORGANISATEUR' THEN 0 ELSE 1 END,
            u.nom COLLATE NOCASE,
            u.prenom COLLATE NOCASE
        """,
        (event_id,),
    ).fetchall()
    nb_votes_complets = sum(1 for p in participants if p["etat_vote"] == "COMPLET")
    vote_global_complet = (
        len(participants) > 0 and nb_votes_complets == len(participants)
    )

    # Largeur des barres de résultat (en % des votes complets).
    for lignes_resultat in resultats.values():
        for ligne in lignes_resultat:
            ligne["largeur"] = (
                round(100 * ligne["nombre_votes"] / nb_votes_complets, 1)
                if nb_votes_complets
                else 0
            )

    # Choix actuels de l'utilisateur connecté (pour préremplir le formulaire de vote).
    choix_utilisateur = base.execute(
        """
        SELECT c.id_proposition, pr.type
        FROM choix c
        JOIN proposition pr ON pr.id_proposition = c.id_proposition
        WHERE c.id_participation = ?
        """,
        (participation["id_participation"],),
    ).fetchall()
    mes_choix = {ligne["id_proposition"] for ligne in choix_utilisateur}
    mon_budget = next(
        (ligne["id_proposition"] for ligne in choix_utilisateur if ligne["type"] == "BUDGET"),
        None,
    )
    etat_vote_participation = base.execute(
        "SELECT etat_vote FROM vue_etat_votes WHERE id_participation = ?",
        (participation["id_participation"],),
    ).fetchone()["etat_vote"]

    return render_template(
        "events/detail.html",
        evenement=evenement,
        participation=participation,
        est_organisateur=participation["role"] == "ORGANISATEUR",
        ouvert=evenement["statut_evenement"] == "EN_PREPARATION",
        resultats=resultats,
        participants=participants,
        nb_votes_complets=nb_votes_complets,
        vote_global_complet=vote_global_complet,
        mes_choix=mes_choix,
        mon_budget=mon_budget,
        etat_vote_participation=etat_vote_participation,
        lien_invitation=_lien_invitation(evenement),
    )


# ---------------------------------------------------------------------------
#  Votes
# ---------------------------------------------------------------------------
@bp.post("/evenements/<int:event_id>/vote")
@login_required
def voter(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if evenement["statut_evenement"] != "EN_PREPARATION":
        flash("Cet événement est confirmé : les votes sont verrouillés.", "error")
        return redirect(url_for("events.detail", event_id=event_id) + "#mon-vote")

    base = get_db()
    propositions = base.execute(
        "SELECT id_proposition, type FROM proposition WHERE id_evenement = ?",
        (event_id,),
    ).fetchall()
    ids_par_type: dict[str, set[int]] = {type_p: set() for type_p in TYPES_PROPOSITION}
    for proposition in propositions:
        ids_par_type[proposition["type"]].add(proposition["id_proposition"])

    champs_vers_types = {
        "activites": "ACTIVITE",
        "dates": "DATE",
        "budget": "BUDGET",
    }

    def ids_selectionnes(champ: str) -> set[int]:
        type_proposition = champs_vers_types[champ]
        selection: set[int] = set()
        for valeur in request.form.getlist(champ):
            try:
                identifiant = int(valeur)
            except (TypeError, ValueError):
                continue
            if identifiant in ids_par_type[type_proposition]:
                selection.add(identifiant)
        return selection

    activites = ids_selectionnes("activites")
    dates = ids_selectionnes("dates")
    budgets = ids_selectionnes("budget")

    erreurs = []
    if not activites:
        erreurs.append("Sélectionnez au moins une activité.")
    if not dates:
        erreurs.append("Sélectionnez au moins une date.")
    if len(budgets) != 1:
        erreurs.append("Sélectionnez exactement un budget.")
    if erreurs:
        for erreur in erreurs:
            flash(erreur, "error")
        return redirect(url_for("events.detail", event_id=event_id) + "#mon-vote")

    try:
        # On remplace les choix du participant puis on valide le vote.
        # Les triggers SQLite invalident le vote à chaque modification de choix
        # et vérifient les conditions au moment de la validation (RG35 à RG39).
        base.execute(
            "DELETE FROM choix WHERE id_participation = ?",
            (participation["id_participation"],),
        )
        for id_proposition in sorted(activites | dates | budgets):
            base.execute(
                """
                INSERT INTO choix (id_participation, id_proposition, id_evenement)
                VALUES (?, ?, ?)
                """,
                (participation["id_participation"], id_proposition, event_id),
            )
        base.execute(
            "UPDATE participation SET vote_valide = 1 WHERE id_participation = ?",
            (participation["id_participation"],),
        )
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Vote non enregistré : {erreur}", "error")
        return redirect(url_for("events.detail", event_id=event_id) + "#mon-vote")

    flash(
        "Votre vote est validé ! Vous pouvez encore le modifier tant que "
        "l'événement est en préparation.",
        "success",
    )
    return redirect(url_for("events.detail", event_id=event_id) + "#resultats")


@bp.post("/evenements/<int:event_id>/quitter")
@login_required
def quitter_evenement(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if participation["role"] == "ORGANISATEUR":
        flash(
            "L'organisateur ne peut pas quitter son propre événement. "
            "Il peut en revanche le supprimer.",
            "error",
        )
        return redirect(url_for("events.detail", event_id=event_id))
    if evenement["statut_evenement"] != "EN_PREPARATION":
        flash("Un événement confirmé ne peut plus être quitté.", "error")
        return redirect(url_for("events.detail", event_id=event_id))

    base = get_db()
    try:
        # La suppression en cascade retire aussi les choix du participant (RG17).
        base.execute(
            "DELETE FROM participation WHERE id_participation = ?",
            (participation["id_participation"],),
        )
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Impossible de quitter l'événement : {erreur}", "error")
        return redirect(url_for("events.detail", event_id=event_id))

    flash(
        f"Vous avez quitté l'événement « {evenement['nom']} ». "
        "Votre participation et vos choix ont été supprimés.",
        "info",
    )
    return redirect(url_for("events.dashboard"))


# ---------------------------------------------------------------------------
#  Confirmation et suppression (organisateur)
# ---------------------------------------------------------------------------
@bp.post("/evenements/<int:event_id>/confirmer")
@login_required
def confirmer_evenement(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if participation["role"] != "ORGANISATEUR":
        abort(403)
    if evenement["statut_evenement"] == "CONFIRME":
        flash("Cet événement est déjà confirmé.", "info")
        return redirect(url_for("events.detail", event_id=event_id))

    total, complets = _etat_votes_evenement(event_id)
    base = get_db()
    try:
        base.execute(
            "UPDATE evenement SET statut_evenement = 'CONFIRME' WHERE id_evenement = ?",
            (event_id,),
        )
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Confirmation impossible : {erreur}", "error")
        return redirect(url_for("events.detail", event_id=event_id))

    flash(
        "L'événement est confirmé ! Les votes sont désormais verrouillés et "
        "les résultats sont définitifs.",
        "success",
    )
    if total != complets:
        flash(
            f"{total - complets} participation(s) n'ont pas de vote complet : "
            "seuls les votes complets sont pris en compte dans les résultats.",
            "info",
        )
    return redirect(url_for("events.detail", event_id=event_id) + "#resultats")


@bp.post("/evenements/<int:event_id>/supprimer")
@login_required
def supprimer_evenement(event_id: int):
    evenement, participation = _evenement_et_participation(event_id)
    if participation["role"] != "ORGANISATEUR":
        abort(403)

    base = get_db()
    try:
        # Les clés étrangères ON DELETE CASCADE suppriment participations,
        # propositions et choix liés (RG12).
        base.execute("DELETE FROM evenement WHERE id_evenement = ?", (event_id,))
        base.commit()
    except sqlite3.IntegrityError as erreur:
        base.rollback()
        flash(f"Suppression impossible : {erreur}", "error")
        return redirect(url_for("events.detail", event_id=event_id))

    flash(f"L'événement « {evenement['nom']} » a été supprimé.", "info")
    return redirect(url_for("events.dashboard"))
