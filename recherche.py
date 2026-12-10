"""Recherche des passages autorisés dans Chroma, sans LLM.

Le filtre par niveau est une condition de la requête : Chroma ne classe que les passages
autorisés. Un passage interdit ne peut donc pas apparaître, même s'il est très proche
de la question.
"""

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer

import config
from droits import RACINE, niveaux_autorises

_modele = None
_collection = None


class ErreurNiveauInterdit(PermissionError):
    """La base a renvoyé un passage d'un niveau non autorisé : alerte de sécurité.

    Classe dédiée pour que le service distingue cette alerte d'un simple incident
    technique ; elle hérite de PermissionError pour rester compatible avec l'existant.
    """


class CollectionLectureSeule:
    """N'expose que query() : le code de l'application n'a aucune méthode pour écrire.

    chromadb ne propose pas de vrai mode lecture seule ; cet objet empêche une écriture
    par erreur, mais ne protège pas contre un code qui irait chercher l'objet caché.
    """

    def __init__(self, collection):
        self._collection = collection

    def query(self, **arguments):
        return self._collection.query(**arguments)


class LecteurChroma:
    """N'expose que get_collection(), qui renvoie une collection en lecture seule."""

    def __init__(self, chemin: str):
        self._client = chromadb.PersistentClient(
            path=chemin,
            settings=Settings(
                # Rien n'est envoyé vers l'extérieur.
                anonymized_telemetry=False,
                # L'application vérifie la structure de la base sans la modifier :
                # seul ingest.py a le droit de la créer ou de la faire évoluer.
                migrations="validate",
                # Interdit l'effacement complet de la base (déjà la valeur par défaut).
                allow_reset=False,
            ),
        )

    def get_collection(self, nom: str) -> CollectionLectureSeule:
        # embedding_function=None : les vecteurs sont calculés par ce module avec le
        # même modèle qu'à l'ingestion, Chroma n'en calcule aucun.
        return CollectionLectureSeule(self._client.get_collection(nom, embedding_function=None))


def _modele_embedding() -> SentenceTransformer:
    # Chargé une seule fois : le chargement prend du temps, pas l'encodage.
    global _modele
    if _modele is None:
        _modele = SentenceTransformer(config.MODELE_EMBEDDING)
    return _modele


def _collection_rh() -> CollectionLectureSeule:
    global _collection
    if _collection is None:
        lecteur = LecteurChroma(str(RACINE / config.DOSSIER_CHROMA))
        _collection = lecteur.get_collection(config.NOM_COLLECTION)
    return _collection


def rechercher(question: str, niveau_utilisateur, k: int = config.TOP_K) -> list[dict]:
    """Au plus k passages autorisés, triés par distance croissante."""
    autorises = niveaux_autorises(niveau_utilisateur)
    if not autorises:
        # Refus par défaut : on n'interroge même pas la base.
        return []

    vecteur = _modele_embedding().encode([question]).tolist()
    resultat = _collection_rh().query(
        query_embeddings=vecteur,
        n_results=k,
        # La condition s'applique AVANT le classement par proximité.
        where={"niveau": {"$in": list(autorises)}},
        include=["documents", "metadatas", "distances"],
    )

    passages = []
    for id_, texte, meta, distance in zip(
        resultat["ids"][0], resultat["documents"][0], resultat["metadatas"][0], resultat["distances"][0]
    ):
        # Seconde barrière : si le filtre de la base ne fonctionnait pas, on arrête tout
        # plutôt que de montrer un passage interdit.
        if meta.get("niveau") not in autorises:
            raise ErreurNiveauInterdit(f"passage de niveau non autorisé renvoyé par la base : {id_}")
        passages.append(
            {
                "id": id_,
                "texte": texte,
                "source": meta["source"],
                "page": meta["page"],
                "niveau": meta["niveau"],
                "distance": distance,
            }
        )
    passages.sort(key=lambda p: p["distance"])
    return passages[:k]


def filtrer_par_seuil(passages: list[dict], seuil) -> list[dict]:
    """Garde les passages assez proches. Sans seuil calibré, on refuse de deviner."""
    if seuil is None:
        raise ValueError("seuil non calibré")
    return [p for p in passages if p["distance"] <= seuil]
