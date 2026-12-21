"""Inscription, connexion et déconnexion (ADR-004 : compte obligatoire)."""
from __future__ import annotations

import functools
import re
import secrets
import sqlite3

from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from .db import get_db

bp = Blueprint("auth", __name__)

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
LONGUEUR_MIN_MOT_DE_PASSE = 8


def est_url_locale(cible: str | None) -> bool:
    """Autorise uniquement les redirections internes (évite les redirections ouvertes)."""
    if not cible:
        return False
    return (
        cible.startswith("/")
        and not cible.startswith("//")
        and "\\" not in cible
        and "\r" not in cible
        and "\n" not in cible
    )


def rediriger_vers_cible(cible: str | None, defaut: str):
    if est_url_locale(cible):
        return redirect(cible)
    return redirect(defaut)


def login_required(vue):
    """Exige un utilisateur connecté ; mémorise la page demandée pour y revenir après connexion."""

    @functools.wraps(vue)
    def enveloppe(**kwargs):
        if g.user is None:
            flash("Veuillez vous connecter pour accéder à cette page.", "info")
            cible = request.full_path if request.query_string else request.path
            if cible.endswith("?"):
                cible = cible[:-1]
            return redirect(url_for("auth.login", next=cible))
        return vue(**kwargs)

    return enveloppe


def _ouvrir_session(id_utilisateur: int) -> None:
    """Ouvre une session propre et régénère le jeton CSRF."""
    session.clear()
    session["user_id"] = id_utilisateur
    session["csrf_token"] = secrets.token_urlsafe(32)


@bp.route("/inscription", methods=("GET", "POST"))
def register():
    if g.user is not None:
        return redirect(url_for("events.dashboard"))

    suivant = request.values.get("next", "")
    valeurs = {"prenom": "", "nom": "", "email": ""}

    if request.method == "POST":
        valeurs["prenom"] = " ".join((request.form.get("prenom") or "").split())
        valeurs["nom"] = " ".join((request.form.get("nom") or "").split())
        valeurs["email"] = (request.form.get("email") or "").strip().lower()
        mot_de_passe = request.form.get("mot_de_passe") or ""
        confirmation = request.form.get("confirmation") or ""

        erreurs: list[str] = []
        if not valeurs["prenom"] or len(valeurs["prenom"]) > 80:
            erreurs.append("Le prénom est obligatoire (80 caractères maximum).")
        if not valeurs["nom"] or len(valeurs["nom"]) > 80:
            erreurs.append("Le nom est obligatoire (80 caractères maximum).")
        if not EMAIL_REGEX.fullmatch(valeurs["email"]) or len(valeurs["email"]) > 190:
            erreurs.append("L'adresse e-mail n'est pas valide.")
        if len(mot_de_passe) < LONGUEUR_MIN_MOT_DE_PASSE:
            erreurs.append(
                f"Le mot de passe doit contenir au moins {LONGUEUR_MIN_MOT_DE_PASSE} caractères."
            )
        if len(mot_de_passe) > 128:
            erreurs.append("Le mot de passe est trop long (128 caractères maximum).")
        if mot_de_passe != confirmation:
            erreurs.append("Les deux mots de passe ne correspondent pas.")

        if not erreurs:
            base = get_db()
            try:
                curseur = base.execute(
                    """
                    INSERT INTO utilisateur (nom, prenom, email, mot_de_passe)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        valeurs["nom"],
                        valeurs["prenom"],
                        valeurs["email"],
                        generate_password_hash(mot_de_passe),
                    ),
                )
                base.commit()
            except sqlite3.IntegrityError:
                base.rollback()
                erreurs.append("Un compte existe déjà avec cette adresse e-mail.")
            else:
                _ouvrir_session(curseur.lastrowid)
                flash(
                    f"Bienvenue {valeurs['prenom']} ! Votre compte a été créé.",
                    "success",
                )
                return rediriger_vers_cible(suivant, url_for("events.dashboard"))

        for erreur in erreurs:
            flash(erreur, "error")
        return (
            render_template("auth/register.html", valeurs=valeurs, suivant=suivant),
            400,
        )

    return render_template("auth/register.html", valeurs=valeurs, suivant=suivant)


@bp.route("/connexion", methods=("GET", "POST"))
def login():
    if g.user is not None:
        return redirect(url_for("events.dashboard"))

    suivant = request.values.get("next", "")
    email = ""

    if request.method == "POST":
        email = (request.form.get("email") or "").strip().lower()
        mot_de_passe = request.form.get("mot_de_passe") or ""
        utilisateur = (
            get_db()
            .execute(
                "SELECT * FROM utilisateur WHERE email = ? COLLATE NOCASE",
                (email,),
            )
            .fetchone()
        )
        if (
            utilisateur is None
            or not mot_de_passe
            or not check_password_hash(utilisateur["mot_de_passe"], mot_de_passe)
        ):
            flash("Adresse e-mail ou mot de passe incorrect.", "error")
            return render_template("auth/login.html", email=email, suivant=suivant), 401

        _ouvrir_session(utilisateur["id_utilisateur"])
        flash(f"Content de vous revoir, {utilisateur['prenom']} !", "success")
        return rediriger_vers_cible(suivant, url_for("events.dashboard"))

    return render_template("auth/login.html", email=email, suivant=suivant)


@bp.post("/deconnexion")
@login_required
def logout():
    session.clear()
    flash("Vous êtes déconnecté.", "info")
    return redirect(url_for("auth.login"))
