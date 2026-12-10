"""Droits d'accès : quels niveaux de documents une personne peut voir.

Fonctions pures, sans LLM. Les droits viennent de l'identité connue par l'application
(utilisateurs.json), jamais de ce qui est écrit dans une question ou un document.
"""

import json
from pathlib import Path

RACINE = Path(__file__).resolve().parent
FICHIER_UTILISATEURS = RACINE / "utilisateurs.json"

# Écrit en dur plutôt que déduit de config.NIVEAUX : un nouveau niveau ajouté ailleurs
# ne doit pas ouvrir des droits sans qu'on le décide ici.
_NIVEAUX_AUTORISES = {
    "tous": ("tous",),
    "managers": ("tous", "managers"),
}


def niveaux_autorises(niveau_utilisateur) -> tuple[str, ...]:
    """Niveaux de documents visibles. Niveau inconnu, vide ou None -> () : refus par défaut."""
    if not isinstance(niveau_utilisateur, str):
        return ()
    return _NIVEAUX_AUTORISES.get(niveau_utilisateur, ())


def lister_identifiants() -> list[str]:
    """Identifiants triés, et rien d'autre : l'interface n'a pas besoin des niveaux."""
    utilisateurs = json.loads(FICHIER_UTILISATEURS.read_text(encoding="utf-8"))
    return sorted(u["identifiant"] for u in utilisateurs)


def charger_utilisateur(identifiant: str) -> dict | None:
    """Fiche de la personne lue dans utilisateurs.json, ou None si elle n'existe pas."""
    utilisateurs = json.loads(FICHIER_UTILISATEURS.read_text(encoding="utf-8"))
    for utilisateur in utilisateurs:
        if utilisateur.get("identifiant") == identifiant:
            return utilisateur
    return None
