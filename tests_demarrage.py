"""Tests de la copie jetable de la base faite au démarrage (demarrer.py), sans Docker."""

import gc
import hashlib
import shutil
import sys
from pathlib import Path

import chromadb
from chromadb.api.client import SharedSystemClient
from chromadb.config import Settings

import config
from demarrer import preparer_base
from droits import RACINE

sys.stdout.reconfigure(encoding="utf-8")

# Dossier de travail DANS le projet : on n'écrit rien ailleurs.
TMP = RACINE / "_tmp_demarrage"

resultats = []


def verifier(nom, condition, detail=""):
    resultats.append(bool(condition))
    etiquette = "[OK]" if condition else "[ECHEC]"
    print(f"{etiquette} {nom}" + (f" ({detail})" if detail else ""))


def empreintes(dossier):
    """Empreinte SHA-256 de chaque fichier, par chemin relatif : tout changement se voit."""
    dossier = Path(dossier)
    return {
        str(f.relative_to(dossier)): hashlib.sha256(f.read_bytes()).hexdigest()
        for f in sorted(dossier.rglob("*"))
        if f.is_file()
    }


def creer_arborescence(dossier):
    (dossier / "sous").mkdir(parents=True)
    (dossier / "a.txt").write_text("contenu a", encoding="utf-8")
    (dossier / "sous" / "b.bin").write_bytes(bytes(range(256)))


def main():
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir()
    try:
        # (a) copie à l'identique d'une petite arborescence.
        source = TMP / "source"
        creer_arborescence(source)
        avant = empreintes(source)
        destination = TMP / "copie"
        preparer_base(source, destination)
        verifier("copie identique d'une petite arborescence",
                 empreintes(destination) == avant, f"{len(avant)} fichiers")

        # (b) une destination existante est remplacée, sans fichier résiduel.
        (destination / "ancien.txt").write_text("à effacer", encoding="utf-8")
        (destination / "a.txt").write_text("modifié", encoding="utf-8")
        preparer_base(source, destination)
        verifier("destination existante remplacée (ancien fichier supprimé, contenu rétabli)",
                 empreintes(destination) == avant)

        # (c) la source n'a pas changé.
        verifier("source inchangée après deux copies", empreintes(source) == avant)

        # (d) copie de la vraie base, ouverte sur la COPIE uniquement.
        vraie_base = RACINE / config.DOSSIER_CHROMA
        avant_base = empreintes(vraie_base)
        copie_base = TMP / "chroma_db"
        preparer_base(vraie_base, copie_base)
        client = chromadb.PersistentClient(
            path=str(copie_base), settings=Settings(anonymized_telemetry=False)
        )
        nombre = client.get_collection(config.NOM_COLLECTION).count()
        verifier("la copie de la vraie base s'ouvre et contient des passages",
                 nombre >= 1, f"{nombre} éléments dans {config.NOM_COLLECTION}")
        # On libère le client avant de supprimer la copie (Windows verrouille les
        # fichiers ouverts).
        del client
        SharedSystemClient.clear_system_cache()
        gc.collect()
        verifier("la vraie base n'a pas changé (empreintes avant et après)",
                 empreintes(vraie_base) == avant_base, f"{len(avant_base)} fichiers")
    finally:
        shutil.rmtree(TMP, ignore_errors=True)
    verifier("dossier temporaire supprimé", not TMP.exists())

    total = sum(resultats)
    print(f"Total : {total}/{len(resultats)} vérifications réussies")
    sys.exit(0 if total == len(resultats) else 1)


if __name__ == "__main__":
    main()
