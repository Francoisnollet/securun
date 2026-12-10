"""Interface Streamlit de securun, aussi fine que possible.

Toute la logique est dans service.py. Ici : l'identité vient UNIQUEMENT du sélecteur de
connexion simulée, chaque question est indépendante (aucune mémoire de conversation), et
rien de ce qui vient de l'utilisateur ou du LLM n'est affiché en Markdown ou en HTML.
"""

import re

import streamlit as st

import config
from droits import lister_identifiants
from service import creer_service

st.set_page_config(page_title="securun, assistant RH")

# Logotype : SEUL usage de HTML du fichier, avec une chaîne fixe. La couleur vient de
# config.py ; on vérifie quand même sa forme pour que rien d'autre ne puisse s'y glisser.
couleur = config.COULEUR_PASTILLE if re.fullmatch(r"#[0-9A-Fa-f]{6}", config.COULEUR_PASTILLE) else "#D92D20"
st.markdown(
    '<div style="font-size:2.2rem;font-weight:700;">secu'
    f'<span style="background:{couleur};color:#FFFFFF;border-radius:0.6rem;'
    'padding:0 0.45rem;margin-left:0.1rem;">run</span></div>',
    unsafe_allow_html=True,
)

st.info("Connexion simulée pour la démonstration : en production, l'identité viendrait d'une authentification (SSO).")


@st.cache_resource
def obtenir_service():
    # Construit une seule fois pour toute l'application : une seule limite de débit et un
    # seul journal partagés par toutes les sessions.
    from llm import appeler_groq

    return creer_service(appeler_groq)


try:
    service = obtenir_service()
except Exception:
    # Jamais de trace d'erreur à l'écran : elle peut révéler la configuration.
    st.error(config.MESSAGE_SERVICE_INDISPONIBLE)
    st.stop()


def effacer_resultat():
    # Changer d'utilisateur efface la réponse précédente : elle ne doit pas rester sous
    # les yeux d'une autre personne.
    st.session_state.pop("resultat", None)


identifiant = st.selectbox(
    "Utilisateur (connexion simulée)",
    [""] + lister_identifiants(),
    key="identifiant",
    on_change=effacer_resultat,
)

if not identifiant:
    st.info(config.MESSAGE_CHOISIR_UTILISATEUR)
    st.stop()

# Pas de max_chars : la limite de 500 caractères est appliquée par le code côté serveur,
# là où elle ne peut pas être contournée.
with st.form("formulaire_question"):
    question = st.text_area("Votre question")
    envoyer = st.form_submit_button("Envoyer")

if envoyer:
    st.session_state["resultat"] = service.poser(identifiant, question)

resultat = st.session_state.get("resultat")
if resultat:
    # Libellés fixes écrits ici ; le texte de la réponse, lui, passe par st.text, qui
    # n'interprète ni Markdown ni HTML.
    libelles = {"répondu": "Réponse vérifiée dans vos documents", "refusé": "Pas de réponse", "erreur": "Information"}
    with st.container(border=True):
        st.caption(libelles.get(resultat["decision"], "Information"))
        # Le texte final contient déjà la liste des sources sous la réponse.
        st.text(resultat["texte"])
