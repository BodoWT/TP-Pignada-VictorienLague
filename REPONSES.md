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

---

## Exercice 3 : chiffrer et signer un bon de livraison

Manipulations faites sur le bon `PGN-2026-0003.pdf` téléchargé à l'exercice 2
(conservé hors du dépôt). Les deux rôles (Pignada et client) ont été joués sur
le même poste.

### Chiffrement symétrique AES-256

- Chiffrement réussi (`openssl enc -aes-256-cbc -pbkdf2 -iter 600000 -salt`) :
  le fichier `.enc` commence par `Salted__` suivi d'octets illisibles.
- Déchiffrement avec le bon mot de passe : `cmp` ne renvoie rien, le fichier
  restauré est **identique** à l'original.
- Déchiffrement avec un mauvais mot de passe : message **`bad decrypt`**.

**Échange du mot de passe (confidentialité).** Le mot de passe doit passer par
un **canal différent** de celui du fichier : par exemple le fichier chiffré par
courriel et le mot de passe par téléphone, SMS ou une messagerie sécurisée
distincte. L'envoyer dans le même courriel que le fichier ruine la protection :
quiconque intercepte ou accède au courriel obtient à la fois le fichier chiffré
**et** la clé pour le lire ; le chiffrement ne sert alors plus à rien. C'est la
limite du chiffrement symétrique vue en cours (p. 13) : le partage de la clé
exige un canal sûr.

### Signature numérique RSA

- Paire de clés RSA 3072 bits générée, clé publique extraite.
- Signature SHA-256 du bon avec la clé privée.
- Vérification avec la clé publique sur l'original : **`Verified OK`**.
- Vérification sur une copie où un seul caractère a été ajouté :
  **`Verification failure`**.
- Les empreintes SHA-256 des deux fichiers sont totalement différentes.

**Pourquoi la vérification échoue pour un seul caractère ajouté.** La signature
ne porte pas sur le fichier entier mais sur son **empreinte SHA-256**. Une
fonction de hachage a un effet d'avalanche : la moindre modification, même d'un
octet, change radicalement l'empreinte (voir les deux hachages, entièrement
distincts). L'empreinte recalculée lors de la vérification ne correspond donc
plus à celle contenue dans la signature, et la vérification échoue. C'est ce qui
garantit l'**intégrité** (menace M4 : photo/preuve remplacée en chemin).

**Pourquoi la signature prouve l'origine, et le vol de la clé privée.** Seule
Pignada détient la clé privée ; la signature n'a pu être produite qu'avec elle,
et la clé publique permet à tout le monde de le vérifier sans pouvoir signer.
Cela prouve l'**authenticité** (le bon vient bien de Pignada) et apporte la
**non-répudiation** (Pignada ne peut pas nier l'avoir émis : menace M5, livraison
contestée). Si la clé privée était **volée**, l'attaquant pourrait signer de faux
bons au nom de Pignada, impossibles à distinguer des vrais : toutes les garanties
d'authenticité et de non-répudiation s'effondrent. Il faudrait révoquer la clé,
en générer une nouvelle et rediffuser la clé publique.

---

## Exercice 4 : passer l'API de HTTP à HTTPS

> **Adaptation Windows.** `tcpdump` n'existe pas en natif : les captures ont été
> faites avec `tcpdump` dans un conteneur Alpine partageant le réseau du proxy
> (`--net container:pignada-proxy-1`). De plus, le `curl` de Git Bash utilise le
> moteur **Schannel**, qui ignore `--cacert` (il n'utilise que le magasin de
> certificats de Windows) : la vérification `--cacert` a donc été faite avec
> `openssl s_client` et avec un `curl` dans un conteneur Linux. Le résultat est
> identique à celui attendu par le sujet.

### Observation des échanges HTTP

| Requête | Méthode | Code | Signification |
|---|---|---|---|
| `/api/sante` | GET | 200 | OK, la ressource répond normalement |
| `/inexistant` | GET | 404 | Not Found, la ressource n'existe pas |
| `/api/admin/clients` (sans jeton) | GET | 401 | Unauthorized, authentification requise et absente |
| `/api/connexion` (mauvais mot de passe) | POST | 401 | Unauthorized, identifiants refusés |

**Capture réseau en HTTP :** le mot de passe `Tournee-Landes-40` a été retrouvé
**en clair** dans le corps de la requête capturée
(`{"identifiant":"chauffeur.durand","mot_de_passe":"Tournee-Landes-40"}`). C'est
la menace M2 : toute personne sur le chemin réseau peut lire ces données.

### Mise en place de HTTPS

Autorité de certification locale (`ca.key` / `ca.crt`), clé et demande du serveur
(`pignada.key` / `pignada.csr`), certificat serveur signé par l'autorité pour 90
jours avec les SAN `pignada.local`, `localhost`, `127.0.0.1`. Bloc `server` HTTPS
ajouté à `proxy/conf.d/pignada.conf` (`listen 443 ssl`). `nginx -t` renvoie
`test is successful`, puis rechargement.

**Capture réseau en HTTPS :** après rejeu de la connexion sur le port 443, le mot
de passe est **introuvable** dans la capture : le trafic est chiffré par TLS.

### Réponses

**Version de TLS et suite de chiffrement.** La version négociée est **TLS 1.3**,
avec la suite **`TLS_AES_256_GCM_SHA384`**. Cette suite désigne les algorithmes
retenus pour la session : chiffrement symétrique **AES 256 bits en mode GCM**
(qui assure confidentialité et intégrité) et fonction de hachage **SHA-384** pour
les empreintes. `Verify return code: 0 (ok)` confirme que le certificat est validé
par l'autorité.

**Pourquoi curl refuse le certificat de Pignada sans `--cacert`, alors que le
navigateur accepte celui de cyber.gouv.fr sans rien demander.** Le certificat de
Pignada est signé par une autorité **que l'on a créée soi-même** : personne ne la
connaît ni ne lui fait confiance par défaut. Il faut donc indiquer explicitement
à curl de faire confiance à `ca.crt` (option `--cacert`), sinon il refuse. Le
certificat de cyber.gouv.fr, lui, est signé par une **autorité publique reconnue**
(ici HARICA — Greek Universities Network, certificat valable du 13/11/2026 au
31/05/2027), déjà présente dans la liste des autorités de confiance du navigateur
et du système. La chaîne de confiance remonte jusqu'à une racine connue, donc
aucune intervention n'est nécessaire.

**Pourquoi `ca.key` ne devrait jamais rester sur le même serveur que les
certificats qu'elle signe.** `ca.key` est la clé privée de l'autorité : elle
permet de **signer de nouveaux certificats** au nom de l'autorité. Si un attaquant
compromet le serveur et vole cette clé, il peut fabriquer des certificats valides
pour **n'importe quel nom de domaine**, et se faire passer pour n'importe quel
service de confiance (attaque de l'intercepteur). La clé de l'autorité doit donc
être conservée hors ligne, sur un poste isolé ou un module matériel (HSM),
séparément des serveurs qui exposent les certificats. Dans ce dépôt, toutes les
clés privées (`*.key`) sont d'ailleurs exclues par `.gitignore`.

---

## Points à renforcer

<!-- Noter ici, au fil du TP, les notions restées floues, avec l'exercice et la
     page du support concernés. -->
- Chiffrement hybride et gestion des clés par un KMS (support données, p. 20, 21,
  32) : notions lues mais non pratiquées dans le TP.
