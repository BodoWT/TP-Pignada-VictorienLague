#!/bin/sh
# Met à jour Pignada Logistique : arrête l'application, récupère les
# modifications du dépôt de départ, puis relance l'application en
# reconstruisant l'image. Les données (volumes Docker) et le fichier .env
# local sont conservés.
#
# Les modifications sont récupérées depuis la remote « upstream » (le dépôt
# de départ) si elle existe, sinon depuis « origin ».

set -e

# On se place à la racine du dépôt, quel que soit le dossier de lancement.
cd "$(dirname "$0")/.."

if git remote | grep -qx upstream; then
    SOURCE=upstream
else
    SOURCE=origin
fi

echo "Arrêt de l'application"
docker compose down

echo "Récupération des modifications depuis la remote $SOURCE"
if ! git pull --no-rebase --no-edit "$SOURCE" main; then
    # En cas de conflit, on annule la fusion pour revenir à l'état d'avant.
    git merge --abort 2>/dev/null || true
    echo "La récupération a échoué, le dépôt est revenu à son état d'avant."
    echo "Causes possibles : des modifications non enregistrées par un commit,"
    echo "ou un conflit avec ses propres modifications."
    echo "On peut faire le point avec : git status"
    echo "Relance de l'application dans sa version actuelle"
    docker compose up -d
    exit 1
fi

echo "Relance de l'application"
docker compose up -d --build

docker compose ps
