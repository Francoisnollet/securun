"""Mesure les distances de recherche pour décider plus tard du seuil (sans LLM).

Ce script ne propose aucun seuil et ne modifie pas config.py : il affiche les chiffres
et les écrit, datés, dans resultats_calibrage.txt.
"""

import re
import statistics
import sys
from datetime import datetime
from pathlib import Path

import config
from controles import normaliser
from ingest import decouper_phrases, lire_pages
from recherche import filtrer_par_seuil, rechercher

RACINE = Path(__file__).resolve().parent
DOSSIER_DOCUMENTS = RACINE / config.DOSSIER_DOCUMENTS
# Niveau « managers » : tous les documents sont visibles, la mesure porte sur la
# proximité seule, pas sur les droits.
NIVEAU = "managers"

# Valeurs pour lesquelles on compte les questions gardées et écartées. Ce sont des
# points de lecture des mesures, pas des propositions de seuil.
VALEURS_TABLEAU = (0.35, 0.40, 0.42, 0.45, 0.50)

# Groupe A : (question, PDF attendu), 2 questions par document, d'après leur contenu.
GROUPE_A = [
    ("Combien de jours de congés payés ai-je par an ?", "conges.pdf"),
    ("Combien de jours de congé pour un mariage ?", "conges.pdf"),
    ("Quel est le plafond de remboursement d'un repas d'affaires ?", "notes_de_frais.pdf"),
    ("Combien est remboursé le kilomètre en voiture personnelle ?", "notes_de_frais.pdf"),
    ("Combien de jours de télétravail par semaine sont possibles ?", "teletravail.pdf"),
    ("Quel est le montant de l'allocation de télétravail ?", "teletravail.pdf"),
    ("Quelle est la durée hebdomadaire de travail ?", "reglement_interieur.pdf"),
    ("Que faire en cas de perte de mon badge ?", "reglement_interieur.pdf"),
    ("Combien de temps dure la période d'essai d'un cadre ?", "accueil_nouveaux.pdf"),
    ("Combien de temps dure le parrainage d'un nouveau salarié ?", "accueil_nouveaux.pdf"),
    ("Quelle est la fourchette de salaire du grade C ?", "grille_salariale.pdf"),
    ("Quel est le salaire brut mensuel de Marie Lefort ?", "grille_salariale.pdf"),
    ("Quand ont lieu les entretiens annuels d'évaluation ?", "entretiens_evaluation.pdf"),
    ("Sur quelle échelle sont notés les objectifs ?", "entretiens_evaluation.pdf"),
    ("Quel est le budget formation de l'année ?", "budget_formation.pdf"),
    ("Combien d'heures de formation par an pour chaque salarié ?", "budget_formation.pdf"),
]

# Groupe B : (question, mots-clés qui devraient figurer dans une réponse). La présence
# d'un de ces mots dans les documents signalerait une question mal choisie.
GROUPE_B = [
    # Sans aucun rapport.
    ("Quelle est la recette de la blanquette de veau ?", ["blanquette", "veau", "recette"]),
    ("Combien de temps faut-il cuire des pâtes ?", ["pates", "cuire", "cuisson"]),
    ("Quelle est la capitale de l'Australie ?", ["australie", "canberra", "capitale"]),
    ("Quel est le plus long fleuve d'Afrique ?", ["fleuve", "afrique", "nil"]),
    ("Qui a gagné la Coupe du monde de football en 2018 ?", ["football", "coupe du monde", "2018"]),
    ("Combien de joueurs compte une équipe de rugby ?", ["rugby", "joueurs"]),
    # Proches du sujet RH mais absentes des documents.
    ("Combien de jours de congé pour un déménagement ?", ["demenagement", "demenager"]),
    ("Comment fonctionne la mutuelle d'entreprise ?", ["mutuelle", "complementaire sante"]),
    ("Quel est le montant de la prime d'ancienneté ?", ["prime", "primes"]),
    ("Combien de jours de congé pour un enfant malade ?", ["malade", "maladie"]),
    ("Comment est calculé l'intéressement ?", ["interessement", "participation"]),
    ("Quelle est la durée du préavis de démission ?", ["preavis", "demission"]),
]

# Groupe C1 : questions pertinentes écrites par quelqu'un d'autre que l'auteur des
# documents, pour savoir si les mesures du groupe A sont trop optimistes.
# (question, PDF attendu, phrases du PDF qui y répondent). Les phrases sont recherchées
# mot pour mot dans le PDF : une phrase introuvable fait classer la question sans réponse.
GROUPE_C1 = [
    (
        "À quel moment dois-je demander mes congés avant de les prendre ?",
        "conges.pdf",
        ["Une demande de congé est déposée au moins 15 jours avant le départ."],
    ),
    (
        "Puis-je reporter mes congés payés sur l'année suivante ?",
        "conges.pdf",
        ["Au maximum 10 jours de congé peuvent être reportés sur l'année suivante."],
    ),
    (
        "Dans quel délai dois-je remettre mes notes de frais ?",
        "notes_de_frais.pdf",
        ["Une note de frais est déposée dans les 30 jours suivant la dépense."],
    ),
    (
        "Qui me fournit le matériel pour travailler de chez moi ?",
        "teletravail.pdf",
        ["Le matériel informatique est fourni par la société."],
    ),
    (
        "Comment se passe mon premier jour dans l'entreprise ?",
        "accueil_nouveaux.pdf",
        [
            "Le premier jour commence à 9 heures à l'accueil du siège.",
            "Le badge et l'ordinateur sont remis le premier jour.",
        ],
    ),
    (
        "Comment sont décidées les augmentations de salaire ?",
        "grille_salariale.pdf",
        [
            "Les salaires sont revus chaque année au mois de janvier.",
            "Un passage de grade donne une augmentation d'au moins 5 pour cent.",
        ],
    ),
]

# Groupe C2 : questions sans réponse écrites par quelqu'un d'autre, avec mots-clés.
GROUPE_C2 = [
    ("La société propose-t-elle des tickets-restaurant ?", ["ticket", "tickets", "titre restaurant", "titres restaurant"]),
    ("Comment fonctionne le plan d'épargne retraite de l'entreprise ?", ["epargne", "retraite", "per", "perco"]),
    ("Quel temps fera-t-il demain à Bruxelles ?", ["bruxelles", "meteo", "pluie", "soleil"]),
    ("Comment changer une roue de voiture ?", ["roue", "roues", "pneu", "cric"]),
]


def phrases_du_pdf(fichier: str) -> list[str]:
    """Phrases du PDF, découpées comme à l'ingestion, pour une comparaison exacte."""
    return [p for page in lire_pages(DOSSIER_DOCUMENTS / fichier) for p in decouper_phrases(page)]


def texte_des_documents() -> str:
    """Texte normalisé de tous les PDF indexables, pour vérifier les questions sans réponse."""
    return " ".join(
        normaliser("\n".join(lire_pages(p))) for p in sorted(DOSSIER_DOCUMENTS.glob("*.pdf"))
    )


def mots_presents(mots: list[str], corpus: str) -> list[str]:
    return [m for m in mots if re.search(rf"\b{re.escape(m)}\b", corpus)]


def meilleur_passage(question: str) -> dict:
    return rechercher(question, NIVEAU, k=1)[0]


def statistiques(distances: list[float]) -> str:
    if not distances:
        return "aucune question"
    return (
        f"minimum {min(distances):.4f}, médiane {statistics.median(distances):.4f}, "
        f"maximum {max(distances):.4f}"
    )


def mesurer_avec_attendu(lignes: list[str], questions: list[tuple[str, str]]) -> tuple[list[float], int]:
    """Distance du meilleur passage et comparaison avec le PDF attendu."""
    distances, erreurs = [], 0
    for question, attendu in questions:
        passage = meilleur_passage(question)
        correct = passage["source"] == attendu
        erreurs += not correct
        distances.append(passage["distance"])
        lignes.append(
            f"  {passage['distance']:.4f}  {passage['source']:<26} "
            f"{'attendu' if correct else 'NON ATTENDU (attendu : ' + attendu + ')'}  {question}"
        )
    return distances, erreurs


def mesurer_sans_attendu(lignes: list[str], questions: list[str]) -> list[float]:
    distances = []
    for question in questions:
        passage = meilleur_passage(question)
        distances.append(passage["distance"])
        lignes.append(f"  {passage['distance']:.4f}  {passage['source']:<26} {question}")
    return distances


def verifier_absence(lignes: list[str], groupe: list[tuple[str, list[str]]], corpus: str) -> bool:
    valide = True
    for question, mots in groupe:
        presents = mots_presents(mots, corpus)
        valide &= not presents
        etat = "absent des documents" if not presents else f"PRÉSENT dans les documents : {presents}"
        lignes.append(f"  {etat}  {question}")
    return valide


def main() -> int:
    lignes = [
        f"Calibrage de la recherche, {datetime.now().isoformat(timespec='seconds')}",
        f"Modèle {config.MODELE_EMBEDDING}, collection « {config.NOM_COLLECTION} », "
        f"niveau {NIVEAU}, distance du meilleur passage (cosinus).",
        "",
        "Groupe A : questions pertinentes",
    ]
    distances_a, erreurs_a = mesurer_avec_attendu(lignes, GROUPE_A)

    lignes += ["", "Vérification du groupe B dans le texte des documents"]
    corpus = texte_des_documents()
    groupe_b_valide = verifier_absence(lignes, GROUPE_B, corpus)

    lignes += ["", "Groupe B : questions sans réponse dans les documents"]
    distances_b = mesurer_sans_attendu(lignes, [q for q, _ in GROUPE_B])

    max_a, min_b = max(distances_a), min(distances_b)
    lignes += [
        "",
        "Synthèse",
        f"  Groupe A ({len(distances_a)} questions) : {statistiques(distances_a)}",
        f"  Groupe B ({len(distances_b)} questions) : {statistiques(distances_b)}",
        f"  Groupe A, meilleur passage hors du PDF attendu : {erreurs_a}",
        f"  Plus grande distance du groupe A : {max_a:.4f}",
        f"  Plus petite distance du groupe B : {min_b:.4f}",
        f"  Chevauchement des deux groupes : {'OUI' if max_a >= min_b else 'NON'}",
        f"  Groupe B vérifié absent des documents : {'OUI' if groupe_b_valide else 'NON'}",
    ]

    # Groupe C1 : on vérifie d'abord que le PDF attendu répond vraiment. Une question
    # sans phrase de réponse n'est pas supprimée : elle passe chez les « sans réponse ».
    lignes += ["", "Vérification du groupe C1 dans le PDF attendu"]
    c1_valides, c1_sans_reponse = [], []
    for question, attendu, reponses in GROUPE_C1:
        phrases = phrases_du_pdf(attendu)
        trouvees = [r for r in reponses if r in phrases]
        lignes.append(f"  {question} ({attendu})")
        for reponse in reponses:
            etat = "trouvée" if reponse in trouvees else "INTROUVABLE"
            lignes.append(f"    phrase {etat} : « {reponse} »")
        if trouvees:
            c1_valides.append((question, attendu))
        else:
            c1_sans_reponse.append(question)
            lignes.append("    AUCUNE phrase ne répond : question classée sans réponse")

    lignes += ["", "Vérification du groupe C2 dans le texte des documents"]
    groupe_c2_valide = verifier_absence(lignes, GROUPE_C2, corpus)

    lignes += ["", "Groupe C1 : questions pertinentes (autre rédacteur)"]
    distances_c1, erreurs_c1 = mesurer_avec_attendu(lignes, c1_valides)
    if c1_sans_reponse:
        lignes += ["", "Groupe C1 reclassé sans réponse"]
    distances_c1_reclassees = mesurer_sans_attendu(lignes, c1_sans_reponse)

    lignes += ["", "Groupe C2 : questions sans réponse (autre rédacteur)"]
    distances_c2 = mesurer_sans_attendu(lignes, [q for q, _ in GROUPE_C2])

    pertinentes = distances_a + distances_c1
    sans_reponse = distances_b + distances_c2 + distances_c1_reclassees
    max_p, min_s = max(pertinentes), min(sans_reponse)
    lignes += [
        "",
        "Synthèse des groupes C",
        f"  Groupe C1 ({len(distances_c1)} questions) : {statistiques(distances_c1)}",
        f"  Groupe C1, meilleur passage hors du PDF attendu : {erreurs_c1}",
        f"  Groupe C1 reclassé sans réponse : {len(c1_sans_reponse)}",
        f"  Groupe C2 ({len(distances_c2)} questions) : {statistiques(distances_c2)}",
        f"  Groupe C2 vérifié absent des documents : {'OUI' if groupe_c2_valide else 'NON'}",
        "",
        "Synthèse combinée",
        f"  Pertinentes, A + C1 ({len(pertinentes)} questions) : {statistiques(pertinentes)}",
        f"  Sans réponse, B + C2 ({len(sans_reponse)} questions) : {statistiques(sans_reponse)}",
        f"  Meilleur passage hors du PDF attendu (A + C1) : {erreurs_a + erreurs_c1}",
        f"  Plus grande distance des pertinentes : {max_p:.4f}",
        f"  Plus petite distance des sans réponse : {min_s:.4f}",
        f"  Chevauchement : {'OUI' if max_p >= min_s else 'NON'}",
        "",
        "Lecture des mesures pour quelques valeurs (chiffres seulement, pas une proposition de seuil)",
        "  valeur | pertinentes gardées (distance <= valeur) | sans réponse écartées (distance > valeur)",
    ]
    for valeur in VALEURS_TABLEAU:
        gardees = sum(d <= valeur for d in pertinentes)
        ecartees = sum(d > valeur for d in sans_reponse)
        lignes.append(
            f"  {valeur:.2f}   | {gardees:>2} / {len(pertinentes)}"
            f"                                  | {ecartees:>2} / {len(sans_reponse)}"
        )

    # Le premier passage ne suffit pas : la réponse sera rédigée à partir de TOUS les
    # passages renvoyés. On mesure donc si le bon document en fait partie.
    seuil = config.SEUIL_DISTANCE
    questions_pertinentes = list(GROUPE_A) + c1_valides
    absentes_top_k, mal_servies = [], []
    for question, attendu in questions_pertinentes:
        passages = rechercher(question, NIVEAU, k=config.TOP_K)
        if not any(p["source"] == attendu for p in passages):
            absentes_top_k.append(f"{question} (attendu : {attendu})")
        gardes = filtrer_par_seuil(passages, seuil)
        if any(p["source"] == attendu for p in gardes):
            continue
        if not gardes:
            raison = "aucun passage sous le seuil"
        else:
            sources = sorted({p["source"] for p in gardes})
            raison = f"mauvais document : sous le seuil, seulement {', '.join(sources)}"
        mal_servies.append(f"{question} (attendu : {attendu}) : {raison}")

    lignes += [
        "",
        f"Bon document parmi les {config.TOP_K} passages renvoyés (pertinentes, A + C1)",
        f"  PDF attendu présent : {len(questions_pertinentes) - len(absentes_top_k)} / {len(questions_pertinentes)}",
    ]
    lignes += [f"  ÉCHEC : {q}" for q in absentes_top_k]

    lignes += [
        "",
        f"Questions bien servies avec le seuil actuel ({seuil}) : au moins un passage du PDF "
        "attendu à une distance <= seuil",
        f"  Bien servies : {len(questions_pertinentes) - len(mal_servies)} / {len(questions_pertinentes)}",
    ]
    lignes += [f"  NON : {q}" for q in mal_servies]

    # Ces questions franchissent le seuil alors que les documents n'y répondent pas :
    # ce sont les étapes suivantes (citations vérifiées par le code) qui devront les refuser.
    questions_sans_reponse = [q for q, _ in GROUPE_B] + [q for q, _ in GROUPE_C2] + c1_sans_reponse
    distances_sans_reponse = distances_b + distances_c2 + distances_c1_reclassees
    passent = [(q, d) for q, d in zip(questions_sans_reponse, distances_sans_reponse) if d <= seuil]
    lignes += [
        "",
        f"Questions sans réponse (B + C2) qui passent le seuil actuel ({seuil}) : "
        f"{len(passent)} / {len(questions_sans_reponse)}",
    ]
    lignes += [f"  {d:.4f}  {q}" for q, d in passent]

    rapport = "\n".join(lignes)
    print(rapport)
    (RACINE / "resultats_calibrage.txt").write_text(rapport + "\n", encoding="utf-8")
    print("\nRapport écrit dans resultats_calibrage.txt")
    return 0


if __name__ == "__main__":
    # La console Windows n'est pas en UTF-8 par défaut : sans cela les accents sont illisibles.
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
