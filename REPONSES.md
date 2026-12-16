# Réponses du TP 2 : sécurité des données et des applications

Application d'entraînement Pignada Logistique.
TP réalisé sous Windows, avec Git Bash et Docker Desktop. Les commandes du
sujet prévues pour un poste Linux (`tcpdump`, Trivy, BorgBackup, lecture directe
des volumes Docker) ont été adaptées pour cet environnement ; l'adaptation est
signalée dans l'exercice concerné.

---

## Exercice 1 : lancer l'application et repérer ses composants

| Service | Composant de Pignada | Données qu'il contient ou manipule | Adresse sur le poste | Volume |
|---|---|---|---|---|
| proxy | Frontal web (Nginx) devant l'API | Fait transiter toutes les requêtes (dont identifiants et mots de passe en HTTP), sans rien stocker | `http://127.0.0.1:8080` (HTTP), `8443` réservé à HTTPS | Aucun |
| api | Application de suivi et API des chauffeurs (Flask) | Traite les requêtes, vérifie les jetons, lit et écrit la base et le stockage ; ne stocke rien en propre | Interne au réseau Docker (`5000/tcp`), joignable seulement via `proxy` | Aucun |
| db | Base de données managée (PostgreSQL) | Clients (nom, adresse, téléphone, courriel = **données personnelles**), comptes utilisateurs et empreintes de mots de passe, historique des livraisons | Interne au réseau Docker (`5432/tcp`), joignable seulement par les autres conteneurs | `pignada_db-donnees` |
| stockage | Stockage objet compatible S3 (SeaweedFS) | Fichiers : photos de preuve de livraison et bons de livraison scannés (le bon contient nom, adresse, téléphone du client = **données personnelles**) | `http://127.0.0.1:8333` | `pignada_stockage-donnees` |

Seuls `db` et `stockage` conservent des données, donc eux seuls ont un volume.
`api` et `db` n'ont pas d'adresse publiée sur le poste : on ne les atteint qu'à
travers `proxy` (pour l'API) ou depuis les autres conteneurs (pour la base).

### Composants de l'architecture de Pignada non reproduits dans l'application

L'application ne reproduit que la partie Cloud (API, base managée, stockage
objet, frontal). Ne sont pas reproduits :

- l'**annuaire Active Directory** du siège ;
- l'**ERP** (commandes et facturation) ;
- le **serveur de fichiers** du siège ;
- la **messagerie en SaaS** ;
- le **tunnel VPN** entre le siège et le Cloud.

Le `preremplissage` n'est pas un composant de l'architecture : c'est un
utilitaire de mise en place, qui remplit la base et le stockage au premier
lancement puis s'arrête.

---

## Exercice 2 : exploiter les failles et les relier aux causes de vol de données

### Failles exploitées

- **Faille A — injection SQL (route `/api/suivi`).** La valeur `numero` est
  collée directement dans le texte de la requête SQL. Une apostrophe provoque
  une erreur de la base, et une instruction `UNION SELECT` permet d'extraire
  d'autres tables. L'extraction de `clients` a renvoyé noms, téléphones et
  adresses ; celle de `utilisateurs` a renvoyé les identifiants et les
  empreintes de mots de passe (hachés en `scrypt`) de tous les comptes, dont
  `admin`.
- **Faille B — stockage objet public.** `curl http://127.0.0.1:8333/pignada-preuves`
  liste le contenu du compartiment **sans aucune clé d'accès**, et chaque fichier
  (photos, bons de livraison) est téléchargeable directement.
- **Faille C — mot de passe d'administration trivial.** Le compte `admin` a pour
  mot de passe `pignada`, c'est-à-dire le nom de l'entreprise en minuscules,
  trouvé en quelques essais.
- **Faille D — route d'administration sans contrôle de rôle.** La route
  `/api/admin/clients` vérifie seulement que le jeton est valide, pas le rôle.
  Un jeton de chauffeur suffit donc à obtenir la liste complète des clients.

### Tableau d'analyse

| Faille | Données exposées | Cause (support de cours, p. 5) | Menace (séance précédente) |
|---|---|---|---|
| A | Toute la base : clients (nom, adresse, téléphone), identifiants et empreintes de mots de passe | Faille applicative (injection SQL) | M8 |
| B | Toutes les photos de preuve et tous les bons de livraison (nom, adresse, téléphone des clients) | Mauvaise configuration (stockage objet laissé public, type « bucket S3 ouvert ») | M7 |
| C | Accès administrateur complet à l'application | Authentification faible (mot de passe évident) | (voie d'accès à M6 / aux données clients) |
| D | Liste complète des clients (données personnelles) | Faille applicative / contrôle d'accès absent (élévation de privilèges) | M6 |

### Pourquoi le message d'erreur de l'apostrophe aide l'attaquant

En renvoyant le message brut de PostgreSQL, l'API confirme que la saisie est
insérée telle quelle dans une requête SQL (donc que la route est injectable) et
dévoile un fragment de la requête réelle (colonnes `numero, statut, ville,
date_prevue`, table `livraisons`). L'attaquant connaît ainsi le nombre et
l'ordre des colonnes à reproduire dans son `UNION SELECT`, ce qui lui évite de
tâtonner. Il faudrait renvoyer un message générique et journaliser le détail
côté serveur.

### Mesures contre la faille C (d'après la stratégie R2)

1. **Imposer la double authentification (MFA)** aux comptes d'administration,
   pour qu'un mot de passe seul ne suffise plus.
2. **Comptes nominatifs aux droits limités** plutôt qu'un compte `admin`
   générique partagé, et politique de mots de passe robustes (longueur,
   complexité, interdiction des mots évidents).
3. **Journaliser et alerter sur les connexions inhabituelles** (échecs répétés,
   horaires ou provenances anormaux), et limiter le nombre d'essais de connexion.

### Corrections appliquées

- Faille A : requête de `suivi` paramétrée (`%s` + valeur passée à part).
- Faille D : `admin_clients` vérifie `g.utilisateur["role"] == "admin"` et
  renvoie `403` sinon.
- Faille B : suppression de la politique qui rendait le compartiment public.
- Faille C : traitée par les mesures écrites ci-dessus (pas de correction de code
  demandée).

## Points à renforcer

<!-- Noter ici, au fil du TP, les notions restées floues, avec l'exercice et la
     page du support concernés. -->
