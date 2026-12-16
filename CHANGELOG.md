# Journal des versions

## 1.0.0 – 2026-12-16

Première version publique.

- Connexion à l'agence en ligne mon-compte.sogedo.fr (Azure AD B2C, code d'autorisation + PKCE), reconnexion automatique.
- Capteurs : index du compteur, consommation du dernier jour, moyenne 7 jours, consommation du mois, date du dernier relevé.
- Import de l'historique complet dans les statistiques à long terme (compatible tableau de bord Énergie), chaque jour à sa date réelle.
- Choix du contrat quand le compte en possède plusieurs ; contrats résiliés ignorés.
- Demande de reconnexion automatique si le mot de passe change.
- Correctif : les cookies de session B2C sont transmis sans guillemets (sinon SOGEDO répond par une page d'erreur HTML).
