"""Constantes de securun.

Ce fichier ne lit pas .env et ne lit aucun secret : les secrets restent hors du code,
et les réglages de sécurité sont visibles et relus à un seul endroit. Seuls deux
chemins (base Chroma et journal) peuvent venir de l'environnement, pour le conteneur ;
ce ne sont pas des secrets.
"""

import os

# Une seule phrase de refus, jamais reformulée : un refus identique dans tous les cas
# ne révèle pas POURQUOI on refuse (document absent, interdit ou réponse non vérifiée).
PHRASE_REFUS = "Je ne trouve pas cette information dans les documents auxquels vous avez accès."

# Une question courte limite la place disponible pour une injection de prompt.
LONGUEUR_MAX_QUESTION = 500

# Une réponse bornée limite ce qui peut fuiter et force le LLM à rester factuel.
LONGUEUR_MAX_REPONSE = 1200

# Limite par personne : freine l'extraction massive des documents et les abus de coût.
QUESTIONS_PAR_MINUTE = 10

# Messages d'erreur de saisie. Ce ne sont PAS la phrase de refus : ils signalent une
# erreur de l'utilisateur (question trop longue, vide, trop de questions), pas une
# information absente des documents. On ne tronque jamais une question trop longue :
# couper le texte pourrait changer son sens sans que la personne le sache.
MESSAGE_QUESTION_TROP_LONGUE = "Question trop longue : 500 caractères au maximum."
MESSAGE_QUESTION_VIDE = "Question vide : écrivez votre question."
MESSAGE_LIMITE_DEBIT = "Trop de questions : réessayez dans une minute."
MESSAGE_UTILISATEUR_INCONNU = "Identifiant inconnu."
MESSAGE_CHOISIR_UTILISATEUR = "Choisissez un utilisateur pour commencer."
# Panne du LLM : message neutre, jamais le texte de l'erreur, qui pourrait révéler des
# détails techniques (adresse, configuration, morceau de requête).
MESSAGE_SERVICE_INDISPONIBLE = "Le service est momentanément indisponible."

# Appel au LLM borné en durée et en taille : une réponse qui traîne ou s'allonge ne
# bloque pas l'application et ne coûte pas sans limite.
LLM_DELAI_SECONDES = 30
LLM_MAX_TOKENS = 1500

# Une citation de 1 ou 2 mots (« 20 jours ») se retrouve presque partout : elle ne
# prouve pas que la réponse s'appuie sur le passage.
MOTS_MIN_CITATION = 3

# Peu de passages : assez pour répondre, pas assez pour recopier un document entier.
TOP_K = 4

# Distance cosinus maximale d'un passage pour être jugé pertinent ; au-delà, refus sans
# appeler le LLM. Valeur PROVISOIRE, décidée le 2026-12-09 d'après calibrer.py :
# 38 questions mesurées (22 pertinentes, 16 sans réponse). Avec 0.42 :
# 21 pertinentes gardées sur 22, 13 sans réponse écartées sur 16.
# Marges minces : la pertinente la plus proche du seuil est à 0.4176, la question sans
# réponse la plus proche à 0.4234. À recalibrer si les documents ou le modèle
# d'embeddings changent.
SEUIL_DISTANCE = 0.42

# Niveaux d'accès connus : le niveau vient de l'identité, jamais du texte de la question.
NIVEAUX = ("tous", "managers")

# LLM appelé via l'API compatible OpenAI de Groq.
MODELE_LLM = "openai/gpt-oss-120b"
URL_LLM = "https://api.groq.com/openai/v1"

# Modèle d'embeddings local : les documents ne sont pas envoyés à un service externe
# pour être indexés.
MODELE_EMBEDDING = "all-MiniLM-L6-v2"

# Base vectorielle : seul le script d'ingestion y écrit, l'application la lit.
# Le conteneur peut indiquer un autre emplacement (SECURUN_CHROMA_DIR) ; sinon, la valeur
# d'origine.
DOSSIER_CHROMA = os.environ.get("SECURUN_CHROMA_DIR", "./chroma_db")
# Chroma exige un nom d'au moins 3 caractères.
NOM_COLLECTION = "documents_rh"

# Documents indexés, documents piégés (jamais indexés, utilisés seulement par les tests)
# et registre des documents refusés à l'ingestion.
DOSSIER_DOCUMENTS = "documents"
DOSSIER_PIEGES = "documents_pieges"
FICHIER_QUARANTAINE = "quarantaine.json"

# Journal d'audit : une ligne JSON par question, avec l'empreinte de la question mais
# jamais son texte, ni la réponse, ni un passage.
# Dans le conteneur, le journal va sur un volume inscriptible (SECURUN_JOURNAL), seul
# endroit où l'application a le droit d'écrire.
FICHIER_AUDIT = os.environ.get("SECURUN_JOURNAL", "journal_audit.jsonl")

# Clé secrète de l'empreinte du journal (variable AUDIT_SECRET) : une clé courte se
# devinerait par essais, ce qui permettrait de retrouver les questions.
AUDIT_CLE_LONGUEUR_MIN = 32

# Évaluation sur le vrai LLM : pause entre deux appels pour respecter les limites du
# fournisseur, et fichier où sont écrits les résultats (données fictives uniquement).
EVAL_PAUSE_SECONDES = 2
FICHIER_RESULTATS_EVAL = "resultats_evaluation.txt"

# Rouge de la pastille « run » du logotype (modifiable).
COULEUR_PASTILLE = "#D92D20"
