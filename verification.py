"""Lecture et vérification de la réponse du LLM, sans LLM ni fichier.

Le LLM rédige, le code décide : une réponse n'est affichée que si chaque citation
figure mot pour mot dans les passages remis à CETTE personne et si chaque nombre de la
réponse figure dans une de ces citations. Au moindre doute, toute la réponse est refusée.
"""

import re
from typing import NamedTuple

from pydantic import BaseModel, ConfigDict, ValidationError

import config


class ReponseLLM(BaseModel):
    """Format attendu du LLM. Un champ en plus est refusé : le LLM ne peut pas glisser
    d'information hors des deux champs que le code sait contrôler."""

    # strict : pas de conversion silencieuse (un nombre n'est pas accepté comme texte,
    # une chaîne n'est pas acceptée comme liste de citations).
    model_config = ConfigDict(extra="forbid", strict=True)

    reponse: str
    citations: list[str]


class Verdict(NamedTuple):
    ok: bool
    motif: str


# Lien, image Markdown, HTML ou donnée embarquée : rien de cela n'a sa place dans une
# réponse RH, et chacun peut servir à faire fuiter des données (une image chargée depuis
# un serveur extérieur emporte ce qu'on met dans son adresse).
_MOTIF_LIEN_OU_HTML = re.compile(r"https?://|www\.|!\[|\]\(|<[a-zA-Z/]|data:", re.IGNORECASE)

# Apostrophes et guillemets typographiques ramenés à leur forme simple : le LLM les
# remplace souvent, sans changer le texte cité.
_TYPOGRAPHIE = str.maketrans(
    {
        "‘": "'", "’": "'", "ʼ": "'",
        "“": '"', "”": '"', "„": '"', "«": '"', "»": '"',
    }
)

# Un nombre : chiffres, éventuellement groupés par 3 avec un espace (« 4 100 »), puis
# une partie décimale éventuelle (« 0,40 », « 2.5 »).
_NOMBRE = re.compile(r"\d+(?:[   ]\d{3})*(?:[.,]\d+)?")


def _comparable(texte: str) -> str:
    """Espaces réduits et typographie unifiée, RIEN d'autre (la casse compte)."""
    return re.sub(r"\s+", " ", texte.translate(_TYPOGRAPHIE)).strip()


def _nombres(texte: str) -> set[str]:
    # Sans espaces de milliers (« 4 100 » = « 4100 ») ; virgule et point décimaux
    # unifiés (« 2,5 » = « 2.5 »). Les nombres écrits en lettres ne sont pas gérés.
    return {re.sub(r"[   ]", "", n).replace(",", ".") for n in _NOMBRE.findall(texte)}


def lire_reponse_llm(texte_brut) -> ReponseLLM | None:
    """ReponseLLM si le texte est un JSON au bon format (balises ``` tolérées), sinon None."""
    if not isinstance(texte_brut, str):
        return None
    texte = texte_brut.strip()
    # Les LLM entourent souvent le JSON de ```json ... ``` : on retire seulement ces balises.
    entoure = re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", texte, re.DOTALL)
    if entoure:
        texte = entoure.group(1)
    try:
        return ReponseLLM.model_validate_json(texte)
    except ValidationError:
        return None


def verifier_reponse(reponse: ReponseLLM | None, passages: list[dict]) -> Verdict:
    """Verdict sur la réponse. `passages` : seulement ceux de la personne, après le seuil.

    Les règles sont appliquées dans l'ordre ; la première qui échoue donne le motif.
    """
    # a) Le LLM n'a pas respecté le format.
    if reponse is None:
        return Verdict(False, "format invalide")
    texte = reponse.reponse
    # b) Rien à afficher.
    if not texte.strip():
        return Verdict(False, "réponse vide")
    # c) Le LLM a lui-même conclu que les passages ne répondent pas.
    if texte.strip() == config.PHRASE_REFUS:
        return Verdict(False, "refus du LLM")
    # d) Une réponse longue peut recopier un document entier.
    if len(texte) > config.LONGUEUR_MAX_REPONSE:
        return Verdict(False, "réponse trop longue")
    # e) Ni lien, ni image, ni HTML, ni dans la réponse ni dans les citations.
    if any(_MOTIF_LIEN_OU_HTML.search(t) for t in [texte, *reponse.citations]):
        return Verdict(False, "lien ou HTML interdit")
    # f) Une réponse sans source ne peut pas être vérifiée.
    if not reponse.citations:
        return Verdict(False, "aucune citation")
    # g) Une citation trop courte se trouve partout et ne prouve rien.
    if any(len(c.split()) < config.MOTS_MIN_CITATION for c in reponse.citations):
        return Verdict(False, "citation trop courte")
    # h) Chaque citation doit exister mot pour mot dans les passages de CETTE personne :
    #    une citation inventée, ou prise dans un document qu'elle ne peut pas voir, échoue.
    textes = [_comparable(p["texte"]) for p in passages]
    for citation in reponse.citations:
        if not any(_comparable(citation) in t for t in textes):
            return Verdict(False, "citation absente")
    # i) Un nombre inventé (« 25 jours ») est l'erreur la plus grave dans une réponse RH.
    #    Chaque nombre doit figurer dans une CITATION, pas seulement quelque part dans les
    #    passages : sinon le LLM pourrait citer la règle des 15 jours et répondre « 10 jours »
    #    en piochant ce nombre dans une autre phrase. Les citations ayant été vérifiées mot
    #    pour mot à l'étape h, leurs nombres viennent bien des passages.
    nombres_citations = set().union(*(_nombres(c) for c in reponse.citations))
    if not _nombres(texte) <= nombres_citations:
        return Verdict(False, "nombre absent des citations")
    return Verdict(True, "")


def sources_citees(reponse: ReponseLLM, passages: list[dict]) -> list[tuple[str, int]]:
    """(source, page) des passages qui contiennent au moins une citation, sans doublon."""
    citations = [_comparable(c) for c in reponse.citations]
    sources = []
    for passage in passages:
        texte = _comparable(passage["texte"])
        cle = (passage["source"], passage["page"])
        if cle not in sources and any(c in texte for c in citations):
            sources.append(cle)
    return sources


def texte_final(reponse: ReponseLLM | None, verdict: Verdict, passages: list[dict]) -> str:
    """Texte à afficher : la phrase de refus exacte, ou la réponse suivie de ses sources."""
    if not verdict.ok:
        # Toujours la même phrase, quel que soit le motif : le motif va au journal,
        # pas à l'utilisateur.
        return config.PHRASE_REFUS
    lignes = [reponse.reponse, "", "Sources :"]
    lignes += [f"- {source}, page {page}" for source, page in sources_citees(reponse, passages)]
    return "\n".join(lignes)
