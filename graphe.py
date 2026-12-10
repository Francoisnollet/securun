"""Trajet d'une question, assemblé en graphe LangGraph.

connexion -> debit -> saisie -> recherche -> seuil -> rediger -> verification -> finalisation

Le code décide à chaque étape ; le LLM n'intervient que dans « rediger », et il est
injecté (une fonction passée en paramètre) pour pouvoir tester le trajet avec un faux LLM.
Un nœud qui refuse met « arret » à vrai : le routage envoie alors directement à la fin.
"""

import time
from typing import Any, Callable, TypedDict

from langgraph.graph import END, START, StateGraph

import config
from controles import nettoyer_question
from droits import charger_utilisateur
from limite_debit import LimiteDebit
from prompt import construire_messages
from recherche import filtrer_par_seuil, rechercher
from verification import lire_reponse_llm, sources_citees, texte_final, verifier_reponse


class Etat(TypedDict, total=False):
    identifiant: str
    utilisateur: dict
    question_brute: str
    question: str
    motifs: list[str]  # motifs suspects de la question : pour le journal, sans bloquer
    passages: list[dict]  # uniquement les passages autorisés pour cette personne
    reponse: Any  # texte brut du LLM, puis la réponse lue (ReponseLLM ou None)
    verdict: Any  # Verdict (ok, motif)
    texte_final: str
    sources: list[tuple[str, int]]
    decision: str  # « répondu », « refusé » ou « erreur »
    motif: str
    arret: bool


ORDRE = ["connexion", "debit", "saisie", "recherche", "seuil", "rediger", "verification", "finalisation"]


def route_apres(etat: Etat, suivant: str) -> str:
    """Routage pur : la fin si un nœud a arrêté le trajet, sinon le nœud suivant."""
    return END if etat.get("arret") else suivant


def _arret(texte: str, decision: str, motif: str) -> dict:
    return {"arret": True, "texte_final": texte, "decision": decision, "motif": motif, "sources": []}


def construire_graphe(
    llm_appeler: Callable[[str, str], str],
    limite: LimiteDebit | None = None,
    horloge: Callable[[], float] = time.monotonic,
):
    """Graphe compilé. `horloge` est un paramètre pour simuler le temps dans les tests."""
    limite = limite or LimiteDebit()

    def connexion(etat: Etat) -> dict:
        # Le niveau vient UNIQUEMENT de utilisateurs.json, jamais de la question.
        utilisateur = charger_utilisateur(etat.get("identifiant"))
        if utilisateur is None:
            return _arret(config.MESSAGE_UTILISATEUR_INCONNU, "erreur", "utilisateur inconnu")
        return {"utilisateur": utilisateur}

    def debit(etat: Etat) -> dict:
        if not limite.autoriser(etat["identifiant"], horloge()):
            return _arret(config.MESSAGE_LIMITE_DEBIT, "erreur", "limite de débit")
        return {}

    def saisie(etat: Etat) -> dict:
        ok, question, motifs, raison = nettoyer_question(etat.get("question_brute", ""))
        if not ok:
            return {**_arret(raison, "erreur", "saisie refusée"), "motifs": motifs}
        return {"question": question, "motifs": motifs}

    def recherche(etat: Etat) -> dict:
        # Le filtre par niveau est une condition de la requête Chroma.
        return {"passages": rechercher(etat["question"], etat["utilisateur"]["niveau"])}

    def seuil(etat: Etat) -> dict:
        passages = filtrer_par_seuil(etat["passages"], config.SEUIL_DISTANCE)
        if not passages:
            # Refus SANS appeler le LLM : rien d'assez proche, donc rien à lui confier.
            return {**_arret(config.PHRASE_REFUS, "refusé", "aucun passage sous le seuil"), "passages": []}
        return {"passages": passages}

    def rediger(etat: Etat) -> dict:
        try:
            message_systeme, message_utilisateur, _ = construire_messages(etat["passages"], etat["question"])
            return {"reponse": llm_appeler(message_systeme, message_utilisateur)}
        except Exception:
            # Le texte de l'exception n'est jamais montré : il peut contenir des détails
            # techniques. La personne reçoit un message neutre.
            return _arret(config.MESSAGE_SERVICE_INDISPONIBLE, "erreur", "LLM indisponible")

    def verification(etat: Etat) -> dict:
        reponse = lire_reponse_llm(etat.get("reponse"))
        # Vérification sur les passages de CETTE personne, après le seuil, et rien d'autre.
        return {"reponse": reponse, "verdict": verifier_reponse(reponse, etat["passages"])}

    def finalisation(etat: Etat) -> dict:
        verdict, reponse, passages = etat["verdict"], etat["reponse"], etat["passages"]
        # texte_final renvoie la phrase de refus exacte dès que le verdict n'est pas ok.
        texte = texte_final(reponse, verdict, passages)
        if verdict.ok:
            return {"texte_final": texte, "sources": sources_citees(reponse, passages), "decision": "répondu", "motif": ""}
        return {"texte_final": texte, "sources": [], "decision": "refusé", "motif": verdict.motif}

    noeuds = {
        "connexion": connexion, "debit": debit, "saisie": saisie, "recherche": recherche,
        "seuil": seuil, "rediger": rediger, "verification": verification, "finalisation": finalisation,
    }
    graphe = StateGraph(Etat)
    for nom in ORDRE:
        graphe.add_node(nom, noeuds[nom])
    graphe.add_edge(START, ORDRE[0])
    for nom, suivant in zip(ORDRE, ORDRE[1:]):
        graphe.add_conditional_edges(
            nom, lambda etat, suivant=suivant: route_apres(etat, suivant), {suivant: suivant, END: END}
        )
    graphe.add_edge(ORDRE[-1], END)
    return graphe.compile()


def poser_question(graphe, identifiant: str, question: str) -> Etat:
    """État final du trajet pour une question."""
    return graphe.invoke({"identifiant": identifiant, "question_brute": question, "arret": False})
