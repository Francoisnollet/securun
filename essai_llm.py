"""Une seule vraie question au vrai LLM, à lancer à la main pour vérifier le trajet complet.

Prérequis : GROQ_API_KEY renseignée dans .env (clé de test). Le script n'affiche jamais
la clé : seulement la décision, le motif, le texte final et les sources.
"""

import sys

from graphe import construire_graphe, poser_question
from llm import appeler_groq


def main() -> int:
    etat = poser_question(construire_graphe(appeler_groq), "karim", "Combien de jours de congés payés ai-je par an ?")
    print(f"Décision : {etat.get('decision')}")
    print(f"Motif : {etat.get('motif') or '(aucun)'}")
    print(f"Texte final :\n{etat.get('texte_final')}")
    print(f"Sources : {etat.get('sources')}")
    return 0


if __name__ == "__main__":
    # La console Windows n'est pas en UTF-8 par défaut : sans cela les accents sont illisibles.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
