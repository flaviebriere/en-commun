"""Petites fonctions d'affichage (libellés et montants) partagées par les vues."""
from __future__ import annotations

from decimal import Decimal


def libelle_type(type_proposition: str) -> str:
    return {
        "ACTIVITE": "Activité",
        "DATE": "Date",
        "BUDGET": "Budget",
    }.get(type_proposition, type_proposition)


def libelle_role(role: str) -> str:
    return {
        "ORGANISATEUR": "Organisateur",
        "PARTICIPANT": "Participant",
    }.get(role, role)


def libelle_statut_evenement(statut: str) -> str:
    return {
        "EN_PREPARATION": "En préparation",
        "CONFIRME": "Confirmé",
    }.get(statut, statut)


def libelle_etat_vote(etat: str) -> str:
    return {
        "COMPLET": "Vote complet",
        "VIDE": "Vote en attente",
    }.get(etat, etat)


def formater_montant(montant_centimes: int | None, devise: str | None = None) -> str:
    """Formate un montant stocké en centimes : 2000 + EUR -> « 20,00 € »."""
    if montant_centimes is None:
        return "—"
    montant = (Decimal(int(montant_centimes)) / Decimal(100)).quantize(Decimal("0.01"))
    texte = f"{montant:.2f}".replace(".", ",")
    code = (devise or "").upper()
    if code == "EUR":
        return f"{texte} €"
    return f"{texte} {code}".strip()
