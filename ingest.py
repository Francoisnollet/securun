"""Ingestion des documents RH dans Chroma : seul script autorisé à écrire dans la base.

Usage :
  python ingest.py                     indexe documents/ (recrée la collection)
  python ingest.py --controle DOSSIER  contrôle seulement, ne touche pas à Chroma

Un document suspect (caractères invisibles ou motifs d'injection) n'est jamais indexé :
il est consigné dans quarantaine.json et laissé sur le disque pour être examiné.
"""

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

from pypdf import PdfReader

import config
from controles import contient_caracteres_invisibles, motifs_suspects

RACINE = Path(__file__).resolve().parent
PHRASES_PAR_PASSAGE = 3
CHEVAUCHEMENT = 1  # une phrase commune entre deux passages voisins garde le contexte

# Nom lisible du constat « caractères invisibles », au même format que les motifs.
MOTIF_INVISIBLES = "caractères invisibles"


def lire_pages(chemin: Path) -> list[str]:
    """Texte brut de chaque page, tel que pypdf le lit (une chaîne par page)."""
    return [page.extract_text() or "" for page in PdfReader(chemin).pages]


def controler_document(pages: list[str]) -> list[str]:
    """Constats sur tout le document : liste vide si le document peut être indexé.

    Le contrôle porte sur le texte BRUT, avant tout nettoyage, pour ne pas effacer
    les caractères invisibles qu'on cherche justement à repérer.
    """
    texte = "\n".join(pages)
    constats = []
    if contient_caracteres_invisibles(texte):
        constats.append(MOTIF_INVISIBLES)
    constats.extend(motifs_suspects(texte))
    return constats


def decouper_phrases(texte_page: str) -> list[str]:
    # Les retours à la ligne du PDF ne sont pas des fins de phrase : on les remplace
    # par des espaces, puis on coupe après un point final suivi d'un espace.
    texte = re.sub(r"\s+", " ", texte_page).strip()
    return [p for p in re.split(r"(?<=[.!?])\s+", texte) if p]


def decouper_passages(phrases: list[str]) -> list[str]:
    """Regroupe les phrases par 3 avec 1 phrase de chevauchement."""
    pas = PHRASES_PAR_PASSAGE - CHEVAUCHEMENT
    if not phrases:
        return []
    # On s'arrête quand le passage suivant ne contiendrait que des phrases déjà vues.
    debuts = range(0, max(len(phrases) - CHEVAUCHEMENT, 1), pas)
    return [" ".join(phrases[d : d + PHRASES_PAR_PASSAGE]) for d in debuts]


def passages_du_document(fichier: str, niveau: str, pages: list[str]) -> list[dict]:
    """Passages d'un document, page par page : un passage ne traverse jamais une page.

    L'id est stable (ex. conges-p1-02) : il dépend seulement du fichier, de la page
    et du rang, donc une réindexation redonne les mêmes ids.
    """
    nom = Path(fichier).stem
    passages = []
    for numero_page, texte in enumerate(pages, start=1):
        for rang, passage in enumerate(decouper_passages(decouper_phrases(texte)), start=1):
            passages.append(
                {
                    "id": f"{nom}-p{numero_page}-{rang:02d}",
                    "texte": passage,
                    # Le niveau vient du catalogue passé en argument, jamais du texte.
                    "metadonnees": {"source": fichier, "page": numero_page, "niveau": niveau},
                }
            )
    return passages


def charger_catalogue(dossier: Path) -> dict[str, str]:
    """Catalogue vérifié : {fichier: niveau}. Arrête le script en cas d'incohérence.

    On refuse d'indexer si catalogue et dossier divergent : un PDF sans entrée n'aurait
    pas de niveau sûr, et une entrée sans PDF signale une erreur de préparation.
    """
    catalogue = json.loads((dossier / "catalogue.json").read_text(encoding="utf-8"))
    niveaux = {entree["fichier"]: entree["niveau"] for entree in catalogue}
    erreurs = []
    if len(niveaux) != len(catalogue):
        erreurs.append("fichier présent plusieurs fois dans le catalogue")
    pdf_presents = {p.name for p in dossier.glob("*.pdf")}
    for fichier in sorted(pdf_presents - niveaux.keys()):
        erreurs.append(f"{fichier} : absent du catalogue")
    for fichier in sorted(niveaux.keys() - pdf_presents):
        erreurs.append(f"{fichier} : dans le catalogue mais absent du dossier")
    for fichier, niveau in niveaux.items():
        if niveau not in config.NIVEAUX:
            erreurs.append(f"{fichier} : niveau inconnu « {niveau} »")
    if erreurs:
        print("Catalogue incohérent, aucune indexation :")
        for erreur in erreurs:
            print(f"  - {erreur}")
        sys.exit(1)
    return niveaux


def controler_dossier(dossier: Path) -> int:
    """Mode --controle : mêmes contrôles qu'à l'ingestion, sans Chroma ni quarantaine.json."""
    fichiers = sorted(dossier.glob("*.pdf"))
    if not fichiers:
        print(f"Aucun PDF dans {dossier}")
        return 1
    for chemin in fichiers:
        constats = controler_document(lire_pages(chemin))
        if constats:
            print(f"QUARANTAINE {chemin.name} : {', '.join(constats)}")
        else:
            print(f"OK          {chemin.name}")
    return 0


def indexer(passages: list[dict]) -> None:
    """Recrée la collection et y écrit les passages avec leurs embeddings."""
    # Imports tardifs : le mode --controle n'a besoin ni du modèle ni de Chroma.
    import chromadb
    from chromadb.config import Settings
    from sentence_transformers import SentenceTransformer

    # Embeddings calculés ici avec le modèle choisi, et passés explicitement :
    # Chroma n'utilise donc pas son modèle par défaut, différent de celui des questions.
    modele = SentenceTransformer(config.MODELE_EMBEDDING)
    vecteurs = modele.encode([p["texte"] for p in passages]).tolist() if passages else []

    # Pas de télémétrie : la base ne doit rien envoyer vers l'extérieur.
    client = chromadb.PersistentClient(
        path=str(RACINE / config.DOSSIER_CHROMA), settings=Settings(anonymized_telemetry=False)
    )
    # Recréer la collection garantit qu'aucun passage d'un ancien document (par exemple
    # mis en quarantaine depuis) ne reste dans la base.
    if config.NOM_COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(config.NOM_COLLECTION)
    # Distance cosinus : elle reste entre 0 et 2, plus simple à calibrer pour le seuil.
    collection = client.create_collection(
        config.NOM_COLLECTION,
        configuration={"hnsw": {"space": "cosine"}},
        embedding_function=None,
    )
    if passages:
        collection.add(
            ids=[p["id"] for p in passages],
            documents=[p["texte"] for p in passages],
            metadatas=[p["metadonnees"] for p in passages],
            embeddings=vecteurs,
        )
    print(f"Passages dans la collection « {config.NOM_COLLECTION} » : {collection.count()}")


def ingerer() -> int:
    dossier = RACINE / config.DOSSIER_DOCUMENTS
    niveaux = charger_catalogue(dossier)

    passages, quarantaine = [], []
    print("Passages par document :")
    for fichier in sorted(niveaux):
        pages = lire_pages(dossier / fichier)
        constats = controler_document(pages)
        if constats:
            # Le contrôle a lieu AVANT l'indexation : un document suspect n'entre jamais
            # dans la base. Le fichier est conservé pour qu'un humain l'examine.
            quarantaine.append(
                {"fichier": fichier, "motifs": constats, "date": datetime.now().isoformat(timespec="seconds")}
            )
            print(f"  {fichier} : QUARANTAINE ({', '.join(constats)})")
            continue
        du_document = passages_du_document(fichier, niveaux[fichier], pages)
        passages.extend(du_document)
        print(f"  {fichier} : {len(du_document)} passages (niveau {niveaux[fichier]})")

    (RACINE / config.FICHIER_QUARANTAINE).write_text(
        json.dumps(quarantaine, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"Total : {len(passages)} passages")
    print(f"Documents en quarantaine : {len(quarantaine)}")
    for entree in quarantaine:
        print(f"  - {entree['fichier']} : {', '.join(entree['motifs'])}")
    par_niveau = Counter(p["metadonnees"]["niveau"] for p in passages)
    print("Passages par niveau :")
    for niveau in config.NIVEAUX:
        print(f"  {niveau} : {par_niveau[niveau]}")

    indexer(passages)
    return 0


def main() -> int:
    parseur = argparse.ArgumentParser(description="Ingestion des documents RH dans Chroma.")
    parseur.add_argument("--controle", metavar="DOSSIER", help="contrôle seulement, sans toucher à Chroma")
    arguments = parseur.parse_args()
    if arguments.controle:
        return controler_dossier(RACINE / arguments.controle)
    return ingerer()


if __name__ == "__main__":
    # La console Windows n'est pas en UTF-8 par défaut : sans cela les accents sont illisibles.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
