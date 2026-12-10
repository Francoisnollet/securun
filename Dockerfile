# Image de securun. Aucun secret ici : les clés (GROQ_API_KEY, AUDIT_SECRET) sont
# fournies au conteneur au démarrage, jamais écrites dans l'image.
FROM python:3.11-slim

# Pas de fichiers .pyc ni de sortie retardée : les journaux arrivent tout de suite.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface

WORKDIR /app

# Torch en version processeur seul, à la version du venv, AVANT les autres paquets :
# sinon pip téléchargerait la version GPU, bien plus lourde, comme dépendance.
RUN pip install --no-cache-dir torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu

COPY requirements.txt .
RUN pip install -r requirements.txt --no-cache-dir

# Seuls les fichiers utiles à l'application et à l'ingestion entrent dans l'image
# (pas de tests, pas de documents piégés, pas de .env).
COPY app.py config.py controles.py droits.py recherche.py limite_debit.py \
     verification.py prompt.py llm.py graphe.py service.py audit.py ingest.py \
     demarrer.py utilisateurs.json ./
COPY documents/ ./documents/
COPY .streamlit/ ./.streamlit/

# L'ingestion tourne pendant la construction, en root : elle télécharge le modèle et
# crée la base. Les fichiers appartiennent à root et restent lisibles par tous, donc
# l'utilisateur de l'application peut les lire mais pas les modifier.
RUN python ingest.py && chmod -R a+rX /app

# Utilisateur sans droits, et dossier /data qui lui appartient : un volume nommé monté
# sur /data hérite de ce propriétaire, et le journal d'audit pourra y être écrit.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin securun \
    && mkdir /data && chown 10001:10001 /data

USER 10001

# Au lancement, plus aucun téléchargement : le modèle vient de l'image.
ENV HF_HUB_OFFLINE=1

EXPOSE 8501

# Contrôle de santé en Python (urllib) : l'image n'a pas besoin de curl.
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8501/_stcore/health', timeout=4); sys.exit(0 if r.read() == b'ok' else 1)"]

# Chroma réécrit ses fichiers à chaque ouverture, et la base de l'image n'est pas
# inscriptible par l'utilisateur 10001 : demarrer.py en place une copie jetable dans
# /tmp, puis lance Streamlit sur cette copie (0.0.0.0 dans le conteneur ; on publie le
# port sur 127.0.0.1 seulement avec docker run -p 127.0.0.1:8501:8501).
CMD ["python", "demarrer.py"]
