# Mise en œuvre technique

Ce document décrit le fonctionnement interne de l'intégration, sa structure et la façon de la maintenir
et de publier une nouvelle version. Pour l'installation côté utilisateur, voir le [README](../README.md).

## 1. Architecture

```
Home Assistant
└── custom_components/sogedo
    ├── config_flow.py   Assistant : identifiants → choix du contrat ; reconnexion
    ├── __init__.py      Création du client et du coordinateur par contrat
    ├── coordinator.py   Récupération toutes les 6 h + import des statistiques
    ├── sensor.py        5 capteurs exposés à partir des données du coordinateur
    ├── api.py           Client du portail : connexion Azure AD B2C + API JSON
    └── const.py         Adresses, identifiant client, intervalles
```

```
             ┌────────────────────── login.mon-compte.sogedo.fr (Azure AD B2C) ─────┐
 api.py ───▶ │ authorize → SelfAsserted → CombinedSigninAndSignup/confirmed → token │
             └──────────────────────────────────────────────────────────────────────┘
                 │ jeton d'accès (Bearer)
                 ▼
             mon-compte.sogedo.fr/api/…  ──▶  coordinator.py  ──▶  capteurs
                                                    └──────────────▶  statistiques (recorder)
```

## 2. Authentification

Le portail est une application web monopage (SPA) qui s'authentifie auprès d'**Azure AD B2C**
(politique personnalisée `B2C_1A_SIGNUP_SIGNIN`, domaine `login.mon-compte.sogedo.fr`).
L'intégration rejoue le flux du navigateur : **code d'autorisation + PKCE**.

| Étape | Requête | Détail |
|---|---|---|
| 1 | `GET /aelb2cprod.onmicrosoft.com/B2C_1A_SIGNUP_SIGNIN/oauth2/v2.0/authorize` | Paramètres OAuth2 + `code_challenge` (S256). La page renvoyée contient un bloc `SETTINGS` d'où l'on extrait `csrf`, `transId`, `hosts.tenant` et `hosts.policy`. B2C dépose ses cookies de session (`x-ms-cpim-*`). |
| 2 | `POST {tenant}/SelfAsserted?tx={transId}&p={policy}` | Formulaire `request_type=RESPONSE`, `signInName`, `password`, en-tête `X-CSRF-TOKEN`. Réponse JSON `{"status":"200"}` si les identifiants sont acceptés, sinon `{"status":"400","message":…}`. |
| 3 | `GET {tenant}/api/CombinedSigninAndSignup/confirmed?csrf_token=…&tx=…&p=…` | Redirection 302 vers `https://mon-compte.sogedo.fr/auth?code=…`. |
| 4 | `POST …/oauth2/v2.0/token` | `grant_type=authorization_code` + `code_verifier`. Le client B2C étant de type SPA, l'en-tête `Origin: https://mon-compte.sogedo.fr` est **obligatoire**. |

Le jeton d'accès (≈ 1 h) est renouvelé avec le jeton de rafraîchissement ; celui-ci, émis pour une
SPA, n'est valable que 24 h : au-delà, l'intégration refait automatiquement la connexion complète.

**Point d'attention — cookies** : les valeurs des cookies B2C contiennent `=`, `/` et `+`. Par défaut,
`aiohttp` les entoure de guillemets à l'envoi, ce que B2C refuse (il renvoie alors une page d'erreur
HTML au lieu du JSON de l'étape 2). La session de connexion utilise donc
`aiohttp.CookieJar(quote_cookie=False)`. Un test vérifie ce comportement.

## 3. API du portail

Toutes les requêtes portent `Authorization: Bearer <jeton>`.

| Endpoint | Usage |
|---|---|
| `GET /api/Contacts/GetContactsByEmail/{email}` | Identifiant du contact (`contactId`) |
| `GET /api/Contacts/getSubscriptions/{contactId}` | Contrats : `id`, `statusCode` (`Ouvert`/`Résilié`), `serialNumberCompteur`, `address` |
| `GET /api/Consumption/GetDailyMeterConsumption/{id}?startDate=AAAA, MM, JJ&endDate=…` | Relevés quotidiens sur une période |
| `GET /api/Consumption/GetAllConsumptionsMeter/{id}` | Historique complet (utilisé au premier lancement) |

Un relevé quotidien a la forme :

```json
{"isIndexValueAvailable": true, "indexValue": 136.822,
 "consumptionValue": 0.255, "consumptionLiterValue": 255,
 "indexDate": "2026-12-01T00:00:00Z"}
```

`indexValue` est l'index au début du jour et `consumptionValue` la consommation de ce jour
(= index du lendemain − index du jour).

## 4. Traitement des données

- **Fenêtre** : à chaque actualisation (6 h), les 45 derniers jours sont lus.
- **Jours complets** : un jour n'est retenu que si le relevé du lendemain existe, sinon sa
  consommation est partielle.
- **Statistiques** : chaque jour complet devient une ligne de statistique externe
  `sogedo:eau_<12 premiers caractères de l'id du contrat>` à **minuit local du jour concerné**,
  avec `sum` cumulée (m³). L'import reprend après la dernière ligne enregistrée
  (`get_last_statistics`) : pas de doublon, la somme continue.
- **Premier lancement** : sans statistique existante, l'historique complet du contrat est importé.
- **Capteurs** : calculés à partir des jours complets (dernier jour, moyenne des 7 derniers,
  cumul du mois du dernier jour connu) et du dernier index reçu.

## 5. Erreurs et reconnexion

| Situation | Comportement |
|---|---|
| Identifiants refusés pendant l'assistant | Message « Adresse e-mail ou mot de passe refusé » |
| Identifiants refusés pendant le fonctionnement | `ConfigEntryAuthFailed` → Home Assistant propose une **reconnexion** |
| Portail indisponible, erreur réseau | `UpdateFailed` → nouvel essai à l'actualisation suivante |
| HTTP 401 sur l'API | Le jeton est jeté et la connexion refaite une fois |

## 6. Tests

Les tests (`tests/`) démarrent un vrai Home Assistant de test (`pytest-homeassistant-custom-component`)
relié à un **faux portail SOGEDO** (`tests/fake_sogedo.py`) qui reproduit B2C (PKCE, CSRF, cookies,
redirections) et l'API. Ils couvrent :

- l'assistant complet (connexion, choix du contrat, contrats résiliés exclus) ;
- le refus d'un mauvais mot de passe ;
- les valeurs des capteurs et l'import de l'historique dans les statistiques ;
- l'ajout d'un seul jour le lendemain, sans doublon ni rupture de la somme ;
- la reconnexion après changement de mot de passe ;
- la transmission des cookies B2C sans guillemets.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt
pytest tests -q
```

La CI GitHub (`.github/workflows/validate.yml`) exécute à chaque push : **hassfest** (validation
Home Assistant), **HACS action** (validation du dépôt) et les tests.

## 7. Publier une nouvelle version

1. Modifier le code et ajouter une entrée dans `CHANGELOG.md`.
2. Incrémenter `version` dans `custom_components/sogedo/manifest.json` (ex. `1.0.1`).
3. Vérifier que les tests passent.
4. Committer et pousser, puis créer une **release GitHub** avec un tag identique à la version :

   ```bash
   git tag v1.0.1
   git push origin main --tags
   gh release create v1.0.1 --title "v1.0.1" --notes-file CHANGELOG.md
   ```

HACS / Marketplace détecte la release et propose la mise à jour aux utilisateurs.

## 8. Pistes d'évolution

- Ajout au catalogue officiel HACS (dépôt `hacs/default`) une fois la version stabilisée.
- Icône de marque (dépôt `home-assistant/brands`).
- Traductions supplémentaires.
- Capteur binaire « fuite probable » basé sur les alertes du portail (`/api/Consumption/GetLastYearAlerts`).
