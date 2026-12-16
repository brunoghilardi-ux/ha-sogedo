# SOGEDO – Consommation d'eau pour Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/)
[![Validation](https://github.com/brunoghilardi-ux/ha-sogedo/actions/workflows/validate.yml/badge.svg)](https://github.com/brunoghilardi-ux/ha-sogedo/actions/workflows/validate.yml)
![Version](https://img.shields.io/github/v/release/brunoghilardi-ux/ha-sogedo)

Intégration Home Assistant **non officielle** qui récupère la consommation d'eau **télérelevée**
de votre compteur SOGEDO depuis l'agence en ligne [mon-compte.sogedo.fr](https://mon-compte.sogedo.fr/).

- 💧 Consommation **jour par jour**, index du compteur, moyenne et cumul du mois
- 📊 Historique complet importé dans les **statistiques** de Home Assistant, chaque jour rangé à sa vraie date
- ⚡ Compatible avec le **tableau de bord Énergie** (section *Consommation d'eau*)
- 🔐 Connexion avec vos identifiants de l'agence en ligne, reconnexion automatique

> Ce projet n'est ni développé ni soutenu par SOGEDO. Il utilise le portail client tel qu'un
> navigateur le fait ; il peut cesser de fonctionner si SOGEDO modifie son site.

---

## Sommaire

1. [Prérequis](#prérequis)
2. [Installation](#installation)
3. [Configuration](#configuration)
4. [Entités créées](#entités-créées)
5. [Tableau de bord Énergie](#tableau-de-bord-énergie)
6. [Exemples de cartes](#exemples-de-cartes)
7. [Fonctionnement et limites](#fonctionnement-et-limites)
8. [Dépannage](#dépannage)
9. [Confidentialité et sécurité](#confidentialité-et-sécurité)
10. [Désinstallation](#désinstallation)

Documentation technique détaillée : [docs/MISE_EN_OEUVRE.md](docs/MISE_EN_OEUVRE.md).

---

## Prérequis

| Élément | Détail |
|---|---|
| Home Assistant | 2025.4 ou plus récent (testé en 2026.2 et 2026.11) |
| Compte SOGEDO | Un espace client actif sur [mon-compte.sogedo.fr](https://mon-compte.sogedo.fr/) (e-mail + mot de passe) |
| Compteur | **Télérelevé**. Vérifiez dans l'agence en ligne, rubrique *Ma consommation* : la mention « Vous disposez d'un compteur TÉLÉRELEVÉ » doit apparaître. Sans télérelève, il n'y a pas de données quotidiennes. |
| Recorder | Activé (c'est le cas par défaut) |

## Installation

### Méthode 1 — HACS / Marketplace (recommandée)

L'intégration s'installe comme **dépôt personnalisé** :

1. Ouvrez **HACS** (ou **Paramètres → Marketplace** depuis Home Assistant 2026.11).
2. Menu **⋮ → Dépôts personnalisés** (*Add from link* dans le Marketplace).
3. Collez l'adresse `https://github.com/brunoghilardi-ux/ha-sogedo`, catégorie **Intégration**, puis **Ajouter**.
4. Recherchez **SOGEDO – Consommation d'eau** et cliquez sur **Télécharger**.
5. **Redémarrez Home Assistant**.

Ou en un clic :

[![Ouvrir dans HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=brunoghilardi-ux&repository=ha-sogedo&category=integration)

Les nouvelles versions apparaîtront ensuite automatiquement dans les mises à jour de Home Assistant.

### Méthode 2 — Installation manuelle

1. Téléchargez la dernière [version publiée](https://github.com/brunoghilardi-ux/ha-sogedo/releases).
2. Copiez le dossier `custom_components/sogedo` dans le dossier `config/custom_components/` de Home Assistant
   (avec l'app *Studio Code Server*, *File editor* ou *Samba*). Vous devez obtenir
   `config/custom_components/sogedo/manifest.json`.
3. Redémarrez Home Assistant.

## Configuration

1. **Paramètres → Appareils et services → Ajouter une intégration**, recherchez **SOGEDO**.

   [![Ajouter l'intégration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=sogedo)

2. Saisissez l'**adresse e-mail** et le **mot de passe** de l'agence en ligne SOGEDO.
3. Si votre compte possède plusieurs contrats ouverts, choisissez le compteur à suivre
   (adresse + numéro de compteur). Les contrats résiliés sont ignorés.
   Pour suivre un second compteur, ajoutez l'intégration une seconde fois.

Au premier démarrage, **tout l'historique disponible** depuis l'ouverture du contrat est importé
dans les statistiques. Les données sont ensuite actualisées **toutes les 6 heures**.

## Entités créées

Un appareil **« Compteur d'eau _numéro_ »** est créé avec :

| Entité | Unité | Description |
|---|---|---|
| `sensor.sogedo_eau_index` | m³ | Index du compteur au dernier relevé (`total_increasing`) |
| `sensor.sogedo_eau_dernier_jour` | L | Consommation du dernier jour **complet** (attribut `date`) |
| `sensor.sogedo_eau_moyenne_7j` | L | Moyenne quotidienne sur les 7 derniers jours complets |
| `sensor.sogedo_eau_mois` | m³ | Consommation du mois en cours (attributs `mois`, `jusqu_au`) |
| `sensor.sogedo_eau_dernier_releve` | horodatage | Date du dernier relevé transmis |

et une **statistique externe** `sogedo:eau_xxxxxxxxxxxx` (m³) contenant la consommation de chaque jour.
Son identifiant exact figure dans l'attribut `statistique_energie` de `sensor.sogedo_eau_index`.

> Les identifiants `sensor.sogedo_eau_*` sont fixes pour le premier contrat configuré.
> Un second contrat reçoit des identifiants générés automatiquement.

## Tableau de bord Énergie

**Paramètres → Tableaux de bord → Énergie → Consommation d'eau → Ajouter une source**, puis choisissez
**« Eau SOGEDO (compteur _numéro_) »**.

Choisissez bien la **statistique** et non le capteur d'index : la télérelève arrive avec 1 à 2 jours
de décalage, et seule la statistique range chaque consommation au jour où elle a eu lieu.

## Exemples de cartes

**Courbe des 30 derniers jours**

```yaml
type: statistics-graph
title: Eau – 30 derniers jours
entities:
  - entity: sogedo:eau_xxxxxxxxxxxx   # voir l'attribut statistique_energie
period: day
days_to_show: 30
chart_type: line
stat_types:
  - change
```

**Consommation par mois (barres)**

```yaml
type: statistics-graph
title: Eau par mois
entities:
  - sogedo:eau_xxxxxxxxxxxx
period: month
days_to_show: 365
chart_type: bar
stat_types:
  - change
```

**Tuiles**

```yaml
type: grid
columns: 2
square: false
cards:
  - type: tile
    entity: sensor.sogedo_eau_dernier_jour
    name: Dernier jour
  - type: tile
    entity: sensor.sogedo_eau_moyenne_7j
    name: Moyenne 7 jours
  - type: tile
    entity: sensor.sogedo_eau_mois
    name: Ce mois-ci
  - type: tile
    entity: sensor.sogedo_eau_index
    name: Index
```

**Alerte fuite (exemple d'automatisation)** : notification si la consommation d'une journée dépasse
le double de la moyenne.

```yaml
alias: Eau – consommation anormale
triggers:
  - trigger: state
    entity_id: sensor.sogedo_eau_dernier_jour
conditions:
  - condition: template
    value_template: >
      {{ states('sensor.sogedo_eau_dernier_jour') | float(0)
         > 2 * states('sensor.sogedo_eau_moyenne_7j') | float(9999) }}
actions:
  - action: notify.notify
    data:
      title: "💧 Consommation d'eau inhabituelle"
      message: >
        {{ states('sensor.sogedo_eau_dernier_jour') }} L le
        {{ state_attr('sensor.sogedo_eau_dernier_jour', 'date') }}
        (moyenne {{ states('sensor.sogedo_eau_moyenne_7j') }} L/j).
mode: single
```

## Fonctionnement et limites

- **Fréquence** : le compteur transmet une fois par jour ; l'intégration interroge le portail toutes les 6 heures.
- **Décalage** : un jour n'est comptabilisé qu'une fois le relevé du lendemain reçu (consommation complète).
  Le « dernier jour » est donc en général l'avant-veille.
- **Granularité** : quotidienne. Le portail ne fournit pas de données horaires.
- **Mises à jour du portail** : si SOGEDO modifie son site ou sa connexion, l'intégration peut cesser
  de fonctionner jusqu'à une nouvelle version. Ouvrez alors une [issue](https://github.com/brunoghilardi-ux/ha-sogedo/issues).

## Dépannage

| Symptôme | Cause probable / solution |
|---|---|
| « Adresse e-mail ou mot de passe refusé par SOGEDO » | Vérifiez vos identifiants en vous connectant sur mon-compte.sogedo.fr. Si la connexion fonctionne sur le site, activez les journaux détaillés (ci-dessous) et ouvrez une issue avec le message affiché. |
| « Aucun contrat ouvert » | Le compte n'a pas de contrat ouvert, ou tous sont déjà configurés. |
| Capteurs vides ou « inconnu » | Compteur non télérelevé, ou aucun relevé reçu depuis plusieurs jours. Vérifiez la rubrique *Ma consommation* du portail. |
| Demande de reconnexion | Le mot de passe a changé : cliquez sur **Reconfigurer** et saisissez le nouveau. |

**Journaux détaillés** — dans `configuration.yaml` :

```yaml
logger:
  default: warning
  logs:
    custom_components.sogedo: debug
```

ou, sans redémarrer : **Outils de développement → Actions → `logger.set_level`** avec
`custom_components.sogedo: debug`. Consultez ensuite **Paramètres → Système → Journaux**.

## Confidentialité et sécurité

- Vos identifiants sont enregistrés dans la configuration de Home Assistant (comme pour toute
  intégration à identifiants) et ne sont envoyés **qu'à SOGEDO** (`login.mon-compte.sogedo.fr`).
- Aucune donnée n'est transmise à un tiers ; le code est entièrement lisible dans ce dépôt.
- Les jetons d'accès sont conservés en mémoire uniquement.

## Désinstallation

1. **Paramètres → Appareils et services → SOGEDO → ⋮ → Supprimer**.
2. Supprimez l'intégration dans HACS (ou le dossier `custom_components/sogedo`) et redémarrez.
3. Facultatif : supprimez la statistique `sogedo:eau_…` dans **Outils de développement → Statistiques**.

## Contribuer

Les signalements et propositions sont les bienvenus via les
[issues](https://github.com/brunoghilardi-ux/ha-sogedo/issues). Les tests s'exécutent avec :

```bash
pip install -r requirements_test.txt
pytest tests -q
```

## Licence

[MIT](LICENSE) — © 2026 Bruno Ghilardi. Projet indépendant, sans lien avec SOGEDO.
