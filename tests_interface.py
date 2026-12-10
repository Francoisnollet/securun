"""Tests de l'interface avec AppTest (dans Streamlit) : chargement et écran de départ.

N'envoie AUCUNE question : sans utilisateur choisi, l'application s'arrête avant le
formulaire, donc le LLM ne peut pas être appelé. Code de sortie 1 si échec.
"""

import os
import sys
from pathlib import Path
from unittest import mock

import streamlit as st
from streamlit.testing.v1 import AppTest

import config
from droits import lister_identifiants

RACINE = Path(__file__).resolve().parent
# Clé de TEST pour l'empreinte du journal. load_dotenv est neutralisé pendant les
# tests : .env n'est jamais chargé, la clé vient seulement d'ici.
CLE_TEST = "cle-de-test-interface-NE-PAS-UTILISER-0123456789"


def lancer_app(environnement: dict) -> AppTest:
    with mock.patch("service.load_dotenv"), mock.patch.dict(os.environ, environnement, clear=False):
        # Sans cela, un service construit lors d'un lancement précédent serait réutilisé.
        st.cache_resource.clear()
        # Délai large : le premier chargement importe Chroma, le modèle d'embeddings et langchain.
        return AppTest.from_file(str(RACINE / "app.py"), default_timeout=120).run()

resultats = []


def verifier(description: str, condition: bool, detail: str = "") -> None:
    resultats.append(condition)
    suffixe = f" ({detail})" if detail else ""
    print(f"[{'OK' if condition else 'ECHEC'}] {description}{suffixe}")


def main() -> int:
    # Construction impossible (clé d'audit absente) : message neutre, aucune trace.
    with mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("AUDIT_SECRET", None)
        at = lancer_app({})
    erreurs = [e.value for e in at.error]
    verifier("clé d'audit absente : message neutre affiché, sans exception",
             erreurs == [config.MESSAGE_SERVICE_INDISPONIBLE] and not at.exception, str(erreurs))
    verifier("clé d'audit absente : aucun sélecteur, aucune question possible", not at.selectbox and not at.text_area)

    at = lancer_app({"AUDIT_SECRET": CLE_TEST})

    verifier("l'application se charge sans exception", not at.exception, str(list(at.exception)))
    markdowns = [m.value for m in at.markdown]
    verifier("le logotype contient « secu » et « run »", any("secu" in m and ">run<" in m for m in markdowns))
    options = list(at.selectbox[0].options) if at.selectbox else []
    attendues = [""] + lister_identifiants()
    verifier("le sélecteur propose les identifiants de utilisateurs.json plus l'entrée vide", options == attendues, str(options))
    infos = [i.value for i in at.info]
    verifier("le bandeau « Connexion simulée » est affiché", any(i.startswith("Connexion simulée") for i in infos))
    verifier("sans utilisateur : message de démarrage affiché", config.MESSAGE_CHOISIR_UTILISATEUR in infos)
    verifier("sans utilisateur : aucun formulaire de question", not at.text_area and not at.button)

    source = (RACINE / "app.py").read_text(encoding="utf-8")
    nombre = source.count("unsafe_allow_html")
    verifier("unsafe_allow_html n'apparaît qu'une seule fois dans app.py", nombre == 1, f"{nombre} fois")

    reussis = sum(resultats)
    print(f"Total : {reussis}/{len(resultats)} vérifications réussies")
    return 0 if reussis == len(resultats) else 1


if __name__ == "__main__":
    # La console Windows n'est pas en UTF-8 par défaut : sans cela les accents sont illisibles.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
