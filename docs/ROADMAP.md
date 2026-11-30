# 60 améliorations proposées pour Job Hunter

Job Hunter doit permettre à un candidat de passer de l'installation à une première offre pertinente, puis de retrouver facilement les candidatures et relances qu'il doit traiter. Les priorités ci-dessous sont des propositions à réviser à partir des installations réelles et des retours des contributeurs.

| Horizon | Résultat visé | Point de contrôle |
| --- | --- | --- |
| **P0 · Maintenant** | Installer, démarrer et mettre à jour l'application avec ses données personnelles intactes. | Tester chaque installateur sur une machine propre. Réinstaller avec un profil de test et comparer les données avant et après. |
| **P1 · Ensuite** | Trouver les offres utiles plus vite et traiter les échéances depuis le tableau de bord. | Faire essayer les parcours à cinq utilisateurs et mesurer les offres pertinentes parmi les dix premières et le temps pour retrouver une relance. |
| **P2 · Plus tard** | Étendre les distributions et les usages les plus demandés. | Prioriser un pilote à la fois, selon les retours et la disponibilité d'une personne pour maintenir la fonctionnalité. |

Avant chaque préversion, le mainteneur peut consacrer environ un tiers de l'effort à la fiabilité et aux incidents. Les ajouts P1 dépendent d'une installation fiable. Les ajouts P2 restent conditionnés aux retours et au coût de maintenance.

## P0 · Installation, sécurité et intégrité des données

En préversion 0.1.2, l'import de l'ancien suivi, les références portables des packs, la sauvegarde chiffrée, le contrôle des hôtes et le verrouillage des écritures de candidatures sont disponibles. Le suivi accepte une échéance personnalisée et l'export d'agenda couvre les relances. La page Rapports propose un diagnostic sans données de candidature. Les résultats des sources sont conservés et le mode démo propose un profil fictif temporaire.

1. Signer l'installateur Windows avec Authenticode et vérifier sa signature en CI.
2. Notariser et agrafer les images disque macOS avant leur diffusion publique.
3. Publier les installateurs validés dans GitHub Releases avec des notes de version.
4. Produire un inventaire des dépendances embarquées (SBOM) pour chaque installateur.
5. Tester les mises à niveau d'une version installée à la suivante, avec un profil existant.
6. Ajouter un assistant pour importer les données d'une ancienne installation depuis les sources.
7. Remplacer les chemins absolus des packs par des références portables entre machines.
8. Fournir une sauvegarde chiffrée des candidatures et une restauration avec aperçu.
9. Stocker les secrets Telegram dans le trousseau natif du système.
10. Vérifier systématiquement l'en-tête `Host` de l'interface locale et tester les requêtes d'origine non autorisée.
11. Coordonner les écritures de la collecte et du tableau de bord pour éviter de perdre une modification concurrente.
12. Migrer progressivement l'état des offres et des candidatures de CSV et JSON vers SQLite.

## P1 · Configuration et quotidien

13. Guider le premier démarrage jusqu'à un scan d'exemple réussi.
14. Rendre les compétences et critères du profil modifiables depuis l'interface.
15. Enregistrer plusieurs profils de recherche, par exemple CDI, freelance et mobilité.
16. Proposer un choix simple de langue entre le français et l'anglais.
17. Ajouter une commande visible pour ouvrir le dossier utilisateur.
18. Ajouter un menu natif pour ouvrir, relancer ou quitter le tableau de bord.
19. Rendre les erreurs de configuration compréhensibles et indiquer le champ à corriger.
20. Permettre la planification par le Planificateur de tâches Windows, `launchd` sous macOS et `systemd` sous Linux.
21. Afficher la progression d'un scan par source avec une action d'annulation.
22. Améliorer la navigation au clavier et tester les parcours avec un lecteur d'écran.

## P1 · Sources, recherche et pertinence

23. Autoriser l'ajout d'un flux RSS depuis l'interface avec un test immédiat.
24. Afficher le dernier succès et la cause du dernier échec pour chaque source.
25. Permettre d'activer ou de suspendre une source individuellement.
26. Dédupliquer les republications d'une même annonce sur plusieurs sites.
27. Normaliser les salaires, devises et unités de rémunération.
28. Distinguer télétravail intégral, hybride et présentiel dans les filtres.
29. Détecter les contraintes de fuseau horaire et de présence géographique.
30. Afficher et filtrer les mentions de visa et de relocalisation.
31. Donner un retour « pertinente » ou « hors sujet » pour ajuster le classement.
32. Mettre en place un jeu d'offres de référence pour mesurer les régressions du classement.

## P1 · Candidatures et rapports

33. Ajouter une vue Kanban avec déplacements accessibles au clavier.
34. Permettre de définir une date de relance propre à une candidature.
35. Afficher la chronologie des changements de statut et des relances.
36. Permettre l'ajout manuel d'une offre par URL ou en saisie libre.
37. Ajouter des étiquettes personnelles et des actions groupées sur les offres.
38. Détecter les offres expirées et proposer leur archivage.
39. Ajouter des modèles de brouillons par langue et type de contrat.
40. Associer plusieurs variantes de CV aux profils de recherche.
41. Autoriser un export d'agenda `.ics` des entretiens et des relances.
42. Personnaliser les colonnes des exports et proposer un format JSON documenté.

## P2 · Distribution et exploitation

43. Ajouter un paquet RPM pour Fedora et les distributions compatibles.
44. Évaluer un Flatpak pour centraliser la distribution sur plusieurs distributions Linux.
45. Proposer un installateur natif Windows ARM64 après validation sur une machine ARM.
46. Distribuer un manifeste WinGet pour le canal stable signé.
47. Distribuer la version macOS notarisée via un cask Homebrew.
48. Ajouter des mises à jour vérifiées avec retour à la version précédente.
49. Offrir un mode de diagnostic exportable avec les données personnelles masquées.
50. Tester les pertes de réseau, arrêts brutaux et redémarrages dans un environnement reproductible.
51. Suivre la consommation de mémoire et le temps de démarrage des versions installées.
52. Permettre de choisir l'heure, les sources et les types d'offres du récapitulatif Telegram.

## P2 · Pistes à valider avec les contributeurs

53. Développer une extension navigateur pour enregistrer une offre en un clic.
54. Permettre l'import par glisser-déposer de fichiers d'alertes `.eml`.
55. Explorer une synchronisation optionnelle et chiffrée entre les appareils.
56. Ajouter un mode hors ligne pour consulter tous les derniers résultats.
57. Définir une interface de connecteurs et publier un exemple maintenable par la communauté.
58. Ajouter des rapports personnels de conversion par source et type de poste.
59. Créer un mode démo avec données fictives pour les tutoriels et captures publiques.
60. Tenir un journal public des décisions de priorisation à partir des retours et des incidents.
