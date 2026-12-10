"""Limite de débit par personne, en mémoire.

Elle freine l'extraction des documents question après question et les abus de coût
du LLM. L'horloge est passée en paramètre : les tests simulent le temps sans attendre.
"""

import threading
from collections import defaultdict, deque

import config

FENETRE_SECONDES = 60


class LimiteDebit:
    def __init__(self):
        # Pour chaque identifiant, les instants des questions acceptées dans la fenêtre.
        self._instants: dict[str, deque] = defaultdict(deque)
        # Streamlit traite chaque session dans un fil séparé : sans verrou, deux questions
        # simultanées pourraient lire le même compte et passer toutes les deux la limite.
        self._verrou = threading.Lock()

    def autoriser(self, identifiant: str, maintenant: float) -> bool:
        """Vrai si la personne a posé moins de QUESTIONS_PAR_MINUTE questions en 60 s."""
        with self._verrou:
            instants = self._instants[identifiant]
            # On oublie les questions sorties de la fenêtre glissante de 60 secondes.
            while instants and maintenant - instants[0] >= FENETRE_SECONDES:
                instants.popleft()
            if len(instants) >= config.QUESTIONS_PAR_MINUTE:
                # Une question refusée n'est pas comptée : insister ne prolonge pas l'attente.
                return False
            instants.append(maintenant)
            return True
