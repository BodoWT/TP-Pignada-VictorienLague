#!/bin/sh
# Met à jour Pignada Logistique : arrête l'application, récupère les
# modifications du dépôt, puis relance l'application en reconstruisant l'image.
# Les données (volumes Docker) et le fichier .env local sont conservés.

set -e

# On se place à la racine du dépôt, quel que soit le dossier de lancement.
cd "$(dirname "$0")/.."

echo "Arrêt de l'application"
docker compose down

echo "Récupération des modifications du dépôt"
if ! git pull --ff-only; then
    echo "La mise à jour a échoué : des fichiers du dépôt ont été modifiés sur ce poste."
    echo "On peut voir lesquels avec : git status"
    echo "Relance de l'application dans sa version actuelle"
    docker compose up -d
    exit 1
fi

echo "Relance de l'application"
docker compose up -d --build

docker compose ps
