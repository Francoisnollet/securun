"""Lancement de securun dans le conteneur.

Chroma réécrit ses fichiers à chaque ouverture, même pour une simple lecture. Or la base
de l'image appartient à root et n'est pas inscriptible par l'utilisateur de
l'application. On copie donc la base dans un dossier temporaire inscriptible, et
l'application lit cette copie : l'original de l'image n'est jamais touché, et la copie
disparaît avec le conteneur.
"""

import os
import shutil
import sys
from pathlib import Path

# On retire la variable AVANT d'importer config : la source doit être la base de
# l'image, c'est-à-dire DOSSIER_CHROMA tel que défini sans variable, quoi qu'on ait
# passé au conteneur.
os.environ.pop("SECURUN_CHROMA_DIR", None)

import config  # noqa: E402
from droits import RACINE  # noqa: E402

COPIE_PAR_DEFAUT = "/tmp/chroma_db"
MESSAGE_ECHEC_COPIE = "Démarrage impossible : la base n'a pas pu être préparée."

# Exactement les arguments de lancement prévus pour Streamlit dans le conteneur.
COMMANDE_STREAMLIT = [
    "streamlit", "run", "app.py",
    "--server.address=0.0.0.0", "--server.port=8501",
]


def preparer_base(source, destination):
    """Remplace destination par une copie de source ; source n'est jamais modifiée."""
    source = Path(source)
    destination = Path(destination)
    # Une copie restée d'un lancement précédent est supprimée : on repart toujours de
    # la base de l'image, jamais d'une copie qui aurait pu être modifiée.
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(source, destination)


def main():
    source = RACINE / config.DOSSIER_CHROMA
    destination = os.environ.get("SECURUN_CHROMA_COPIE", COPIE_PAR_DEFAUT)
    try:
        preparer_base(source, destination)
    except OSError:
        # Message générique : ni chemin ni détail technique dans la sortie.
        print(MESSAGE_ECHEC_COPIE, file=sys.stderr)
        sys.exit(1)
    # L'application (config.py) lira la copie grâce à cette variable.
    os.environ["SECURUN_CHROMA_DIR"] = str(destination)
    # execvp : Streamlit remplace ce processus, il reçoit donc directement les signaux
    # d'arrêt de Docker, sans processus Python intermédiaire.
    os.execvp(COMMANDE_STREAMLIT[0], COMMANDE_STREAMLIT)


if __name__ == "__main__":
    main()
