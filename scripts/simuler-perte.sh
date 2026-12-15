#!/bin/sh
# Simule une perte totale des données de Pignada Logistique :
# les conteneurs sont arrêtés et les volumes de la base et du stockage objet sont supprimés.
# À lancer depuis la racine du dépôt, uniquement après avoir fait une sauvegarde.

set -e

printf "Cette commande supprime définitivement la base et le stockage objet de Pignada.\n"
printf "Tapez PERTE pour confirmer : "
read -r reponse
if [ "$reponse" != "PERTE" ]; then
    echo "Abandon, rien n'a été supprimé."
    exit 1
fi

docker compose down --volumes
echo "Les volumes pignada_db-donnees et pignada_stockage-donnees ont été supprimés."
