"""Application « En commun » — organisation de sorties en groupe.

Usine d'application Flask (fabrique `create_app`) :
- configuration (base SQLite, clé de session, cookies) ;
- initialisation de la base à partir de `schema.sql` (script SQL du rapport) ;
- chargement de l'utilisateur connecté et protection CSRF des formulaires ;
- filtres et libellés utilisés dans les gabarits Jinja.
"""
from __future__ import annotations

import hmac
import os
import secrets
from pathlib import Path

from flask import Flask, abort, g, render_template, request, session

from . import db
from .formatage import (
    libelle_etat_vote,
    libelle_role,
    libelle_statut_evenement,
    libelle_type,
    formater_montant,
)


def _cle_secrete(instance_path: str) -> str:
    """Récupère (ou génère) une clé de session stable, stockée hors du dépôt Git."""
    chemin = Path(instance_path) / "secret_key"
    if chemin.exists():
        return chemin.read_text(encoding="utf-8").strip()
    cle = secrets.token_hex(32)
    chemin.write_text(cle, encoding="utf-8")
    return cle


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__, instance_relative_config=True)
    os.makedirs(app.instance_path, exist_ok=True)

    app.config.from_mapping(
        DATABASE=os.environ.get("DATABASE")
        or str(Path(app.instance_path) / "en-commun.sqlite3"),
        SECRET_KEY=os.environ.get("SECRET_KEY") or _cle_secrete(app.instance_path),
        MAX_CONTENT_LENGTH=1024 * 1024,  # 1 Mo par requête
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        # Facultatif : URL publique (ex. https://mon-site.fr) utilisée pour
        # construire les liens d'invitation à partager.
        BASE_URL=os.environ.get("BASE_URL", ""),
    )

    if test_config:
        app.config.update(test_config)

    db.init_app(app)
    with app.app_context():
        db.ensure_database()

    from . import auth, events

    app.register_blueprint(auth.bp)
    app.register_blueprint(events.bp)

    @app.before_request
    def charger_utilisateur_et_proteger_csrf() -> None:
        """Charge l'utilisateur connecté et vérifie le jeton CSRF des POST."""
        g.user = None
        user_id = session.get("user_id")
        if user_id is not None:
            g.user = (
                db.get_db()
                .execute(
                    "SELECT * FROM utilisateur WHERE id_utilisateur = ?",
                    (user_id,),
                )
                .fetchone()
            )
            if g.user is None:
                session.clear()

        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)

        if request.method == "POST":
            jeton_recu = request.form.get("csrf_token", "")
            jeton_attendu = session.get("csrf_token", "")
            if (
                not jeton_attendu
                or not jeton_recu
                or not hmac.compare_digest(jeton_recu, jeton_attendu)
            ):
                abort(
                    400,
                    description=(
                        "Jeton de sécurité invalide ou expiré. "
                        "Rechargez la page puis réessayez."
                    ),
                )

    app.jinja_env.globals.update(
        csrf_token=lambda: session.get("csrf_token", ""),
        libelle_type=libelle_type,
        libelle_role=libelle_role,
        libelle_statut_evenement=libelle_statut_evenement,
        libelle_etat_vote=libelle_etat_vote,
    )
    app.jinja_env.filters["montant"] = formater_montant

    @app.errorhandler(400)
    def erreur_400(erreur):
        return (
            render_template(
                "erreur.html",
                code=400,
                titre="Requête invalide",
                message=getattr(erreur, "description", None)
                or "La requête envoyée n'est pas valide.",
            ),
            400,
        )

    @app.errorhandler(403)
    def erreur_403(_erreur):
        return (
            render_template(
                "erreur.html",
                code=403,
                titre="Accès refusé",
                message="Vous n'avez pas les droits nécessaires pour effectuer cette action.",
            ),
            403,
        )

    @app.errorhandler(404)
    def erreur_404(_erreur):
        return (
            render_template(
                "erreur.html",
                code=404,
                titre="Page introuvable",
                message="La page ou la ressource demandée n'existe pas.",
            ),
            404,
        )

    return app
