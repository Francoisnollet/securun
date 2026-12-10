"""Couche service entre l'interface et le graphe : pannes, journal, réponse minimale.

L'interface ne reçoit que {decision, texte, sources} : jamais le motif, les distances
ni les passages, qui restent dans le journal ou dans le graphe.
"""

import os
import sys
import time

from dotenv import load_dotenv

import config
from audit import creer_evenement, journaliser
from graphe import construire_graphe, poser_question
from recherche import ErreurNiveauInterdit


class Service:
    def __init__(self, graphe, fichier_audit, cle_audit):
        self._graphe = graphe
        self._fichier_audit = fichier_audit
        self._cle_audit = cle_audit

    def poser(self, identifiant, question) -> dict:
        try:
            etat = poser_question(self._graphe, identifiant, question)
            decision = etat.get("decision", "erreur")
            texte = etat.get("texte_final", config.MESSAGE_SERVICE_INDISPONIBLE)
            sources = [f"{source}, page {page}" for source, page in etat.get("sources", [])]
            motif = etat.get("motif", "")
            niveau = (etat.get("utilisateur") or {}).get("niveau")
            motifs_suspects = etat.get("motifs", [])
            nb_passages = len(etat.get("passages", []))
        except Exception as erreur:
            # Panne de Chroma, erreur de sécurité de la recherche, etc. : la personne reçoit
            # un message neutre. Le journal garde au plus le NOM de l'exception, jamais son
            # message, qui peut contenir des détails techniques ou des données.
            decision, texte, sources = "erreur", config.MESSAGE_SERVICE_INDISPONIBLE, []
            if isinstance(erreur, ErreurNiveauInterdit):
                # La base a renvoyé un passage interdit malgré le filtre : ce n'est pas une
                # panne, c'est une alerte à examiner en priorité.
                motif = "alerte sécurité"
            else:
                motif = f"incident technique ({type(erreur).__name__})"
            niveau, motifs_suspects, nb_passages = None, [], 0

        try:
            journaliser(
                creer_evenement(
                    identifiant, niveau, question, decision, motif, sources, motifs_suspects, nb_passages,
                    self._cle_audit,
                ),
                self._fichier_audit,
            )
        except Exception:
            # Décision prise : la démonstration n'est pas bloquée si le journal est
            # inaccessible. Avertissement sans détail (pas de chemin, pas de message).
            print("Avertissement : écriture du journal d'audit impossible.", file=sys.stderr)

        # Pas de motif : savoir POURQUOI on refuse aiderait à contourner les contrôles.
        return {"decision": decision, "texte": texte, "sources": sources}


def creer_service(
    llm_appeler, limite=None, horloge=None, fichier_audit=config.FICHIER_AUDIT, cle_audit=None,
) -> Service:
    """Un seul graphe, donc une seule limite de débit pour tous les utilisateurs du service.

    Sans clé d'audit valable, le service refuse de démarrer : un journal dont l'empreinte
    serait calculée sans secret permettrait de retrouver les questions.
    """
    if cle_audit is None:
        # load_dotenv place les variables de .env dans l'environnement du processus.
        load_dotenv()
        cle_audit = os.environ.get("AUDIT_SECRET")
    if not cle_audit or len(cle_audit) < config.AUDIT_CLE_LONGUEUR_MIN:
        # Le message ne donne que le NOM de la variable : ni valeur, ni longueur.
        raise ValueError("Variable AUDIT_SECRET absente ou trop courte.")
    graphe = construire_graphe(llm_appeler, limite=limite, horloge=horloge or time.monotonic)
    return Service(graphe, fichier_audit, cle_audit)
