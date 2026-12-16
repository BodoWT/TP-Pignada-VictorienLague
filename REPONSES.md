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

## Exercice 5 : identifier les vulnérabilités par un scan

> **Adaptation Windows.** Trivy n'est pas installé : le scan a été fait avec
> l'image Docker officielle `aquasec/trivy:latest` (méthode prévue en annexe 1),
> en montant le socket Docker.

### Nombre de vulnérabilités par niveau de gravité

| Source | CRITICAL | HIGH | MEDIUM | LOW | Total |
|---|---|---|---|---|---|
| Système (Alpine 3.18.6) | 3 | 8 | 15 | 12 | 38 |
| Bibliothèques Python (pip, setuptools, wheel) | 0 | 3 | 6 | 2 | 11 |

### Avertissement « This OS version is no longer supported by the distribution »

L'image de base est construite sur **Alpine 3.18.6**, une version qui n'est plus
maintenue par la distribution. Concrètement, Alpine **ne publie plus de correctifs
de sécurité** pour cette version : les failles découvertes dans ses paquets
système (OpenSSL, expat, krb5, musl, sqlite…) **ne seront jamais corrigées** tant
qu'on reste sur cette base. Le nombre de vulnérabilités ne peut donc
qu'augmenter avec le temps. La seule vraie correction est de **changer d'image de
base** pour une version maintenue (objet de l'exercice 7).

---

## Exercice 6 : veille de sécurité et priorisation avec le score CVSS

### Trois vulnérabilités choisies

| CVE | Composant touché | Score CVSS (NVD) | Vecteur CVSS | Version corrigée | Utilisé par l'API de Pignada ? | Priorité retenue |
|---|---|---|---|---|---|---|
| CVE-2024-45491 | libexpat (parseur XML, système) | 9.8 (critique) | `AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H` | 2.6.3-r0 | Indirectement (boto3 lit des réponses XML du stockage S3), mais l'attaquant ne contrôle pas ce flux | Moyenne |
| CVE-2024-6119 | OpenSSL `libcrypto3` / `libssl3` | 7.5 (importante) | `AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:H` | 3.1.7-r0 | OpenSSL est présent, mais la faille se déclenche en vérifiant un certificat TLS d'un serveur distant ; or l'API joint le stockage en HTTP, sans vérification de certificat | Faible à moyenne |
| CVE-2024-6345 | setuptools (bibliothèque Python) | 8.8 (importante) | `AV:N/AC:L/PR:N/UI:R/S:U/C:H/I:H/A:H` | 70.0.0 | Non : `setuptools` sert à l'installation des paquets, pas à l'exécution de l'API ; la faille exige d'appeler une fonction de téléchargement avec une URL malveillante | Faible |

### Comparaison gravité Trivy / score CVSS de la NVD

- CVE-2024-45491 : Trivy **CRITICAL**, NVD **9.8** → cohérent (9–10 = critique).
- CVE-2024-6119 : Trivy **HIGH**, NVD **7.5** → cohérent (7–8,9 = importante).
- CVE-2024-6345 : Trivy **HIGH**, score **8.8** → cohérent.

Les écarts éventuels viennent de la **source du score**. Trivy affiche souvent la
gravité attribuée par l'éditeur de la distribution (Alpine) ou par une autre base,
tandis que la NVD publie son propre score CVSS. Un éditeur peut coter une faille
plus bas que la NVD (exemple : Red Hat donne 7.5 à CVE-2024-45491 et 5.9 à
CVE-2024-6119, au lieu de 9.8 et 7.5) parce qu'il évalue l'impact **dans le
contexte réel** de son paquet (mode de compilation, options activées), ce qui peut
réduire la gravité effective.

### Pourquoi un score élevé peut être moins prioritaire chez Pignada

Le score CVSS de base mesure la dangerosité **en général**, mais le groupe de
métriques **Environnement et contexte** (support applications, p. 11) permet de
l'ajuster à une installation précise. Chez Pignada :

- **CVE-2024-6345** (setuptools, 8.8) a un score élevé, mais `setuptools` **n'est
  pas utilisé à l'exécution** de l'API et n'est exposé à aucune entrée d'attaquant
  : le risque réel est très faible.
- À l'inverse, une faille exploitable **à distance, sans authentification et sans
  interaction** sur un composant réellement exposé (par exemple une faille
  réseau de l'API) serait bien plus prioritaire, même à score égal ou inférieur.

La priorité se décide donc en croisant le score **et** le contexte :
exposition réelle, utilisation effective du composant, et valeur des données
protégées.

---

## Exercice 7 : appliquer le correctif, vérifier et documenter

### Fiche de correction

**Ce qui a été corrigé.** Image de base de l'API :
`python:3.11-alpine3.18` (Alpine 3.18.6, non maintenue) →
`python:3.14-alpine` (Alpine **3.25.1**, Python **3.14.11**).
Un seul fichier modifié : la ligne `FROM` de `api/Dockerfile`.

**Pourquoi le correctif était nécessaire.** L'ancienne base n'était plus
maintenue : ses failles système ne recevaient plus de correctifs. Le scan
initial comptait **38 vulnérabilités système**, dont 3 critiques
(ex. CVE-2024-45491 sur libexpat, CVSS 9.8) et 8 importantes
(ex. CVE-2024-6119 sur OpenSSL, CVSS 7.5).

**Vérification — avant / après :**

| Source | Avant (3.18.6) | Après (3.25.1) |
|---|---|---|
| Système (Alpine) | 38 (3C / 8H / 15M / 12L) | **0** |
| Python | 11 (0C / 3H / 6M / 2L) | **3** (0C / 1H / 1M / 1L) |

L'avertissement « This OS version is no longer supported » a disparu. Tests
fonctionnels refaits après reconstruction, tous OK : `/api/sante` (200), suivi de
`PGN-2026-0001` (200), et les corrections de l'exercice 2 toujours actives —
injection renvoie 404, route admin avec jeton chauffeur renvoie 403, stockage
objet renvoie `AccessDenied`.

**Vulnérabilités restantes.** 3 vulnérabilités, toutes dans **`setuptools`
70.3.0** (CVE-2025-47273 HIGH, CVE-2026-59890 MEDIUM, une LOW). `setuptools` est
un outil d'**installation** de paquets, pas utilisé à l'exécution de l'API : le
risque réel est faible. Décision : les corriger en épinglant une version récente
de `setuptools` dans l'image (ou en la mettant à jour au build), sans urgence.

**Amélioration continue — deux mesures pour que l'image ne vieillisse plus sans
qu'on le remarque :**

1. **Scan automatique dans la chaîne CI/CD** (ex. Trivy à chaque construction
   d'image), qui échoue le build si des vulnérabilités critiques apparaissent.
2. **Reconstruction périodique planifiée** (« patch window ») avec une base
   suivie, et surveillance des bulletins/CVE des composants utilisés, pour
   appliquer les correctifs avant qu'ils ne s'accumulent.

---

## Exercice 8 : sauvegarder et restaurer les données

> **Adaptation Windows.** BorgBackup n'est pas installé et les volumes Docker ne
> sont pas accessibles directement sur le disque (ils sont dans la VM de Docker
> Desktop). Les commandes `borg` ont donc été lancées dans un conteneur Alpine
> (`apk add borgbackup`) qui **monte le volume** (`-v pignada_stockage-donnees:/volume`)
> et le dépôt Borg. Le dépôt Borg et le dump PostgreSQL sont stockés **hors des
> conteneurs**, sur le disque du poste, pour survivre à `docker compose down
> --volumes`. La phrase de passe Borg est passée par la variable
> `BORG_PASSPHRASE` au lieu d'une saisie interactive. Deux écarts à noter par
> rapport au sujet : (1) le dépôt Borg doit être monté en **lecture-écriture**
> même pour `borg extract` (Borg y pose un verrou) ; (2) pour SeaweedFS, il faut
> restaurer dans un volume **vierge avant tout démarrage** du service, sinon le
> service initialise un état vide qui masque les données restaurées.

### Déroulé

1. Témoin `PGN-2026-0021` validé **avant** la sauvegarde.
2. Sauvegarde : `pg_dump` de la base + archive Borg `pignada-1` du volume de
   stockage (79 fichiers).
3. Témoin `PGN-2026-0027` validé **après** la sauvegarde.
4. Perte totale simulée (`simuler-perte.sh`, confirmation `PERTE`) : les deux
   volumes sont supprimés.
5. Restauration : volume de stockage réextrait depuis Borg (69 objets restaurés),
   base restaurée depuis le dump (`pg_restore --clean --if-exists`).

### Réponses

**Statut des deux témoins après restauration, et pourquoi.**

- `PGN-2026-0021` → **livrée**. Elle a été validée **avant** la sauvegarde :
  son statut et sa photo de preuve étaient donc dans le dump et dans l'archive
  Borg. La restauration la retrouve intacte.
- `PGN-2026-0027` → **en préparation** (son état d'origine). Elle a été validée
  **après** la sauvegarde : cette modification n'a jamais été sauvegardée. La
  restauration ramène la dernière image connue, sans cette validation : la
  donnée est **définitivement perdue**.

**Lien entre fréquence des sauvegardes et RPO.** Le RPO est la quantité maximale
de données qu'on accepte de perdre, mesurée en temps. L'exercice le montre
concrètement : tout ce qui a été fait **entre la dernière sauvegarde et la perte**
(la validation de `PGN-2026-0027`) est irrécupérable. Plus les sauvegardes sont
**fréquentes**, plus cette fenêtre de perte est courte, donc plus le RPO est
**petit**. Un RPO d'une heure impose des sauvegardes au moins toutes les heures ;
un RPO proche de zéro impose une réplication quasi continue.

**Règle 3-2-1 et placement des copies chez Pignada.** La règle 3-2-1
(support applications, p. 30-33) recommande : **3 copies** des données, sur
**2 supports** de types différents, dont **1 copie hors site / hors ligne**. Ici,
le dépôt Borg est sur le **même poste** que les données : une panne disque, un
vol ou un rançongiciel détruirait les deux d'un coup — c'est exactement ce que la
règle interdit. Chez Pignada, il faudrait garder une copie sur le poste/serveur
pour la restauration rapide, une deuxième sur un support distinct (NAS, stockage
objet d'un autre fournisseur), et une troisième **hors site et hors ligne**
(stockage immuable ou support déconnecté), isolée pour résister aux rançongiciels.

**Pourquoi la sauvegarde est chiffrée, et perte de la phrase de passe.** Une
sauvegarde contient toutes les données sensibles (clients, preuves de livraison) :
si elle n'était pas chiffrée, quiconque met la main dessus (support volé, copie
hors site mal protégée) lirait tout. Le chiffrement (`borg init
--encryption=repokey`) garantit la **confidentialité** même hors de
l'infrastructure. En contrepartie, la phrase de passe devient indispensable :
si elle est **perdue**, le dépôt est **définitivement illisible** — il n'existe
aucun moyen de récupérer les données. La phrase de passe doit donc être conservée
dans un gestionnaire de secrets sûr, séparément des sauvegardes.

---

## Points à renforcer

<!-- Noter ici, au fil du TP, les notions restées floues, avec l'exercice et la
     page du support concernés. -->
- Chiffrement hybride et gestion des clés par un KMS (support données, p. 20, 21,
  32) : notions lues mais non pratiquées dans le TP.
