"""Journal d'audit : une ligne JSON par question.

On garde de quoi enquêter (qui, quand, quelle décision, quelles sources) sans garder ce
qui est sensible : jamais le texte de la question, jamais la réponse, jamais un passage.
La question est représentée par son empreinte : on peut reconnaître deux questions
identiques sans pouvoir relire leur contenu. L'empreinte est calculée avec une clé
secrète (HMAC) : sans la clé, impossible de retrouver une question en essayant des
questions probables. La clé n'est jamais écrite dans le journal.
"""

import hashlib
import hmac
import json
import threading
from datetime import datetime, timezone
from pathlib import Path

import config

RACINE = Path(__file__).resolve().parent
LONGUEUR_MAX_IDENTIFIANT = 50

# Seuls ces champs peuvent être écrits : un champ ajouté par erreur (comme le texte de la
# question) est ignoré au lieu de finir dans le journal.
CHAMPS = (
    "horodatage", "identifiant", "niveau", "empreinte", "longueur_question",
    "decision", "motif", "sources", "motifs_suspects", "nb_passages",
)

# Plusieurs sessions Streamlit écrivent en même temps : le verrou évite que deux lignes
# se mélangent dans le fichier.
_verrou = threading.Lock()


def empreinte(question: str, cle: str) -> str:
    """HMAC-SHA256 de la question brute avec la clé secrète, 16 caractères hexadécimaux."""
    return hmac.new(cle.encode("utf-8"), (question or "").encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def creer_evenement(
    identifiant, niveau, question_brute: str, decision: str, motif: str,
    sources: list[str], motifs_suspects: list[str], nb_passages: int, cle: str,
) -> dict:
    """Événement prêt à journaliser. La question n'y entre que sous forme d'empreinte ;
    la clé sert au calcul et n'est pas recopiée dans l'événement."""
    return {
        "horodatage": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        # Tronqué : un identifiant démesuré ne doit pas gonfler le journal.
        "identifiant": str(identifiant)[:LONGUEUR_MAX_IDENTIFIANT],
        "niveau": niveau,
        "empreinte": empreinte(question_brute, cle),
        "longueur_question": len(question_brute or ""),
        "decision": decision,
        "motif": motif,
        "sources": list(sources),
        "motifs_suspects": list(motifs_suspects),
        "nb_passages": nb_passages,
    }


def journaliser(evenement: dict, fichier=config.FICHIER_AUDIT) -> None:
    """Ajoute UNE ligne JSON en fin de fichier. Une erreur d'écriture remonte à l'appelant."""
    chemin = Path(fichier)
    if not chemin.is_absolute():
        chemin = RACINE / chemin
    ligne = json.dumps({c: evenement.get(c) for c in CHAMPS}, ensure_ascii=False)
    # json.dumps écrit déjà \n, \r et les autres caractères de contrôle sous forme échappée.
    # U+0085, U+2028 et U+2029 restent tels quels alors que certains lecteurs les prennent
    # pour des fins de ligne : on les échappe aussi, une ligne = un événement, toujours.
    for separateur in ("\u0085", " ", " "):
        ligne = ligne.replace(separateur, f"\\u{ord(separateur):04x}")
    with _verrou:
        with open(chemin, "a", encoding="utf-8", newline="\n") as f:
            f.write(ligne + "\n")
