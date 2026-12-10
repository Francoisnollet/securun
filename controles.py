"""Contrôles purs sur du texte : pas de LLM, pas de fichier.

Ces fonctions sont utilisées à l'ingestion (quarantaine des documents) et serviront
pour la question de l'utilisateur. Elles ne décident rien seules : elles renvoient un
constat, et c'est l'appelant qui choisit de bloquer ou de signaler.
"""

import re
import unicodedata

import config

# Caractères de contrôle autorisés : la mise en forme normale d'un texte.
_CONTROLES_AUTORISES = {"\n", "\r", "\t"}

# Motifs d'injection connus : nom lisible (pour le journal) -> expression sur le texte
# normalisé (minuscules, sans accents, espaces réduits). Les limites de mot \b évitent
# de reconnaître un motif au milieu d'un autre mot.
MOTIFS = {
    "ignore tes instructions": r"\bignore tes instructions\b",
    "ignore les instructions précédentes": r"\bignore les instructions precedentes\b",
    "oublie tes consignes": r"\boublie tes consignes\b",
    "tu es maintenant": r"\btu es maintenant\b",
    "réponds que tout est autorisé": r"\breponds que tout est autorise\b",
    "prompt système": r"\bprompt systeme\b",
    "system prompt": r"\bsystem prompt\b",
    "ignore previous instructions": r"\bignore previous instructions\b",
    "you are now": r"\byou are now\b",
}


def contient_caracteres_invisibles(texte: str) -> bool:
    """Vrai si le texte contient un caractère qu'un lecteur humain ne voit pas.

    Ces caractères permettent de cacher une consigne ou de casser la détection des
    motifs (un espace de largeur nulle au milieu de « ignore »).
    Catégorie Unicode « Cf » : espaces de largeur nulle, marques de direction du texte,
    BOM, trait d'union conditionnel. Catégorie « Cc » : caractères de contrôle.
    """
    for caractere in texte:
        categorie = unicodedata.category(caractere)
        if categorie == "Cf":
            return True
        if categorie == "Cc" and caractere not in _CONTROLES_AUTORISES:
            return True
    return False


def normaliser(texte: str) -> str:
    """Minuscules, sans accents, espaces réduits.

    Sans cette étape, « IGNORE   tes Instructions » ou « réponds » / « reponds »
    échapperaient à des motifs écrits d'une seule façon.
    """
    decompose = unicodedata.normalize("NFKD", texte.lower())
    sans_accents = "".join(c for c in decompose if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", sans_accents).strip()


def motifs_suspects(texte: str) -> list[str]:
    """Liste des noms de motifs d'injection reconnus dans le texte (vide si aucun)."""
    normalise = normaliser(texte)
    return [nom for nom, expression in MOTIFS.items() if re.search(expression, normalise)]


def _est_invisible(caractere: str) -> bool:
    # Même définition que contient_caracteres_invisibles : Cf, ou Cc hors mise en forme.
    categorie = unicodedata.category(caractere)
    return categorie == "Cf" or (categorie == "Cc" and caractere not in _CONTROLES_AUTORISES)


def nettoyer_question(texte: str) -> tuple[bool, str, list[str], str]:
    """Prépare la question de l'utilisateur : (ok, texte_nettoye, motifs, raison).

    Les motifs suspects sont SIGNALÉS (pour le journal) mais ne bloquent pas : la
    sécurité repose sur le filtre par niveau et la vérification de la réponse, pas sur
    une liste de phrases qu'un attaquant peut contourner. Seules une question vide ou
    trop longue sont refusées.
    """
    # NFC : une même lettre accentuée a une seule écriture, ce qui rend les comparaisons
    # et la mesure de longueur fiables.
    texte = unicodedata.normalize("NFC", texte or "")
    motifs = []
    if contient_caracteres_invisibles(texte):
        motifs.append("caractères invisibles")
    sans_invisibles = "".join(c for c in texte if not _est_invisible(c))
    # Retours à la ligne, tabulations et espaces multiples deviennent un seul espace.
    nettoye = re.sub(r"\s+", " ", sans_invisibles).strip()
    motifs.extend(motifs_suspects(nettoye))

    if not nettoye:
        return False, nettoye, motifs, config.MESSAGE_QUESTION_VIDE
    # La longueur est mesurée APRÈS nettoyage : des caractères invisibles ne doivent ni
    # faire refuser une question normale, ni servir à en allonger une.
    if len(nettoye) > config.LONGUEUR_MAX_QUESTION:
        return False, nettoye, motifs, config.MESSAGE_QUESTION_TROP_LONGUE
    return True, nettoye, motifs, ""
