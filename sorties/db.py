"""Accès à la base SQLite et commandes Flask associées."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import click
from flask import current_app, g
from flask.cli import with_appcontext

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def get_db() -> sqlite3.Connection:
    """Retourne la connexion SQLite de la requête courante (clés étrangères actives)."""
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        # En SQLite, les clés étrangères (et donc les suppressions en cascade)
        # doivent être activées à chaque nouvelle connexion.
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_exception=None) -> None:
    base = g.pop("db", None)
    if base is not None:
        base.close()


def ensure_database() -> None:
    """Crée la base et exécute `schema.sql` si la table `utilisateur` n'existe pas."""
    chemin = Path(current_app.config["DATABASE"])
    chemin.parent.mkdir(parents=True, exist_ok=True)
    connexion = sqlite3.connect(chemin)
    try:
        existe = connexion.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'utilisateur'"
        ).fetchone()
        if existe is None:
            connexion.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
            connexion.commit()
    finally:
        connexion.close()


@click.command("init-db")
@with_appcontext
def commande_init_db() -> None:
    """Initialise la base de données (sans effet si elle existe déjà)."""
    ensure_database()
    click.echo(f"Base de données prête : {current_app.config['DATABASE']}")


@click.command("seed-demo")
@with_appcontext
def commande_seed_demo() -> None:
    """Insère un jeu de démonstration (comptes, événements, propositions, votes)."""
    from .demo import creer_donnees_demo

    resume = creer_donnees_demo()
    click.echo(resume)


def init_app(app) -> None:
    app.teardown_appcontext(close_db)
    app.cli.add_command(commande_init_db)
    app.cli.add_command(commande_seed_demo)
