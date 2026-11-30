# Job Hunter — veille CDI et missions internationales

Collecteur Python modulaire avec classement des offres, rapports CSV/PDF, brouillons de candidature, notification Telegram groupée et interface web locale.

Le projet fournit un profil technique de départ dans `jobwatch/profile.py`, orienté développement full-stack et mobile. Chaque annonce reçoit un score de correspondance avec ce profil. Les résultats atteignant `MIN_PROFILE_MATCH` (70 par défaut) entrent dans le CSV, l'interface, Telegram et les exports. Le tableau de bord, le PDF et le brouillon de candidature indiquent les compétences correspondantes. Vous pouvez adapter les compétences recherchées dans `jobwatch/profile.py` et les sources dans `config.py`.

Pour ajuster le seuil temporairement, définir `MIN_PROFILE_MATCH=75` dans `.env`. La valeur par défaut reste 70. Le score de priorité (bonus pays, freelance et mobilité) est un classement distinct du pourcentage de correspondance CV.

## Installation

Les [installateurs Windows, macOS et Linux](deploy/desktop/README.md) embarquent Python et ouvrent le tableau de bord dans votre navigateur. Pour travailler sur le code, utilisez l'installation depuis les sources ci-dessous.

Depuis la racine du dépôt, avec Python 3.12 ou 3.14 :

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m jobwatch.web --no-browser
```

Ouvrez le tableau de bord à l'adresse `http://127.0.0.1:8765`. Renseignez `TELEGRAM_BOT_TOKEN` et `TELEGRAM_CHAT_ID` dans votre fichier local `.env` pour activer les notifications. Les scans, rapports et le suivi local fonctionnent avec ces champs vides.

Les champs `CANDIDATE_*` personnalisent les brouillons. Si vous configurez `CANDIDATE_CV_PATH`, le tableau de bord permet de télécharger votre PDF local et de le joindre manuellement à votre message.

## Utilisation

Depuis **Candidatures**, ouvrez **Sauvegarde chiffrée** pour télécharger une archive du suivi et des packs. Gardez la phrase secrète avec vos sauvegardes. Après prévisualisation, la restauration ajoute les candidatures manquantes et conserve les fiches locales qui ont le même identifiant. L'archive contient le suivi et les documents de candidature. Les CV, les réglages Telegram et l'historique des offres font l'objet de sauvegardes séparées.

Modifiez l'échéance depuis **Préparer relance** et téléchargez le calendrier `.ics` des relances depuis **Candidatures**. Depuis **Rapports**, vous pouvez télécharger un diagnostic technique à joindre à un signalement. Pour un accès via un proxy, indiquez les noms d'hôtes de confiance dans `JOBHUNTER_ALLOWED_HOSTS`.

La vue **Sources** affiche la dernière réponse et le dernier échec enregistrés pour chaque connecteur, avec la cause technique de l'échec. Ces informations restent disponibles après le redémarrage.

Pour explorer le tableau de bord avec des offres fictives, lancez `python -m jobwatch.desktop --demo` depuis les sources ou passez `--demo` à l'exécutable installé. La démo s'ouvre sur un port libre, utilise un profil temporaire et désactive les collectes externes.

```bash
source venv/bin/activate
python job_hunter.py --dry-run
python job_hunter.py --dry-run --source Moovijob
python job_hunter.py
python job_hunter.py --cleanup-days 30
python job_hunter.py --test-telegram
python job_hunter.py --prepare-pack IDENTIFIANT_OFFRE
python job_hunter.py --refresh-ats-catalog
python job_hunter.py --ats-catalog-status
python job_hunter.py --dry-run --source Luxembourg
python job_hunter.py --prospect-scan --prospect-country LU
python job_hunter.py --prospect-stats
python job_hunter.py --prospect-digest --dry-run
python job_hunter.py --prospect-digest
python scripts/healthcheck.py --skip-web
python -m jobwatch.web
python -m unittest discover -s tests -v
```

La commande `python -m jobwatch.web` démarre l'interface locale sur `http://127.0.0.1:8765`. Elle affiche l'historique présent dans le CSV, permet de rechercher/filtrer les offres, de consulter les rapports, de voir les sources et de préparer un brouillon d'email. Chaque offre a un sélecteur de suivi : À examiner, Favori, Candidature préparée, Candidature envoyée, Entretien ou Refus. Le statut est enregistré dans `applications.json` et reste associé à l'identifiant stable de l'offre. Par défaut le serveur n'écoute que sur la machine locale.

`--dry-run` collecte et affiche les nouvelles offres sans toucher aux fichiers persistants ni envoyer de message. Une exécution normale ajoute les nouvelles annonces à `opportunites_master.csv`, génère un CSV daté et un PDF dans `rapports/`, puis envoie un récapitulatif Telegram suivi des deux pièces jointes. Si aucune offre n'est nouvelle, aucun rapport n'est régénéré; un message texte est envoyé uniquement si des relances arrivent à échéance. `--quiet` masque le message console correspondant. `--test-telegram` envoie des exemples synthétiques et deux rapports sans modifier l'historique des offres.

`--source NOM` limite un lancement manuel à un flux, un agrégateur, un board ATS ou une cible HTML (ex. `python job_hunter.py --source "Moovijob"`). L'interface Sources propose aussi un bouton de scan individuel. La recherche LinkedIn ne contourne pas la connexion : l'onglet Sources fournit des liens directs filtrés sur les 7 derniers jours. Les alertes e-mail LinkedIn sauvegardées au format `.eml` sont importées depuis `data/linkedin_alerts/`. Une recherche publique « guest » très limitée et sans cookie est désactivée par défaut (`LINKEDIN_GUEST_ENABLED=true` dans `.env`, limite `LINKEDIN_MAX_QUERIES`); en cas de HTTP 429/999, cette source s'arrête pour le run.

### Catalogue ATS mondial et priorité Luxembourg

La configuration manuelle ne couvrait que six employeurs ATS. Le collecteur peut maintenant maintenir un catalogue local de boards d'employeurs Greenhouse, Lever, Ashby, Breezy, Recruitee et Teamtailor, puis lire leurs offres via endpoints publics sans compte. Le catalogue amont Open ATS Feed publie des identifiants de boards découverts dans des archives publiques; il n'indique pas la localisation de chaque entreprise et ne garantit pas que son board existe toujours. À la première installation ou pour actualiser la liste, lancez :

```bash
python job_hunter.py --refresh-ats-catalog
python job_hunter.py --ats-catalog-status
```

Un scan interroge jusqu'à 1 000 boards (`ATS_SCAN_LIMIT=1000`), avec concurrence bornée (`ATS_WORKERS=8`) et rotation du catalogue entre les exécutions. Les noms d'employeurs connus pour le Luxembourg et les boards explicitement marqués `priority_zone: "Luxembourg"` passent en premier; le filtre `--source Luxembourg` limite le scan aux boards priorisés ainsi qu'aux collecteurs HTML luxembourgeois déjà configurés. Les sources Moovijob, ICTjob.lu, Jobs.lu et Work in Luxembourg restent des pages HTML séparées. Ajouter une entreprise locale qui utilise un ATS non présent dans l'index se fait en ajoutant son identifiant vérifié à `ATS_BOARDS` et `priority_zone: "Luxembourg"`.

Les boards ATS sont des pages carrière d'employeurs, pas 1 000 portails indépendants. Le scan maximal peut prendre plusieurs minutes selon le réseau, les limites de chaque fournisseur et la proportion de boards Lever (délai d'environ une requête/seconde sur leur domaine). Les 1 000 cibles sont sélectionnées en rotation, donc une exécution ne refait pas toujours le même sous-ensemble. Ajustez `ATS_SCAN_LIMIT` ou `ATS_WORKERS` dans `.env`; augmenter la concurrence ne contourne pas le délai appliqué par hôte. Les données de catalogue sont attribuées à Open ATS Feed (dépôt sous licence MIT; les enregistrements sont des identifiants de boards publics).


## Conférences et appels à pitch

L’onglet **Conférences** collecte les CFP de [Confs.tech](https://github.com/tech-conferences/conference-data) et inclut une sélection d’appels 2027 vérifiés auprès des organisateurs. Le classement place le Cameroun en premier, puis les formats à distance ou hybrides, les autres événements africains et le reste du catalogue. À accès comparable, le français est prioritaire lorsque la source l’indique. Les filtres **Accès** et **Langue de présentation** permettent de resserrer la liste. Une annonce RSS peut nécessiter une vérification de la date, du format et de la langue.

1. Dans [Google Alertes](https://www.google.com/alerts), crée une alerte par thème et sélectionne **Flux RSS** comme mode de livraison si l’option est disponible. Pour les speakers, essaie `"call for speakers" 2027 (fintech OR Africa OR Laravel OR React)`. Pour les pitchs, essaie `"apply to pitch" 2027 (Africa OR fintech OR startup)` et `"appel à candidatures" 2027 (startup OR investissement)`.
2. Place les URL RSS ou Atom dans le fichier `.env` de Job Hunter, dans `JOBHUNTER_SPEAKER_FEEDS` ou `JOBHUNTER_PITCH_FEEDS`. Plusieurs URL HTTPS se séparent par des virgules. Redémarre le tableau de bord après modification. Les liens Google Alertes restent dans ton fichier local.
3. Actualise l’onglet et filtre par type ou mot-clé. Pour une annonce à vérifier, ouvre la page de l’organisateur, puis utilise **Modifier les informations** pour consigner la date officielle. Après avoir choisi **À préparer**, l’appel peut déclencher un rappel à l’approche de cette date. Utilise **Candidatures envoyées** pour retrouver les dossiers déjà déposés.

```sh
python job_hunter.py --conference-scan --dry-run
python job_hunter.py --conference-scan
python job_hunter.py --conference-scan --conference-notify
```

La première commande teste les sources sans écrire. La dernière utilise les réglages Telegram existants et notifie les appels marqués **À préparer** dont l’échéance tombe dans les 14 prochains jours, par lots de cinq. Une échéance déjà envoyée n’est renvoyée que si sa date change. Le bouton du tableau de bord collecte sans envoyer de message. Les formulaires de candidature restent sur les sites organisateurs.

Pour une collecte quotidienne, programme la deuxième commande dans le planificateur du système (cron ou systemd sous Linux, launchd sous macOS, Planificateur de tâches sous Windows). Utilise la troisième si tu veux les rappels Telegram. Indique les chemins absolus du Python du projet et de `job_hunter.py`, ou utilise l’[exécutable installé](deploy/desktop/README.md#veille-conférences-planifiée). En Docker, depuis le projet, utilise `docker compose -f deploy/docker-compose.yml exec -T web python job_hunter.py --conference-scan`. Le suivi est stocké dans `data/conferences.sqlite3` dans le profil Job Hunter. Ce fichier se sauvegarde séparément de l’archive de candidatures.

## Prospection d'entreprises à potentiel web

La vue **Prospects web** repère les établissements présents dans OpenStreetMap dont la fiche ne contient pas de site, puis estime leur adéquation commerciale à partir de la zone, du secteur et de signaux publics. « Aucun site référencé » signifie que le champ est vide dans la source; cela ne confirme pas que l'entreprise n'a pas de site. Chaque prospect inclut le lien source, une recherche web à vérifier, une offre de service suggérée et un brouillon d'approche. Les adresses e-mail et téléphones des fiches OSM ne sont pas importés.

Le score est une heuristique de priorité, pas une probabilité de paiement. Il combine le besoin web visible, l'adéquation secteur/offre, la zone, les indices d'activité et la vérifiabilité. Le digest Telegram retient au plus cinq prospects encore qualifiés, au score le plus élevé et non déjà notifiés. Il part une fois par jour à 19 h 40, après les scans emploi; un verrou persistant empêche un second digest le même jour. Aucun prospect n'est contacté automatiquement.

Pour lancer à la main :

```bash
venv/bin/python job_hunter.py --prospect-scan --prospect-country LU
venv/bin/python job_hunter.py --prospect-stats
venv/bin/python job_hunter.py --prospect-digest --dry-run
venv/bin/python job_hunter.py --prospect-digest
```

Le scan programmé utilise `PROSPECT_COUNTRIES=LU` par défaut. Après vérification du pilote, ajoute des codes ISO (`BE,FR,DE,CH,CA`) dans `.env` ou choisis manuellement un autre pays dans la vue Prospects. La source Overpass est publique et partagée : Job Hunter fait une requête par pays, séquentiellement, et plafonne les vérifications de sites existants. Respecte ses [règles d'utilisation](https://wiki.openstreetmap.org/wiki/Overpass_API). L'interface et les fiches Telegram affichent l'attribution OpenStreetMap avec un lien ODbL. Les sites référencés sont vérifiés avec une requête HTTP légère; aucune page complète n'est parcourue.

Le cron planifie le scan prospects à 08 h 30 et le digest à 19 h 40, séparément de la veille d'offres. Pour installer ou actualiser la planification :

```bash
chmod +x scripts/run_prospect.sh
bash scripts/install_cron.sh
crontab -l
```

Avec systemd utilisateur, `install_systemd_user.sh` installe aussi `jobhunter-prospect-scan.timer` et `jobhunter-prospect-digest.timer`.

## Automatisation sur le PC

Installer les trois exécutions quotidiennes à 08 h 00, 13 h 40 et 19 h 30 (heure locale) :

```bash
cd ~/job_hunter
chmod +x scripts/install_cron.sh scripts/run_scheduled.sh
./scripts/install_cron.sh
crontab -l
```

Le planificateur utilise le `venv` du projet, lit les identifiants Telegram dans `.env`, empêche les chevauchements, conserve les journaux dans `logs/job_hunter.log` et fait une rotation du journal à 2 Mio. Telegram reçoit un récapitulatif et les deux rapports uniquement quand la veille trouve de nouvelles offres. Pour supprimer ces tâches sans toucher aux autres entrées cron : `./scripts/install_cron.sh --remove`.

Cron utilise l’heure locale et s’exécute lorsque le PC est allumé. S’il est éteint ou en veille à l’heure prévue, cron ne rattrape pas cette occurrence. Lancez `./scripts/run_scheduled.sh` pour déclencher une collecte manuelle après reconnexion.

## Pack candidature et Fast-Track

Depuis une offre, le bouton **Pack candidature** génère un dossier dans packs/ : lettre ou proposition freelance, points CV à remonter et fiche d’entretien. Les fichiers Markdown sont modifiables et téléchargeables dans l’interface. Le pack peut aussi être créé depuis le terminal avec l’identifiant de l’offre figurant dans opportunites_master.csv :

~~~bash
python job_hunter.py --prepare-pack IDENTIFIANT_OFFRE
~~~

La préparation met l’offre au statut « Candidature préparée ». Elle enregistre aussi le contact recruteur et les notes saisis dans l’interface. Les documents sont des brouillons : vérifiez les affirmations et ajoutez des réalisations exactes avant de les envoyer. Le tableau affiche les badges de fraîcheur et FAST-TRACK (< 24h) pour les offres récentes qui atteignent les conditions de pertinence.

Les statuts « Candidature préparée » et « Candidature envoyée » créent une échéance par défaut à cinq jours ouvrés. Le digest matin/midi/soir met en avant les offres Fast-Track et les relances arrivées à échéance; un même rappel n’est envoyé qu’une fois par jour.

Workflow recommandé : lancer le scan, traiter d’abord les badges FAST-TRACK, générer puis vérifier le pack, envoyer manuellement la candidature, puis utiliser le rappel J+5 pour relancer. Aucun message de candidature n’est envoyé automatiquement.

Dans la vue Candidatures, filtre les dossiers à relancer, freelance, Luxembourg/ADEM ou agences/ESN. « Préparer relance » ouvre un message éditable et enregistrable dans applications.json; après l'envoi manuel, « Marquer la relance envoyée » incrémente le compteur et calcule la prochaine échéance. « Exporter le suivi CSV » télécharge candidatures_suivi.csv avec les statuts, dates, notes et contacts recruteur.

## Déploiement continu avec systemd utilisateur

Installer le tableau de bord local et le timer quotidien (08:00, 13:40, 19:30) :

~~~bash
cd ~/job_hunter
chmod +x scripts/install_systemd_user.sh scripts/healthcheck.py
./scripts/install_systemd_user.sh
systemctl --user status jobhunter-web.service
systemctl --user list-timers jobhunter-scan.timer
python scripts/healthcheck.py
~~~

Les services utilisateur restent actifs pendant la session. Pour les garder actifs après déconnexion, activer le linger de votre compte si la politique de la machine le permet avec loginctl enable-linger. Les journaux de scan sont dans logs/job_hunter.log. Pour retirer le timer et l’interface : systemctl --user disable --now jobhunter-scan.timer jobhunter-web.service.

## Déploiement Docker

Docker Compose expose le tableau de bord sur `127.0.0.1:8765`. Créez `.env` à partir de `.env.example` si nécessaire, puis créez les répertoires persistants depuis la racine du dépôt. Le conteneur utilise l'UID et le GID 1000.

~~~bash
mkdir -p .jobhunter-state data rapports packs logs
docker compose -f deploy/docker-compose.yml up -d --build web
docker compose -f deploy/docker-compose.yml ps
python scripts/healthcheck.py
~~~

Pour déclencher un scan ponctuel dans un conteneur, lancez `docker compose -f deploy/docker-compose.yml --profile scan run --rm scan`. Les rapports, packs et alertes LinkedIn gardent leurs répertoires habituels. Docker conserve le CSV maître et les états JSON dans `.jobhunter-state/`, où les écritures atomiques sont possibles.

Pour reprendre un état Docker existant, arrêtez les services, puis copiez les fichiers existants `opportunites_master.csv`, `opportunites_berlin.csv`, `applications.json`, `seen_jobs.json` et `pending_notifications.json` dans `.jobhunter-state/` avant de redémarrer. Conservez les originaux jusqu'à vérification du tableau de bord.

Le CV n'est pas inclus dans l'image. Si le téléchargement du CV depuis l'interface Docker est souhaité, ajouter un montage en lecture seule du fichier local vers le même chemin défini par CANDIDATE_CV_PATH dans .env.

Le contrôle opérationnel valide la syntaxe de config.py, les permissions et les JSON d’état, puis l’endpoint local /api/status. Utiliser --skip-web pour un contrôle hors ligne des fichiers seulement.

## Sources et configuration HTML

Les flux RSS WWR, Remotive et Jobicy, les APIs publiques RemoteOK et Arbeitnow, ainsi que les job boards Greenhouse, Lever et Ashby configurés dans `ATS_BOARDS` sont interrogés automatiquement. Chaque board ATS est propre à un employeur : le slug se trouve dans l'URL carrière de l'entreprise. La liste active couvre OpenAI, Ashby, Anthropic, GitLab, Mozilla et Flex; modifie-la dans `config.py`. Les endpoints publics sont documentés par [Greenhouse](https://docs.greenhouse.io/job-board.html), [Lever](https://github.com/lever/postings-api/blob/master/README.md) et [Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api). Chaque API ne couvre qu'un employeur donné; elles n'offrent pas de recherche globale multi-employeur. `config.JOB_SITES` référence aussi les portails régionaux ; seules les sources configurées par RSS, API, `ATS_BOARDS` ou `HTML_TARGETS` sont interrogées automatiquement. Free-Work est configuré en HTML. EURES et ADEM sont référencés avec un lien direct; leur usage actuel passe par les recherches/alertes officielles et l'accès candidat ADEM. InfoJobs Italie est désactivé parce que la plateforme a fermé ; Malt demande une connexion. Le collecteur inspecte `JobPosting` JSON-LD, des cartes HTML courantes et des liens d'offres avec pagination bornée. Les sélecteurs et URL restent dans `config.py`. Les résultats de la dernière tentative apparaissent dans l'onglet Sources : « configuré » veut dire prêt à être interrogé, tandis que « réponse » confirme une réponse HTTP exploitable. Les pages peuvent limiter l'accès ou changer leur HTML ; chaque erreur est isolée. Si le PC ou son environnement bloque les sockets/DNS, la collecte affiche explicitement cette restriction : augmenter le nombre de connecteurs ne contourne pas un blocage réseau.

```python
HTML_TARGETS = [{
    "name": "Mon portail", "url": "https://example.org/jobs",
    "item_selector": "article.job", "title_selector": "h2 a",
    "link_selector": "h2 a", "summary_selector": ".description",
}]
```

Le collecteur utilise un User-Agent descriptif, un délai par hôte, des retries exponentiels avec jitter et un cache disque optionnel de 5 minutes (`HTTP_CACHE_TTL_SECONDS`; `0` le désactive). Le `--dry-run` peut lire ce cache mais n'écrit aucun cache. Vérifier les conditions d'utilisation et `robots.txt` avant d'activer une page. Les APIs, RSS et descriptions publiques peuvent contenir des emails de contact ; ceux-ci sont extraits dans `contact_emails`. Les fiches CSV incluent aussi un objet et un brouillon générique dans `email_subject` et `email_draft`. Le brouillon utilise des champs à personnaliser et n'est jamais envoyé automatiquement. Les portails freelances qui ne publient pas d'annonces ouvertes ou masquent les coordonnées ne peuvent pas fournir d'emails via cette méthode. `MAX_JOB_AGE_DAYS` (30 par défaut) filtre les annonces datées trop anciennes; les dates inconnues sont conservées. Les recruteurs/ESN listés dans `RECRUITMENT_AGENCIES` apparaissent au catalogue, mais ne sont pas déclarés actifs tant qu'un flux/API/sélecteur adapté n'a pas été validé.

## ADEM et limites du signal

Le rapport affiche `Eligible ADEM (Metier en penurie)` comme signal de repérage pour les offres salariées luxembourgeoises repérées comme développement/cyber. Il ne certifie pas l'éligibilité individuelle : la procédure s'applique selon le métier effectivement déclaré et la liste annuelle officielle. Le métier M1805, études et développement informatique, figure dans la liste ADEM 2026. Références : [liste 2026 des métiers très en pénurie](https://adem.public.lu/fr/actualites/adem/2026/03/metiers-penurie.html), [procédure employeur pour les ressortissants de pays tiers](https://adem.public.lu/fr/employeurs/recruter/recruter-international/Embauche-ressortissant-pays-tiers.html).

## Fichiers produits

- `seen_jobs.json` : historique d'identifiants uniques, écrit atomiquement.
- `opportunites_master.csv` : cumulatif UTF-8 avec BOM, séparateur `;`.
- `rapports/opportunites_YYYY-MM-DD_HH-MM.csv` et `.pdf` : export du lot courant. Le PDF A4 utilise un modèle autonome, avec pagination, couleurs et liens actifs, sans dépendance PDF supplémentaire.
- `applications.json` : statuts locaux des candidatures suivies depuis le tableau de bord.
- `packs/` : documents éditables propres à chaque offre préparée.
- `.env` : secrets Telegram locaux, permissions restreintes et ignoré par Git.

## Contributions et licence

Proposez vos changements via une pull request vers `develop`. Pour échanger avec le mainteneur, écrivez à <berlinkoueni25@gmail.com>. Le [guide de contribution](CONTRIBUTING.md) décrit le parcours et la commande de test.

Le code source est distribué sous [licence MIT](LICENSE).

Les [60 améliorations proposées](docs/ROADMAP.md) indiquent les priorités pour les prochaines versions.
