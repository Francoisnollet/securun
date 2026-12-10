"""Vérifie l'environnement de securun.

Pour les deux secrets (GROQ_API_KEY, AUDIT_SECRET), le script dit seulement s'ils sont
renseignés ou absents : jamais leur valeur, jamais leur longueur, pour qu'aucune partie
d'un secret ne puisse apparaître à l'écran.
"""

import os
import sys
from importlib import metadata

from dotenv import load_dotenv

import config

SECRETS = ["GROQ_API_KEY", "AUDIT_SECRET"]

# Les 9 bibliothèques de la pile technique (noms de distribution pip).
BIBLIOTHEQUES = [
    "python-dotenv",
    "langgraph",
    "langchain-openai",
    "pydantic",
    "chromadb",
    "sentence-transformers",
    "reportlab",
    "pypdf",
    "streamlit",
]


def verifier_venv() -> bool:
    # Dans un venv, sys.prefix pointe vers le venv et diffère du Python de base :
    # on évite ainsi de tester par erreur le Python système.
    print(f"Python {sys.version.split()[0]} ({sys.executable})")
    dans_venv = sys.prefix != sys.base_prefix and sys.prefix.rstrip("\\/").endswith(".venv")
    print(f"Dans .venv : {'oui' if dans_venv else 'NON'}")
    return dans_venv


def verifier_bibliotheques() -> bool:
    ok = True
    for nom in BIBLIOTHEQUES:
        try:
            print(f"  {nom} {metadata.version(nom)}")
        except metadata.PackageNotFoundError:
            print(f"  {nom} : ABSENTE")
            ok = False
    return ok


def verifier_embedding() -> bool:
    # Import tardif : si la bibliothèque manque, l'erreur est déjà signalée plus haut.
    try:
        from sentence_transformers import SentenceTransformer

        modele = SentenceTransformer(config.MODELE_EMBEDDING)
        vecteur = modele.encode(["Combien de jours de congés ai-je par an ?"])
        print(f"Embedding {config.MODELE_EMBEDDING} : forme {vecteur.shape}")
        return True
    except Exception as erreur:
        print(f"Embedding : ÉCHEC ({type(erreur).__name__}: {erreur})")
        return False


def afficher_secrets() -> None:
    # load_dotenv place les variables de .env dans l'environnement ; on ne regarde que
    # leur présence.
    load_dotenv()
    for nom in SECRETS:
        print(f"{nom} : {'renseignée' if os.environ.get(nom) else 'absente'}")


def main() -> int:
    resultats = [verifier_venv()]
    print("Bibliothèques :")
    resultats.append(verifier_bibliotheques())
    resultats.append(verifier_embedding())
    afficher_secrets()
    if all(resultats):
        print("Environnement OK")
        return 0
    print("Environnement INCOMPLET")
    return 1


if __name__ == "__main__":
    # La console Windows n'est pas en UTF-8 par défaut : sans cela les accents sont illisibles.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
