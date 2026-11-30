# Installer Job Hunter

Les installateurs embarquent Python. Le tableau de bord s'ouvre dans le navigateur à l'adresse locale `http://127.0.0.1:8765`.

## Choisir son installateur

Les versions de prévisualisation sont disponibles dans les artefacts des [compilations GitHub Actions](https://github.com/alphaomegacorporate/job-hunter/actions/workflows/desktop.yml?query=branch%3Adevelop). Connectez-vous à GitHub, ouvrez une compilation réussie, puis téléchargez et décompressez l'artefact de votre système. Le fichier `.sha256` accompagne chaque installateur.

| Système | Artefact | Installation et lancement |
| --- | --- | --- |
| Windows x64 | `job-hunter-windows-x64` | Ouvrez le fichier `-setup.exe` et suivez l'assistant. Lancez **Job Hunter** depuis le menu Démarrer. Désinstallez depuis **Applications installées**. |
| macOS Apple Silicon | `job-hunter-macos-arm64` | Ouvrez le `.dmg`, glissez **JobHunter.app** vers **Applications**, puis ouvrez l'application depuis le Finder. |
| macOS Intel | `job-hunter-macos-x64` | Suivez la même procédure avec l'image Intel. |
| Debian ou Ubuntu 64 bits | `job-hunter-linux-x64` ou `job-hunter-linux-arm64` | Dans le dossier qui contient le paquet, lancez `sudo apt install ./nom-du-paquet.deb`. Ouvrez **Job Hunter** depuis le menu d'applications ou lancez `job-hunter`. Désinstallez avec `sudo apt remove job-hunter`. |

Les compilations de prévisualisation utilisent macOS 15, Windows Server 2025 et Ubuntu 22.04. Le `.deb` requiert une distribution Debian ou Ubuntu compatible avec la version de glibc indiquée dans son champ `Depends`. Les images macOS sont signées ad hoc et attendent la notarisation Apple. L'installateur Windows attend la signature Authenticode. Pour les postes qui exigent une signature éditeur, l'installation depuis les sources reste disponible.

Sous macOS Intel, la compilation utilise la série 48 de `cryptography`, la dernière à publier des binaires pour cette architecture. Le format des sauvegardes est commun aux versions de Job Hunter.

## Retrouver ses données

| Système | Dossier utilisateur |
| --- | --- |
| Windows | `%LOCALAPPDATA%\JobHunter` |
| macOS | `~/Library/Application Support/Job Hunter` |
| Linux | `$XDG_DATA_HOME/job-hunter` ou, par défaut, `~/.local/share/job-hunter` |

Le premier démarrage crée un exemple de `.env` dans ce dossier. Il contient aussi les candidatures, les rapports, les packs et `data/linkedin_alerts/`. Une réinstallation réutilise ces fichiers. Depuis un terminal, passez `--data-dir` à l'exécutable pour afficher le chemin actuel, ou `--cli --help` pour afficher les commandes de collecte. Fermez la fenêtre de console pour arrêter le serveur sous Windows ou Linux. Sous macOS, terminez le processus **JobHunter** depuis le Moniteur d'activité si vous souhaitez arrêter le serveur.

Pour reprendre les candidatures d'une installation depuis les sources, placez-vous devant l'exécutable de la nouvelle installation. Prévisualisez l'import avec `--cli --import-applications CHEMIN/applications.json`, puis ajoutez `--apply` pour confirmer. Si les packs sont ailleurs que dans le dossier `packs/` à côté du fichier, précisez `--packs-from CHEMIN/DU/DOSSIER`. L'import ajoute les candidatures manquantes et conserve les documents de leurs anciens packs. Sauvegardez et copiez séparément `opportunites_master.csv` et `seen_jobs.json` si vous souhaitez récupérer l'historique de veille.

## Construire et vérifier sur sa plateforme

Utilisez Python 3.12 pour la compilation, ainsi qu'Inno Setup 6 sous Windows, `hdiutil` sous macOS ou `dpkg-deb` sous Linux. Depuis la racine du dépôt, dans un environnement virtuel, exécutez les commandes suivantes.

```text
python -m pip install -r requirements.txt -r deploy/desktop/requirements-build.txt
python deploy/desktop/build.py
python deploy/desktop/smoke.py CHEMIN_DE_L_INSTALLATEUR
```

Le test initialise un profil temporaire, lance le tableau de bord, importe une alerte d'exemple, vérifie un rapport et télécharge un pack de candidature. Sous Windows, il exécute aussi la désinstallation. Il n'utilise pas vos données personnelles.

## Veille conférences planifiée

La commande de collecte est `<exécutable Job Hunter> --cli --conference-scan`. Pour y ajouter les rappels des échéances enregistrées, passe aussi `--conference-notify` et configure Telegram dans le `.env` du profil. Le premier lancement peut se faire depuis l’onglet **Conférences**. Les sources RSS optionnelles sont décrites dans le [guide de veille](../../README.md#conférences-et-appels-à-pitch).

| Système | Tâche quotidienne |
| --- | --- |
| Windows | Dans le Planificateur de tâches, sélectionne l’exécutable `JobHunter.exe` installé comme programme et saisis `--cli --conference-scan` comme arguments. |
| macOS | Dans l’agent utilisateur `launchd`, renseigne `ProgramArguments` avec le chemin absolu de `JobHunter.app/Contents/MacOS/JobHunter`, puis `--cli` et `--conference-scan` comme éléments distincts. Utilise `StartCalendarInterval` pour choisir l’heure. |
| Linux | Dans `crontab -e`, ajoute par exemple `0 8 * * * /usr/bin/job-hunter --cli --conference-scan` si le paquet a installé le lanceur à cet emplacement. |

Exécute la tâche avec le compte qui utilise Job Hunter pour retrouver le même profil. À chaque scan, consulte les erreurs de source dans la sortie de la tâche.
