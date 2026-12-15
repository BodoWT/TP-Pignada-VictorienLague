# Schéma d'architecture

`architecture.json` est la source du schéma publié dans `api/static/architecture.html`. Il est produit avec l'outil Archify.

Pour le régénérer après une modification, depuis la racine du dépôt :

```bash
node <chemin-archify>/bin/archify.mjs finalize architecture docs/architecture/architecture.json .archify/architecture/architecture.html --repo-root . --quality showcase
cp .archify/architecture/architecture.html api/static/architecture.html
```
