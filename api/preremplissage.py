"""Préremplissage de Pignada Logistique : base de données et stockage objet.

Le script crée les tables, les comptes, les clients et les livraisons, puis
le compartiment du stockage objet avec les photos de preuve et les bons de
livraison scannés. Toutes les données sont fictives.

Le script ne remplit la base que si elle est vide : on peut le relancer sans
créer de doublons.
"""

import datetime
import json
import os
import random
import struct
import sys
import time
import zlib

import boto3
import psycopg
from botocore.exceptions import ClientError, EndpointConnectionError
from werkzeug.security import generate_password_hash

DATABASE_URL = os.environ["DATABASE_URL"]
S3_ENDPOINT = os.environ["S3_ENDPOINT"]
S3_BUCKET = os.environ.get("S3_BUCKET", "pignada-preuves")

random.seed(40)

SCHEMA = """
CREATE TABLE IF NOT EXISTS utilisateurs (
    id SERIAL PRIMARY KEY,
    identifiant TEXT UNIQUE NOT NULL,
    mot_de_passe_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('chauffeur', 'admin')),
    nom TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clients (
    id SERIAL PRIMARY KEY,
    nom TEXT NOT NULL,
    adresse TEXT NOT NULL,
    ville TEXT NOT NULL,
    telephone TEXT NOT NULL,
    courriel TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS livraisons (
    id SERIAL PRIMARY KEY,
    numero TEXT UNIQUE NOT NULL,
    client_id INTEGER NOT NULL REFERENCES clients(id),
    chauffeur_id INTEGER REFERENCES utilisateurs(id),
    statut TEXT NOT NULL,
    ville TEXT NOT NULL,
    date_prevue DATE NOT NULL,
    date_livraison TIMESTAMP,
    photo_cle TEXT,
    bon_cle TEXT
);
"""

UTILISATEURS = [
    ("admin", "pignada", "admin", "Service informatique"),
    ("chauffeur.durand", "Tournee-Landes-40", "chauffeur", "Julien Durand"),
    ("chauffeur.lafitte", "Tournee-Landes-41", "chauffeur", "Sophie Lafitte"),
    ("chauffeur.dupouy", "Tournee-Landes-42", "chauffeur", "Marc Dupouy"),
]

PRENOMS = ["Claire", "Thomas", "Nadia", "Pierre", "Lucie", "Hugo", "Emma", "Karim",
           "Manon", "Louis", "Inès", "Bastien", "Camille", "Antoine", "Léa", "Yanis",
           "Chloé", "Mathieu", "Sarah", "Olivier"]
NOMS = ["Bordes", "Lacoste", "Dubroca", "Larrieu", "Castaing", "Darrigade", "Labat",
        "Lamarque", "Ducasse", "Barrère", "Cazenave", "Daugreilh", "Lalanne",
        "Pédebosq", "Tauzin", "Labadie", "Garrouteigt", "Ducamp", "Lartigue", "Despax"]
RUES = ["rue des Pins", "avenue de l'Océan", "chemin des Arènes", "rue du Port",
        "allée des Chênes-Lièges", "rue de la Gemme", "avenue des Résiniers",
        "impasse des Bruyères", "route de la Lette", "rue des Échassiers"]
VILLES = ["Mont-de-Marsan", "Dax", "Mimizan", "Biscarrosse", "Soustons",
          "Capbreton", "Tarnos", "Aire-sur-l'Adour", "Morcenx", "Parentis-en-Born"]


def attendre(description, essai, tentatives=60):
    for numero in range(tentatives):
        try:
            return essai()
        except (psycopg.OperationalError, EndpointConnectionError, ClientError) as erreur:
            print(f"En attente {description} ({erreur.__class__.__name__})", flush=True)
            time.sleep(2)
    sys.exit(f"Pas de réponse {description}")


# ---------------------------------------------------------------------------
# Fabrication des fichiers fictifs (photo PNG et bon de livraison PDF)
# ---------------------------------------------------------------------------

def image_png(largeur, hauteur, couleur):
    """Photo fictive : un colis brun posé sur un fond uni."""
    lignes = bytearray()
    for y in range(hauteur):
        lignes.append(0)
        for x in range(largeur):
            dans_colis = largeur // 3 < x < 2 * largeur // 3 and hauteur // 3 < y < 4 * hauteur // 5
            scotch = dans_colis and abs(x - largeur // 2) < 4
            if scotch:
                lignes += bytes((222, 196, 140))
            elif dans_colis:
                lignes += bytes((150, 105, 60))
            else:
                lignes += bytes(couleur)

    def bloc(type_bloc, donnees):
        return (struct.pack(">I", len(donnees)) + type_bloc + donnees
                + struct.pack(">I", zlib.crc32(type_bloc + donnees) & 0xFFFFFFFF))

    entete = struct.pack(">IIBBBBB", largeur, hauteur, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + bloc(b"IHDR", entete)
            + bloc(b"IDAT", zlib.compress(bytes(lignes), 9)) + bloc(b"IEND", b""))


def pdf_texte(lignes):
    """Bon de livraison fictif : un PDF d'une page contenant quelques lignes de texte."""

    def echapper(texte):
        return texte.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    contenu = ["BT", "/F1 16 Tf", "60 780 Td", f"({echapper(lignes[0])}) Tj", "/F1 11 Tf"]
    for ligne in lignes[1:]:
        contenu += ["0 -22 Td", f"({echapper(ligne)}) Tj"]
    contenu.append("ET")
    flux = "\n".join(contenu).encode("cp1252")

    objets = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
        b"<< /Length " + str(len(flux)).encode() + b" >>\nstream\n" + flux + b"\nendstream",
    ]
    sortie = bytearray(b"%PDF-1.4\n")
    positions = []
    for numero, objet in enumerate(objets, start=1):
        positions.append(len(sortie))
        sortie += f"{numero} 0 obj\n".encode() + objet + b"\nendobj\n"
    debut_xref = len(sortie)
    sortie += f"xref\n0 {len(objets) + 1}\n0000000000 65535 f \n".encode()
    for position in positions:
        sortie += f"{position:010d} 00000 n \n".encode()
    sortie += (f"trailer\n<< /Size {len(objets) + 1} /Root 1 0 R >>\n"
               f"startxref\n{debut_xref}\n%%EOF\n").encode()
    return bytes(sortie)


# ---------------------------------------------------------------------------
# Base de données
# ---------------------------------------------------------------------------

def generer_donnees():
    clients = []
    for i in range(20):
        prenom, nom = PRENOMS[i], NOMS[i]
        ville = VILLES[i % len(VILLES)]
        clients.append((
            f"{prenom} {nom}",
            f"{random.randint(1, 120)} {random.choice(RUES)}",
            ville,
            f"06 39 98 {random.randint(0, 99):02d} {random.randint(0, 99):02d}",
            f"{prenom.lower()}.{nom.lower()}@example.org".replace("é", "e").replace("è", "e").replace("ï", "i"),
        ))
    aujourd_hui = datetime.date.today()
    livraisons = []
    for i in range(1, 41):
        client = random.randint(1, len(clients))
        chauffeur = 2 + (i % 3)
        decalage = random.randint(-20, 5)
        date_prevue = aujourd_hui + datetime.timedelta(days=decalage)
        if decalage < 0:
            statut = "livrée"
        elif decalage == 0:
            statut = "en cours de livraison"
        else:
            statut = "en préparation"
        livraisons.append((f"PGN-2026-{i:04d}", client, chauffeur, statut, date_prevue))
    return clients, livraisons


def preremplir_base():
    with psycopg.connect(DATABASE_URL) as base:
        base.execute(SCHEMA)
        deja_rempli = base.execute("SELECT count(*) FROM utilisateurs").fetchone()[0]
        if deja_rempli:
            print("La base contient déjà des données : on n'y touche pas", flush=True)
            return None
        for identifiant, mot_de_passe, role, nom in UTILISATEURS:
            base.execute(
                "INSERT INTO utilisateurs (identifiant, mot_de_passe_hash, role, nom) "
                "VALUES (%s, %s, %s, %s)",
                (identifiant, generate_password_hash(mot_de_passe), role, nom),
            )
        clients, livraisons = generer_donnees()
        for client in clients:
            base.execute(
                "INSERT INTO clients (nom, adresse, ville, telephone, courriel) "
                "VALUES (%s, %s, %s, %s, %s)", client)
        resultat = []
        for numero, client_id, chauffeur_id, statut, date_prevue in livraisons:
            ville = clients[client_id - 1][2]
            livree = statut == "livrée"
            photo = f"photos/{numero}.png" if livree else None
            bon = f"bons/{numero}.pdf" if livree else None
            date_livraison = (datetime.datetime.combine(date_prevue, datetime.time(10, 0))
                              + datetime.timedelta(minutes=random.randint(0, 420))) if livree else None
            base.execute(
                "INSERT INTO livraisons (numero, client_id, chauffeur_id, statut, ville, "
                "date_prevue, date_livraison, photo_cle, bon_cle) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (numero, client_id, chauffeur_id, statut, ville, date_prevue,
                 date_livraison, photo, bon),
            )
            if livree:
                resultat.append((numero, clients[client_id - 1], date_livraison,
                                 UTILISATEURS[chauffeur_id - 1][3]))
        print(f"Base remplie : {len(clients)} clients, {len(livraisons)} livraisons", flush=True)
        return resultat


# ---------------------------------------------------------------------------
# Stockage objet
# ---------------------------------------------------------------------------

def preremplir_stockage(livrees):
    s3 = boto3.client(
        "s3",
        endpoint_url=S3_ENDPOINT,
        aws_access_key_id=os.environ["S3_ACCESS_KEY"],
        aws_secret_access_key=os.environ["S3_SECRET_KEY"],
        region_name="us-east-1",
    )
    existants = [b["Name"] for b in attendre("du stockage objet", s3.list_buckets)["Buckets"]]
    if S3_BUCKET not in existants:
        s3.create_bucket(Bucket=S3_BUCKET)
        # Politique du compartiment : lecture et listage autorisés à tout le monde.
        politique = {
            "Version": "2012-10-17",
            "Statement": [{
                "Sid": "LectureParLesApplications",
                "Effect": "Allow",
                "Principal": "*",
                "Action": ["s3:GetObject", "s3:ListBucket"],
                "Resource": [f"arn:aws:s3:::{S3_BUCKET}", f"arn:aws:s3:::{S3_BUCKET}/*"],
            }],
        }
        s3.put_bucket_policy(Bucket=S3_BUCKET, Policy=json.dumps(politique))
        print(f"Compartiment {S3_BUCKET} créé", flush=True)

    if not livrees:
        return
    couleurs = [(120, 160, 110), (180, 180, 170), (110, 130, 160), (200, 190, 160)]
    for numero, client, date_livraison, chauffeur in livrees:
        s3.put_object(Bucket=S3_BUCKET, Key=f"photos/{numero}.png",
                      Body=image_png(320, 240, random.choice(couleurs)),
                      ContentType="image/png")
        bon = pdf_texte([
            "Pignada Logistique - Bon de livraison",
            f"Numéro de colis : {numero}",
            f"Destinataire : {client[0]}",
            f"Adresse : {client[1]}, {client[2]}",
            f"Téléphone : {client[3]}",
            f"Livré le : {date_livraison:%d/%m/%Y à %H:%M}",
            f"Chauffeur : {chauffeur}",
            f"Signature du destinataire : {client[0]} (signature manuscrite scannée)",
            "Document fictif créé pour l'entraînement",
        ])
        s3.put_object(Bucket=S3_BUCKET, Key=f"bons/{numero}.pdf", Body=bon,
                      ContentType="application/pdf")
    print(f"Stockage rempli : {len(livrees)} photos et {len(livrees)} bons de livraison", flush=True)


if __name__ == "__main__":
    livrees = attendre("de la base de données", preremplir_base)
    preremplir_stockage(livrees)
    print("Préremplissage terminé", flush=True)
