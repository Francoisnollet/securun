"""Appel au LLM (Groq, via son API compatible OpenAI).

Seul module qui parle au LLM. La clé n'est lue qu'ici, au moment de l'appel, et n'est
jamais affichée ni recopiée dans un message.
"""

import os

from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

import config


def appeler_groq(message_systeme: str, message_utilisateur: str) -> str:
    """Texte brut renvoyé par le LLM. Toute erreur remonte : le graphe la remplace par un
    message neutre, sans son contenu."""
    # load_dotenv place les variables de .env dans l'environnement du processus ; le code
    # ne lit pas le fichier lui-même.
    load_dotenv()
    modele = ChatOpenAI(
        model=config.MODELE_LLM,
        base_url=config.URL_LLM,
        # Une clé absente lève KeyError('GROQ_API_KEY') : le nom, jamais une valeur.
        api_key=os.environ["GROQ_API_KEY"],
        # Température 0 : la réponse la plus probable, sans variation créative.
        temperature=0,
        timeout=config.LLM_DELAI_SECONDES,
        max_tokens=config.LLM_MAX_TOKENS,
        # Pas de nouvel essai automatique : sinon le délai réel serait multiplié.
        max_retries=0,
    )
    reponse = modele.invoke([("system", message_systeme), ("human", message_utilisateur)])
    return reponse.content
