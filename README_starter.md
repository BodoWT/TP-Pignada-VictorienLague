---
# Pignada Logistique : l'application d'entraînement
---

<p align="center"><img src="docs/logo-pignada.png" alt="Logo de Pignada Logistique" width="400"></p>

Cette application est une version miniature du système de suivi des livraisons de Pignada Logistique, l'entreprise fictive étudiée depuis le début du module. On la lance sur son propre poste : elle sert de terrain commun à tous les exercices du TP.

> Cette application contient des **failles de sécurité volontaires**. On ne l'installe que sur son poste, on ne modifie pas les adresses d'écoute `127.0.0.1` et on ne l'expose jamais sur un réseau. Toutes les données sont fictives.

## Les composants

L'application reproduit, à petite échelle, la partie Cloud de l'architecture de Pignada. Chaque composant tourne dans son propre conteneur Docker.

| Service | Rôle dans Pignada | Technologie | Adresse sur le poste |
|---|---|---|---|
| `proxy` | Frontal web qui reçoit les requêtes et les transmet à l'API | Nginx | `http://127.0.0.1:8080` (et `8443` réservé à HTTPS) |
| `api` | Application de suivi des colis et API utilisée par l'application mobile des chauffeurs | Python avec Flask | Joignable uniquement à travers `proxy` |
| `db` | Base de données managée : clients, comptes, historique des livraisons | PostgreSQL | Joignable uniquement depuis les autres conteneurs |
| `stockage` | Stockage objet : photos de preuve de livraison et bons de livraison scannés | SeaweedFS, compatible avec l'API S3 d'Amazon | `http://127.0.0.1:8333` |
| `preremplissage` | Remplit la base et le stockage objet au premier lancement, puis s'arrête | Python | Aucune |

Le schéma de ces composants s'ouvre depuis la page d'accueil de l'application, ou directement à l'adresse `http://127.0.0.1:8080/static/architecture.html`.

Le stockage objet range les fichiers dans un compartiment (bucket en anglais), l'équivalent d'un dossier racine. Celui de Pignada s'appelle `pignada-preuves`.

## L'arborescence du dépôt

```
esnl-B3-pignada/
├── docker-compose.yml        description des cinq services
├── docs/
│   ├── logo-pignada.png      logo de l'entreprise
│   └── architecture/         source du schéma d'architecture
├── api/
│   ├── Dockerfile            construction de l'image de l'API
│   ├── requirements.txt      bibliothèques Python utilisées
│   ├── app.py                code de l'API
│   ├── preremplissage.py     création des données fictives
│   ├── templates/index.html  page de suivi des colis
│   └── static/               logo et schéma d'architecture affichés par l'application
├── proxy/
│   ├── conf.d/pignada.conf   configuration de Nginx
│   └── certs/                emplacement prévu pour les certificats
├── stockage/
│   └── s3.json               clés d'accès au stockage objet
└── scripts/
    ├── mettre-a-jour.sh      mise à jour depuis le dépôt de départ
    └── simuler-perte.sh      simulation d'une perte de données
```

---
# Lancer l'application
---

## Prérequis

On a besoin d'un poste Linux avec Docker et le plugin Docker Compose, ainsi que de `curl` et `git`.

▶️ Vérifier que les outils sont installés :

```bash
docker --version
docker compose version
curl --version
git --version
```

## Récupérer le dépôt de départ

▶️ Récupérer le dépôt de départ et s'y placer :

```bash
git clone https://github.com/trentindev/esnl-B3-pignada.git
cd esnl-B3-pignada
```

## Travailler dans son propre dépôt

Pendant le TP, on modifie le code de départ pour corriger ses failles. Ces modifications sont enregistrées dans un dépôt personnel, que le formateur consulte pour corriger le travail de chacun. On garde aussi un lien vers le dépôt de départ, appelé `upstream`, pour récupérer ses éventuelles mises à jour.

▶️ Créer sur GitHub un dépôt vide, sans fichier README, sans `.gitignore` et sans licence. Il peut être public ou privé.

▶️ Renommer la remote d'origine en `upstream`, puis déclarer son propre dépôt comme nouvelle remote `origin` (remplacer l'adresse par celle de son dépôt) :

```bash
git remote rename origin upstream
git remote add origin https://github.com/identifiant/nom-du-depot.git
git remote -v
```

▶️ Envoyer le code de départ sur son dépôt :

```bash
git push -u origin main
```

Si on choisit un dépôt privé, on invite le formateur comme collaborateur pour qu'il puisse le consulter.

▶️ Transmettre le lien de son dépôt au formateur, selon la consigne donnée en séance.

À chaque étape du TP, on enregistre ses modifications et on les envoie sur son dépôt :

```bash
git add .
git commit -m "Description de la modification"
git push
```

## Premier lancement

▶️ Construire l'image de l'API et démarrer tous les services :

```bash
docker compose up -d --build
```

Le premier lancement télécharge les images et construit celle de l'API. Le service `preremplissage` attend que la base et le stockage objet soient prêts, les remplit, puis s'arrête : c'est normal.

▶️ Vérifier l'état des services :

```bash
docker compose ps -a
```

Dans la colonne `STATUS`, les services `proxy`, `api`, `db` et `stockage` doivent indiquer `Up`, et le service `preremplissage` doit indiquer `Exited (0)`.

▶️ Vérifier que l'API répond :

```bash
curl http://127.0.0.1:8080/api/sante
```

La réponse attendue est `{"service":"api-pignada","statut":"ok"}`.

▶️ Ouvrir la page de suivi des colis dans un navigateur, à l'adresse `http://127.0.0.1:8080`, et rechercher le colis `PGN-2026-0001`.

## Si un port est déjà utilisé

Si un autre programme utilise déjà l'un des ports `8080`, `8443` ou `8333` du poste, le démarrage échoue avec un message qui se termine par `port is already allocated`. Le message peut citer l'adresse `0.0.0.0` : c'est l'adresse utilisée par le programme qui occupe déjà le port, pas celle de Pignada, qui reste limitée à `127.0.0.1`.

▶️ Repérer le conteneur Docker qui occupe le port, par exemple `8080` :

```bash
docker ps --filter publish=8080
```

▶️ Si aucun conteneur n'apparaît, repérer le programme qui occupe le port :

```bash
sudo ss -ltnp 'sport = :8080'
```

On peut arrêter ce programme, ou choisir d'autres ports pour Pignada. Les ports sont réglés par trois variables, lues dans un fichier `.env` placé à la racine du dépôt.

| Variable | Port par défaut | Service |
|---|---|---|
| `PORT_HTTP` | `8080` | `proxy`, en HTTP |
| `PORT_HTTPS` | `8443` | `proxy`, en HTTPS |
| `PORT_S3` | `8333` | `stockage` |

▶️ Créer le fichier `.env` avec le port choisi, par exemple `8090`, puis relancer l'application :

```bash
echo "PORT_HTTP=8090" > .env
docker compose up -d
```

Dans toutes les commandes de ce document et du TP, on remplace alors le port par défaut par celui qu'on a choisi.

## Mettre à jour l'application

Si le formateur publie une mise à jour du dépôt de départ, un script arrête l'application, récupère les modifications depuis `upstream`, puis relance l'application en reconstruisant son image. Les données et le fichier `.env` sont conservés.

▶️ Enregistrer d'abord ses propres modifications par un commit, puis lancer le script depuis la racine du dépôt :

```bash
./scripts/mettre-a-jour.sh
```

Si une même ligne a été modifiée à la fois par soi et dans le dépôt de départ, Git signale un conflit. Le script annule alors la récupération, remet le dépôt dans son état d'avant et relance l'application telle qu'elle était. On fait ensuite le point avec `git status`, ou on demande de l'aide au formateur.

## Consulter les journaux

▶️ Afficher les messages d'un service, par exemple ceux de l'API :

```bash
docker compose logs api
```

---
# Utiliser l'API
---

## Les routes disponibles

Une route est une adresse de l'API qui déclenche une action précise. Les routes marquées « jeton » demandent d'être connecté : on obtient d'abord un jeton avec `/api/connexion`, puis on le joint à chaque requête dans l'en-tête `Authorization`.

| Méthode | Route | Accès | Rôle |
|---|---|---|---|
| `GET` | `/api/sante` | Libre | Indique si l'API fonctionne |
| `GET` | `/api/suivi?numero=...` | Libre | Suivi d'un colis par un client |
| `POST` | `/api/connexion` | Libre | Connexion d'un chauffeur ou d'un administrateur, renvoie un jeton |
| `GET` | `/api/livraisons` | Jeton | Livraisons du chauffeur connecté |
| `POST` | `/api/livraisons/<numero>/valider` | Jeton | Validation d'une livraison avec sa photo de preuve |
| `GET` | `/api/livraisons/<numero>/bon` | Jeton | Emplacement du bon de livraison dans le stockage objet |
| `GET` | `/api/admin/clients` | Jeton | Liste complète des clients, réservée aux administrateurs |

## Le compte de test

On dispose du compte d'un chauffeur pour tester l'application.

| Identifiant | Mot de passe | Rôle |
|---|---|---|
| `chauffeur.durand` | `Tournee-Landes-40` | Chauffeur |

## Exemples de requêtes

▶️ Suivre un colis :

```bash
curl "http://127.0.0.1:8080/api/suivi?numero=PGN-2026-0001"
```

▶️ Se connecter comme chauffeur et garder le jeton dans une variable :

```bash
JETON=$(curl -s -X POST http://127.0.0.1:8080/api/connexion \
  -H "Content-Type: application/json" \
  -d '{"identifiant":"chauffeur.durand","mot_de_passe":"Tournee-Landes-40"}' \
  | sed 's/.*"jeton":"\([^"]*\)".*/\1/')
echo "$JETON"
```

▶️ Afficher les livraisons du chauffeur :

```bash
curl http://127.0.0.1:8080/api/livraisons -H "Authorization: Bearer $JETON"
```

▶️ Valider une livraison en envoyant une photo (remplacer le numéro par celui d'une livraison qui n'est pas encore livrée) :

```bash
curl -X POST http://127.0.0.1:8080/api/livraisons/PGN-2026-0021/valider \
  -H "Authorization: Bearer $JETON" \
  -F "photo=@ma-photo.jpg"
```

---
# Arrêter et réinitialiser
---

## Arrêter l'application

▶️ Arrêter les conteneurs en conservant les données :

```bash
docker compose stop
```

▶️ Les redémarrer plus tard :

```bash
docker compose start
```

## Repartir de zéro

Les données sont conservées dans deux volumes Docker, `pignada_db-donnees` et `pignada_stockage-donnees`. Les supprimer efface toutes les modifications faites pendant le TP.

▶️ Supprimer les conteneurs et les volumes, puis relancer l'application avec des données neuves :

```bash
docker compose down --volumes
docker compose up -d --build
```

Le script `scripts/simuler-perte.sh` fait la même suppression après une confirmation : il sert à l'exercice sur la sauvegarde. On ne le lance qu'au moment où l'exercice le demande.
