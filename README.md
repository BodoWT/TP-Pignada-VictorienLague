<p align="center"><img src="docs/logo-pignada.png" alt="Logo de Pignada Logistique" width="400"></p>

# Pignada Logistique : application d'entraînement

Application d'entraînement du cours B3 « Architectures sécurisées » de l'ESNL. Elle reproduit en miniature le suivi des livraisons de l'entreprise fictive Pignada Logistique : une API Python (Flask), une base PostgreSQL, un stockage objet compatible S3 (SeaweedFS) et un frontal Nginx, lancés avec Docker Compose.

> Cette application contient des failles de sécurité volontaires, à des fins pédagogiques. Elle ne doit être lancée qu'en local : tous ses ports sont liés à `127.0.0.1`. Toutes les données sont fictives.

## Démarrage rapide

```bash
git clone https://github.com/trentindev/esnl-B3-pignada.git
cd esnl-B3-pignada
docker compose up -d --build
curl http://127.0.0.1:8080/api/sante
```

## Ports utilisés

| Variable | Port par défaut | Service |
|---|---|---|
| `PORT_HTTP` | `8080` | Frontal Nginx en HTTP |
| `PORT_HTTPS` | `8443` | Frontal Nginx en HTTPS |
| `PORT_S3` | `8333` | Stockage objet |

Si l'un de ces ports est déjà utilisé sur le poste, on en choisit un autre dans un fichier `.env` placé à la racine du dépôt, puis on relance l'application :

```bash
echo "PORT_HTTP=8090" > .env
docker compose up -d
curl http://127.0.0.1:8090/api/sante
```

On utilise ensuite ce port dans toutes les adresses et toutes les commandes, à la place du port par défaut. Les ports restent liés à `127.0.0.1` quel que soit le choix.

## Mise à jour

Le script `scripts/mettre-a-jour.sh` arrête l'application, récupère les modifications du dépôt de départ (remote `upstream` si elle existe, sinon `origin`), puis relance l'application en reconstruisant l'image. Les données et le fichier `.env` sont conservés.

```bash
./scripts/mettre-a-jour.sh
```

## Documentation

Les instructions détaillées de lancement et d'utilisation sont dans [README_starter.md](README_starter.md).
