## Équipe

- Sofiane SALMI
- Ishwer VARMA

# INF349 - Projet de session - Partie 1

Application Web Flask pour la gestion de commandes Internet.

## Prérequis

- Python 3.6+
- pip

## Installation

```bash
pip install -r requirements.txt
```

## Initialisation de la base de données

```bash
FLASK_DEBUG=True FLASK_APP=inf349 flask init-db
```

Pour PowerShell :

```powershell
$env:FLASK_DEBUG="True"
$env:FLASK_APP="inf349"
flask init-db
```

OU :

```powershell
$env:FLASK_DEBUG="True"
$env:FLASK_APP="inf349"
python -m flask init-db
```

Cette commande :

1. Crée les tables SQLite (`orders.db`)
2. Récupère les produits depuis `https://dimensweb.uqac.ca/~jgnault/shops/products/`

## Lancement de l'application

```bash
FLASK_DEBUG=True FLASK_APP=inf349 flask run
```

Pour PowerShell :

```powershell
$env:FLASK_DEBUG="True"
$env:FLASK_APP="inf349"
flask run
```

Ou :

```powershell
$env:FLASK_DEBUG="True"
$env:FLASK_APP="inf349"
python -m flask run
```

Au lancement, l'application récupère automatiquement les produits du service distant.

## Tests

```bash
pytest tests.py -v
```

## API REST

### GET /

Retourne la liste de tous les produits.

### POST /order

Crée une nouvelle commande.

```json
{ "product": { "id": 1, "quantity": 2 } }
```

### GET /order/<id>

Récupère une commande existante.

### PUT /order/<id>

- Avec `"order"` : met à jour email et informations d'expédition
- Avec `"credit_card"` : effectue le paiement

## Structure du projet

```
inf349/
├── inf349.py         # Application Flask principale
├── models.py         # Modèles Peewee (ORM)
├── tests.py          # Tests unitaires, fonctionnels et d'intégration
├── requirements.txt  # Dépendances Python
└── README.md
```

## Calcul des taxes par province

| Province | Taxe |
| -------- | ---- |
| QC       | 15%  |
| ON       | 13%  |
| AB       | 5%   |
| BC       | 12%  |
| NS       | 14%  |

## Calcul des frais d'expédition

| Poids total   | Prix |
| ------------- | ---- |
| Moins de 500g | 5$   |
| 500g à 2kg    | 10$  |
| 2kg et plus   | 25$  |
