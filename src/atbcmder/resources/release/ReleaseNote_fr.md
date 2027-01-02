CurrentVersion: 4.3.0

Release Note:
===========

## 4.3.0 (2027-01-02)

- **Visionneuse universelle haute vitesse & Markdown volumineux par morceaux** : Amélioration de la visionneuse universelle et des panneaux axée sur la rapidité avec prise en charge de nouveaux formats (Epic #505, #520), ainsi qu'un affichage anticipé et progressif des très grands fichiers Markdown (#521)
- **Visionneuse et éditeur ATBOffice intégrés** : Consultation et édition directe des documents Office via le moteur embarqué ATBOffice (#496, #503), avec vérification par test de fumée des fichiers Office chiffrés et contrôle préalable des dépendances Nuitka
- **Atelier SQLite** : Exploration complète des bases SQLite avec édition sécurisée et protégée des cellules (#486, #495)
- **Correctifs Disk Benchmark & stabilité des tests** : Affichage de chaque ligne de résultat dans Disk Benchmark rétabli (#484, #485) et réinitialisation propre du registre de commandes après les tests de barre d'outils dynamique (#504)

## 4.2.0 (2026-12-31)

- **Panneaux de fichiers du thème Stylish** : Refonte complète des panneaux avec cadre d'onglet fusionné, puce de lecteur, pied de page compact affichant les détails de l'élément sélectionné en temps réel, regroupement des lignes, superposition du curseur, barres de taille proportionnelles, statistiques de panneau mises en cache et alignement affiné des infobulles (#468, #475)
- **Système de design des dialogues et outils système Stylish** : Refonte des boîtes de dialogue Recherche, Connexion réseau, Options et opérations sur fichiers (Renommage multiple, Copie, Archive, Propriétés, Synchronisation de dossiers), ainsi que des panneaux d'outils système et des étiquettes HUD de la barre d'état, tout en réduisant les couleurs codées en dur
- **Corrections Connexion rapide & VFS/SFTP/FTPS** : Suppression des demandes répétées de mot de passe lors de la connexion rapide ou lorsqu'une clé SSH utilisable est disponible, application correcte des options actuelles ou non enregistrées et des identifiants les plus récents, vérification des certificats FTPS pour les archives sans réutilisation erronée de connexion, et prise en charge de `::` dans les hôtes IPv6 (#477–#483)
- **Stabilité des tests Linux** : Correction des faux échecs « probe descendant still alive » dans les tests `atbsys` sous Linux (#476)

## 4.1.0 (2026-12-29)

- Harmonisation des cartes et des icônes en vue miniatures : Uniformisation de la disposition des cartes pour tous les types de fichiers et d'aperçus dans la vue miniatures, avec un rééquilibrage des proportions entre dossiers, icônes sémantiques et vignettes d'images

## 4.0.3 (2026-12-29)

- Correctifs SMB (test de connexion, sous-dossiers et délai d'attente) : Rétablissement du bouton « Tester la connexion » SMB avec notification systématique du résultat (Fixes #463, #465) ; correction de l'ouverture des sous-dossiers et fichiers sur les partages SMB montés (Fixes #464, #466) et application fidèle du délai d'attente enregistré lors de la connexion SMB (#467)
- Alignement des boutons du gestionnaire de connexions : Alignement des boutons inférieurs du gestionnaire de connexions et suppression des chevauchements avec les messages de retour

## 4.0.2 (2026-12-28)

- Correction d'empilement des feuilles macOS et dialogues de conflit : Empêche l'ouverture des feuilles macOS, invites de conflit de fichiers et confirmations derrière des dialogues modaux actifs afin qu'ils restent toujours au premier plan
- Correction des conditions de course macOS x86 et délais d'expiration disque : Amélioration de la collecte native des métriques disque macOS dans `atbsys` pour éviter les timeouts, et résolution de courses asynchrones dans les workers de transfert et la CI macOS x86

## 4.0.1 (2026-12-27)

- Persistance des largeurs fixes de colonnes par onglet et détection du glissement d'en-tête : Mémorisation par onglet des largeurs fixes de colonnes ajustées manuellement entre les sessions pour préserver vos dispositions ; correction de la détection du redimensionnement par glisser des en-têtes de colonnes dans la vue tableau

## 4.0.0 (2026-12-23)

- Arrêt propre de FSEvents à la fermeture : Suppression des blocages lors du démontage du moniteur `FSEvents` et des redémarrages superflus à la fermeture des onglets ou de l'application
- Marge droite du badge de licence dans la barre principale : Ajout d'une marge droite adaptée au badge d'état de licence de la barre d'outils principale pour un alignement visuel équilibré

## 3.9.0 (2026-12-23)

- Optimisation mémoire des photos, de l'icône et du démarrage : Réduction notable de l'empreinte mémoire lors de l'affichage de photos, du chargement de l'icône d'application et du lancement (#462)
- Correction du rognage des pourcentages et boutons en ligne : Ajustement des marges et de l'agencement des dialogues pour éviter toute troncature des pourcentages de barre de progression et des boutons intégrés
- Finalisation d'archive et stabilité du test mémoire : Empêche `ArchiveDialog.done` d'annuler ou d'effacer des workers déjà terminés, et corrige le blocage du didacticiel dans `test_startup_memory`

## 3.8.0 (2026-12-22)

- Finition native macOS des dialogues modaux : Amélioration des boîtes de dialogue modales avec feuilles natives macOS (Sheets), barres de titre intégrées et contour dessiné avec soin pour une intégration système homogène (#461)
- Centrage de la barre de titre macOS, double-clic et icônes directionnelles Retina : Centrage du titre et de l'icône de dossier dans la barre de titre macOS, restauration du double-clic et correction du rendu Retina des icônes directionnelles de barre d'outils
- Persistance de la barre latérale et partage 50/50 de l'arborescence : Positionnement par défaut de l'arborescence en moitié inférieure avec répartition 50/50, et sauvegarde de la largeur, du ratio et des sections repliées entre sessions
- Stabilité des tests de titre de fenêtre : Attente de la fin de la navigation asynchrone du panneau dans les tests de titre de fenêtre afin d'éliminer les aléas de synchronisation

## 3.7.0 (2026-12-21)

- Refonte visuelle et ergonomique Apple HIG : Hiérarchie visuelle, proportions des contrôles, rythme d'espacement et surfaces repensés selon les Apple Human Interface Guidelines tout en préservant l'agencement familier de la barre de menus (Epic #447, #459)
- Finitions Transmit & Finder et barre latérale Finder multiplateforme : Soin visuel inspiré de Transmit et du Finder accompagné d'une nouvelle barre latérale Finder multiplateforme (Fixes #460) ; taille par défaut des icônes de la barre supérieure réduite à 28px et synchronisation du titre de fenêtre avec le panneau actif et le dossier courant
- Désambiguïsation des menus et correctifs i18n : Levée d'ambiguïtés contextuelles telles que `Fichier -> Afficher` (`File -> View`), affinage des traductions de menus et dialogues, et réparation de la corruption d'offsets UTF-8 dans `glossary_data.py`
- Fiabilité des tests sur Mac Intel : Résolution des cinq échecs de tests sur Mac Intel (`x86_64`) relevés lors de l'exécution 3.6.0 (Fixes #446)

## 3.6.0 (2026-12-18)

- Noms de fichiers de publication unifiés multiplateformes : Normalisation de tous les paquets macOS et Linux selon le modèle `ATBCmder-<ver>-<os>-<arch>` pour plus de clarté au téléchargement et une détection fiable par le système de mise à jour
- Fiabilisation du nettoyeur système et du déploiement documentaire : Augmentation des délais d'attente `lsof` du nettoyeur système sous forte charge et mise à jour des guides ; suppression des conflits d'indexation d'artefacts et des collisions de noms dans le workflow `deploy-pages`
- Isolation et stabilité de la suite de tests : Réinitialisation des touches modificatrices Qt bloquées entre les tests dans `conftest`, attente effective du chargement complet de `FileSystemModel` dans les tests VFS d'archives et exclusion de `docs/guide` des contrôles d'hygiène

## 3.5.1 (2026-12-18)

- Paquets Linux normalisés, DEB/RPM ARM64 et dépôts automatisés : Uniformisation des noms de paquets multiplateformes, ajout des paquets Linux ARM64 `.deb` et `.rpm`, automatisation de la publication des dépôts APT/RPM signés GPG et AUR, et mise à jour de la détection dans le système de mise à jour
- Synchronisation de la documentation Linux : Mise à jour complète du guide utilisateur (téléchargements, prise en main, raccourcis clavier, outils avancés et FAQ) pour une parité totale Linux et macOS
- Fiabilité des tests de surveillance : Purge des minuteurs anti-rebond d'initialisation et des événements enfants en attente avant les assertions de calme dans les tests du moniteur de dossiers

## 3.5.0 (2026-12-16)

- Portage complet sur Linux et durcissement d'exécution : Déploiement d'ATBCmder sur les bureaux Linux (Wayland et X11) avec prise en charge Ubuntu renforcée, découverte de la chaîne `atbsys` et couverture de tests bureau (Epic #420, Fixes #436, #437) ; filtrage de la liste des lecteurs Linux aux points de montage pertinents
- Archives portables Linux double architecture et guide : Introduction de paquets portables Linux x86_64 et ARM64 avec lanceur unifié `bin/atbcmder` (Epic #438, Fixes #445) ; ajout d'un guide d'installation et d'utilisation Linux ainsi que d'une capture d'écran dans le README
- Canal de mise à jour principal GitHub Releases avec repli CDN : Migration du système de mise à jour intégré vers **GitHub Releases** comme canal principal avec bascule automatique sur CDN pour une distribution multiplateforme fiable
- Documentation open-source et double licence AGPLv3/Commerciale : Finalisation des guides de contribution et de double licence AGPLv3/Commerciale, et nettoyage des fichiers de configuration inutilisés et profils de provisionnement suivis

## 3.4.0 (2026-12-14)

- Préservation de la racine distante WebDAV, transferts en flux et `stat` : Conservation du préfixe de racine distante WebDAV configuré lors des opérations de chemin, et correction des transferts en streaming, des requêtes `stat` et de la résolution en cache de session VFS
- Résilience aux déconnexions FTP lors de `ABOR` : Capture de `EOFError` lorsqu'un serveur FTP ferme la connexion pendant `ABOR` en fin de flux et réinitialisation sûre de la connexion pour les opérations suivantes

## 3.3.0 (2026-12-13)

- Persistance du zoom entre fichiers dans la visionneuse d'images : Le niveau de zoom et l'état d'affichage sont désormais conservés lors du passage d'une image à l'autre dans la visionneuse F3 jusqu'à la fermeture de la fenêtre, facilitant l'inspection en série (Fixes #410, #412)
- Stabilité FTP VFS, isolation des connexions et serveurs sans REST : Sérialisation des accès à la connexion FTP partagée et attribution de connexions dédiées aux copies pour éviter tout entrelacement de commandes (Fixes #417) ; reconnexion automatique des panneaux FTP lorsque le serveur coupe une connexion inactive (Fixes #415, #416) ; prise en charge de la copie sur les serveurs FTP dépourvus de la commande `REST` (Fixes #411, #414)
- Compatibilité du worker de rattrapage avec la garde scandir : Autorisation pour le worker de scrutation de rattrapage d'analyser les dossiers sous la garde `scandir` du thread GUI (Fixes #413)

## 3.2.0 (2026-12-06)

- Listage natif macOS `getattrlistbulk` et surveillance incrémentielle FSEvents : Passage au listage via `getattrlistbulk` avec tri sur chaîne unique pour accélérer nettement les grands dossiers, tout en normalisant les horodatages APFS négatifs `tv_nsec` antérieurs à 1970 (Fixes #409) ; surveillance par `FSEvents` natif avec rafraîchissement ciblé par entrée et arrêt des minuteurs obsolètes en vue plate ou rechargement (Fixes #403, #404)
- Paquets DMG/PKG allégés, démarrage accéléré et libération des ressources au repos : Réduction de la taille des installateurs DMG et App Store PKG via la migration WebDAV vers `webdavclient3` et la suppression de `google-genai` (Fixes #406), avec `LSMinimumSystemVersion 13.0` sur les PKG arm64 ; démarrage accéléré par chargement différé du worker de copie en flux et mise en cache des contrastes (Fixes #407) ; libération de la mémoire GPU vidéo, des pages d'allocateur et des cycles à la fermeture de la visionneuse (Fixes #408) et arrêt du processus `atbsys` lorsque aucune UI d'état n'est visible
- Lecture audio F3 avec mini-barre et correctifs visionneuse/éditeur : L'appui sur `F3` sur un fichier audio l'ajoute en tête et lance la lecture tout en conservant la mini-barre en arrière-plan ; restauration de géométrie différée jusqu'à la construction de la fenêtre avec garde `changeEvent` ; réinitialisation de `QFileSystemWatcher` lorsque `kqueue` conserve d'anciens chemins et rétablissement de l'entrée Préférences dans le menu Configuration
- Durcissement VFS et tests basés sur les propriétés : Conservation de la vérification `verify_ssl` WebDAV et montage des archives chaînées sur SMB ; ajout de tests par propriétés sur les correctifs passés, permettant de détecter et corriger cinq anomalies subtiles (Fixes #405)

## 3.1.0 (2026-12-02)

- Modernisation en trois phases de la visionneuse F3 et de l'éditeur F4 : Achèvement des phases 0–2 de refonte des visionneuses universelles et de l'éditeur de texte, renforçant nettement la stabilité, la cohérence d'interface et la richesse fonctionnelle (Epics #363, #370, #377, Fixes #385, #399, #402) ; correction de la copie involontaire des sélections vers le presse-papiers dans l'éditeur F4 (Fixes #360, #362)
- Prise en charge complète des archives RAR/RAR5 et parité des commandes : Ajout de l'extraction, la compression, la navigation VFS et l'inspection RAR avec compatibilité `bsdtar` sous macOS 12/13 (Epic #339, Fixes #344) ; suppression de toutes les commandes factices restantes dans Mark/Sort, File/Panel, Window/Tools et Eject avec l'arrivée du **Gestionnaire de scripts** et du **Benchmark disque** (Epic #318, Fixes #347–#354), ainsi que les raccourcis d'actualisation `F9` / `Cmd+R` (Fixes #338, #356)
- Optimisation mémoire/CPU et redimensionnement fluide de la fenêtre : Déploiement d'optimisations mémoire et CPU à l'exécution réduisant sensiblement l'empreinte au repos (Epic #387, Fixes #388–#398, #401) ; suppression des saccades de redimensionnement sur la fenêtre principale (#386) et correction de la boucle de croissance verticale des propriétés et du rognage des chemins longs
- Renouveau visuel macOS natif : Icône minimaliste et graphismes Retina : Refonte de l'icône d'application et de l'icône de barre d'état dans un style épuré au trait minimaliste (Fixes #359, #361), accompagnée d'une mise à niveau Retina des icônes de thème 24x24 (#345) ; alignement des marges sur les jetons d'espacement (#334, #335) et ajustement des rôles de menu et conflits de raccourcis macOS (Epics #285, #297, Fixes #329, #332)
- Socle technique renforcé : Catalogues i18n soignés et porte Pyright : Révision et correction des traductions littérales dans les 31 langues (Epic #305, Fixes #336, #337) ; intégration d'une porte de typage `pyright` et de délais d'expiration des tests en CI (Epic #311, #343) ; extraction des workers de `MainWindow` vers `core/` et suppression des captures d'exceptions silencieuses et fuites de signaux (Epics #289, #314, #326, #331)

## 3.0.0 (2026-11-26)

- Débordement réactif des barres d'outils et finitions UI : Déploiement d'un contrôleur réactif de débordement avec menu déroulant sur la fenêtre principale, les en-têtes de panneaux et les visionneuses pour replier élégamment les boutons sur écrans étroits (Fixes #274-#276, #278-#280) ; ajout d'un menu contextuel sur les en-têtes de colonnes pour configurer directement leur affichage (Fixes #269, #283), de flèches flottantes pour la navigation par balayage sur trackpad (Fixes #267, #282) et de `Cmd+Left/Right` pour ouvrir le dossier ou l'archive ciblé dans le panneau opposé (Fixes #261, #270) ; ajustement des menus `QToolButton`, de l'alignement des formulaires cloud et de l'effacement du filtre rapide lors des changements de dossier ou actualisations (Fixes #254, #256, #268, #271)
- Refonte du moteur de file de transfert et de « Ajouter à la file (F2) » : Fiabilisation complète du moteur `TransferQueue` pour l'exécution, l'annulation immédiate, le suivi de progression et l'historique des tâches (Fixes #258, #263) ; refonte du dialogue Opérations en arrière-plan avec sélection stable, actions par tâche et barres de progression en direct (Fixes #259, #264) ; finalisation du flux `F2` avec indicateur dans la barre principale, alertes d'erreur et fermeture sécurisée (Fixes #260, #266)
- Audit approfondi P0/P1/P2 sur l'ensemble du code (Lots 1–10) : Achèvement d'un audit complet en 10 lots couvrant opérations sur fichiers, protocoles VFS, visionneuses universelles, éditeurs, outils système, thèmes et dialogues—incluant échappement shell des associations, masquage XML LLM, protection contre les jonctions racines et fichiers spéciaux FIFO, prise en charge de `py7zr >= 1.0` dans `SevenZipFileSystem`, rupture des cycles de signaux `QProcess` dans `AtbSysBridge` et suppression des avertissements de déconnexion Qt
- Nettoyage des commandes et parité i18n sur 31 langues : Filtrage des commandes factices (stub) dans les éditeurs UI, unification des retours utilisateur, câblage des alias de commandes (Fixes #265, #281) et masquage temporaire des options non implémentées dans les favoris de dossiers (Fixes #255, #284) ; synchronisation de `atbcmder.pot`, traductions, correction des paramètres et compilation `.mo` pour les 31 langues
- Réorganisation des tests en 13 domaines, porte Ruff étendue et docs : Structuration de la suite de tests en 13 paquets de domaine (`tests/core`, `tests/vfs`, `tests/viewer`, etc.) pour une meilleure isolation (Refs #253, #262) ; activation d'une porte CI `ruff` étendue et synchronisation des guides utilisateur, raccourcis et documentation de version 2.4–2.9

## 2.9.0 (2026-11-22)

- Tutoriel interactif actualisé et bouton d'accès direct au chemin : Mise à jour du tutoriel interactif pour couvrir les nouveautés v2.8+ telles que la personnalisation des colonnes, le verrouillage d'onglets et la recherche rapide Pinyin (Fixes #250) ; ajout d'un bouton « Saisir le chemin complet et ouvrir » dans la barre de chemin pour éditer et naviguer instantanément (Fixes #247)
- Verrouillage d'onglet (`Cmd+K`), raccourcis contextuels et réglage du trackpad : Affichage des raccourcis clavier dans le menu contextuel des onglets macOS et ajout du raccourci `Cmd+K` pour verrouiller/déverrouiller un onglet ; compatibilité élargie et sensibilité affinée pour les gestes de balayage horizontal sur trackpad MacBook (Fixes #185)
- État système compatible Sandbox, transparence du nettoyeur et relais Terminal : Activation de la surveillance sécurisée des processus principaux (Top Processes) dans l'État système et correction du gel de la liste des applications en cours (Fixes #249) ; le nettoyeur système affiche désormais les tailles réelles et les raisons exactes des éléments conservés (Fixes #248) ; l'ouverture du Terminal sous macOS App Sandbox utilise désormais l'ouverture de répertoire et le transfert via presse-papiers

## 2.8.0 (2026-11-15)

- Personnalisation de la visibilité et de l'ordre des colonnes : Les préférences « Vues des fichiers (File Views) » permettent désormais d'afficher/masquer les colonnes du panneau (Taille, Modifié, Attributs, Extension, etc.) et de les réorganiser selon vos besoins et la taille de votre écran (Fixes #237, #246)
- Sécurisation des transferts, suppressions et fichiers spéciaux : Les moteurs de transfert respectent strictement les réponses « Renommer » et les politiques de conflit (Fixes #226, #236) ; les transferts et suppressions VFS réseau ne suivent jamais les liens symboliques vers des suppressions (Fixes #227, #238) ; la copie en flux et la synchronisation signalent les sous-arborescences illisibles et gèrent les FIFO et fichiers spéciaux sans blocage (Fixes #200, #228, #242) ; la suppression permanente de dossiers devient annulable et la mise à la corbeille de l'analyse disque passe en arrière-plan (Fixes #202, #221) ; le repli macOS de corbeille bloque toute injection AppleScript, préserve les cibles des liens et classe précisément erreurs et éléments ignorés (Fixes #198, #199, #209, #210)
- Cycle de vie des workers, interaction panneau et intégrité d'enregistrement : Correction des tâches de recherche/taille impossibles à annuler et des plantages lors du remplacement de QThread actifs (Fixes #231, #243) ; renommage sur place activé en vue plate et résultats de recherche tout en empêchant l'actualisation de voler le focus de navigation (Fixes #230, #240) ; sauvegarde renforcée dans l'éditeur et le comparateur pour éviter toute corruption de fichier (Fixes #232, #241) ; correction de l'application des options par commande directe et de la mise en attente des onglets favoris (Fixes #233, #244)
- Durcissement du bac à sable Lua, vérification FTPS et performances : Ajout d'un véritable délai d'expiration et d'une isolation sandbox au moteur de script Lua (Fixes #207, #225) ; vérification stricte des certificats FTPS et correspondance exacte des identifiants dans VFS (Fixes #229, #239) ; nettoyage du cache disque des vignettes, comptage paresseux des lignes SQLite et limite de taille d'aperçu Markdown (Fixes #204, #222), ainsi que des améliorations sur le démontage SMB, l'analyse CSV, la qualité JPEG et le délai `textutil` (Fixes #234, #245)
- Audit manuel approfondi, porte Lint CI et synchronisation documentaire : Audit manuel complet des modules critiques (Fixes #208, #235) et correctifs de précision (Fixes #201, #203) ; ajout d'une porte `ruff` dans la CI et résorption de la dette lint (Fixes #205, #223) ; actualisation du modèle `atbcmder.pot`, révision des traductions allemandes (Fixes #206, #224) et mise à jour complète des guides et raccourcis 2.5–2.7

## 2.7.0 (2026-11-09)

- Gestes de balayage sur trackpad MacBook pour l'historique : Prise en charge native du balayage horizontal à deux doigts sur trackpad MacBook pour naviguer d'avant en arrière dans l'historique des dossiers, avec filtrage anti-rebond et seuils précis pour une fluidité native sous macOS (Fixes #185, #195)
- Verrouillage des onglets façon Total Commander et ouverture adjacente : Implémentation complète des modes de verrouillage « Verrouiller cet onglet » et « Verrouillé avec changement de répertoire autorisé », signalés par un astérisque `*` dans le titre (Fixes #180, #189) ; les nouveaux onglets s'ouvrent désormais directement à côté de l'onglet actif pour une navigation multi-dossiers plus intuitive (Fixes #177, #191)
- Recherche Pinyin sur limites de caractères et mode d'affichage filtré exclusif : Évolution majeure du moteur Pinyin pour la recherche rapide, détectant les initiales et le pinyin complet à toute limite de caractère (Fixes #182, #194) ; nouvelle option « Afficher uniquement les fichiers/dossiers correspondants » pour basculer aisément entre navigation interactive et vue filtrée exclusive (Fixes #178, #192)
- Extension du menu Affichage et raccourci ergonomique pour l'espace occupé : Ajout des actions « Afficher tous les fichiers » (`Cmd+F10`) et « Afficher les fichiers personnalisés / extensions » (`Cmd+F11`) au menu Afficher (Fixes #181, #193) ; mise à jour du raccourci par défaut pour « Afficher l'espace occupé » vers la combinaison ergonomique et sans conflit `Alt+Shift+Return` (Fixes #179, #196)
- Sécurisation du bac à sable App Store pour les lecteurs Cloud et le terminal : Optimisation de la détection et des autorisations Security-Scoped Bookmarks pour OneDrive et les lecteurs Cloud sous sandbox App Store (Fixes #187, #188) ; pré-remplissage sécurisé des commandes dans le Terminal sans exécution automatique pour les versions sandboxées (Fixes #183, #190) ; résolution des ouvertures en double du Terminal, correction des erreurs de session zsh et restauration de l'icône du Dock `resource/AppIcon.icns` (Fixes #184, #186)

## 2.6.0 (2026-11-08)

- Icônes sémantiques Lucide et cache partagé singleton : Intégration d'un ensemble complet d'icônes Lucide couvrant le code, les documents, les médias, les données, les configurations et les archives (Fixes #166, #176) ; mise en œuvre d'un cache singleton hautement performant réduisant drastiquement l'empreinte mémoire et CPU lors du défilement rapide dans les dossiers volumineux
- Refonte modulaire majeure et modernisation de l'architecture : Décomposition complète des modules monolithiques : scission de `fs_model.py` en `fs_entry`, `fs_loaders` et `fs_icons`, séparation de `file_panel.py` en vue tableau, onglets et barre d'onglets, restructuration de `main_window.py` en mixins modulaires et découpage du dialogue de synchronisation (Refs #130, Fixes #165, #175) ; améliore nettement la testabilité et supprime les imports circulaires
- Renforcement des opérations sur les fichiers et prévention des pertes de données : Sécurisation critique de `CopyMoveWorker`, `StreamCopyWorker`, `ProcessIOEngine`, `NetworkTransferWorker` et du helper privilégié (`elevated_helper`) avec écrasement atomique, déplacement sécurisé des liens symboliques, validation des chemins superposés et gestion robuste des conflits (Fixes #109-#112, #122, #157, #159-#161, #170, #171) ; sauvegarde atomique via fichier temporaire dans l'éditeur, validation des liens 7z/ZIP avant extraction pour prévenir toute fuite de chemin ou crash par écrasement de répertoire (Fixes #164, #174)
- Interface entièrement asynchrone et optimisation des performances : Chargement différé des dépendances lourdes pour une accélération majeure du démarrage (Fixes #107) ; déport hors du thread GUI du fil d'Ariane, de l'arborescence, du montage VFS et des miniatures afin d'éliminer tout gel de l'interface (Fixes #124, #126, #127, #150, #151) ; annulation en temps réel du calcul de taille (`DirSizeCalculator`) (Fixes #158, #168) et interruption immédiate par Échap des files de transfert et fenêtres de progression (Fixes #163, #173)
- Cohérence du modèle, persistance de la sélection et sécurité réseau : Conservation rigoureuse de la position du curseur et des sélections lors du tri, du filtrage rapide et du mode plat grâce à l'ancrage par identité d'entité (Fixes #113, #114, #128, #162, #172) ; protection du trousseau contre les écrasements accidentels, mitigation du DoS PBKDF2 et du XSS sur callback OAuth (Fixes #119-#121, #148), vérification stricte de `known_hosts` en SFTP (Fixes #117, #138) et échappement sécurisé des paramètres shell pour les associations de fichiers (Fixes #115, #136)

## 2.5.0 (2026-11-05)

- Modernisation de la barre d'outils de l'éditeur de texte avec icônes et infobulles : Refonte complète de la barre d'outils de l'éditeur (F4), remplaçant les boutons texte par des icônes vectorielles élégantes accompagnées d'infobulles explicatives (Fixes #105, #106) ; les raccourcis clavier sont clairement indiqués (Enregistrer, Annuler, Rétablir, Rechercher, Remplacer, Encodage) pour une ergonomie optimale
- Visibilité des raccourcis pour l'historique de navigation et le menu des onglets : Ajout explicite des raccourcis `Alt+Left` et `Alt+Right` dans les infobulles des boutons d'historique « Précédent » et « Suivant » avec localisation complète en 31 langues ; affichage des raccourcis clavier associés dans le menu contextuel des onglets (Nouvel onglet, Fermer l'onglet, Fermer les autres onglets, Dupliquer) pour une navigation fluide au clavier
- Sécurisation de la fermeture de l'interpréteur Python et prévention des crashs : Mise en place d'un mécanisme de protection lors de l'arrêt de l'interpréteur (`sys.is_finalizing()`), évitant les nettoyages de QThread ou désinscriptions de filtres d'événements durant la désallocation finale ; élimine définitivement les crashs `SIGABRT` inopinés lors de la fermeture de l'application
- Fiabilisation de la détection des processus dans le nettoyeur privilégié : Correction de l'analyse des paquets d'applications pour éviter qu'un paquet illisible n'invalide l'ensemble du scan ou ne classe des applications inactives comme inconnues ; allongement des délais d'attente pour l'énumération des processus et la lecture des fichiers plist afin d'assurer un nettoyage fiable même sous forte charge

## 2.4.6 (2026-11-03)

- Prise en charge avancée du bac à sable App Store pour l'état système et le nettoyage : En environnement restreint, le panneau d'état système active automatiquement un mode alternatif via NSWorkspace pour lister les applications actives avec icônes natives et indicateurs de premier plan (Fixes #102, #104) ; correction des limitations de parcours des caches de navigateurs et des tailles inconnues dans le bac à sable avec calcul précis de l'espace libéré (Fixes #101, #103)
- Normalisation des étiquettes de couleur Finder et localisation complète en 31 langues : Moteur de normalisation et de traduction (`get_canonical_tag_name` et `localize_tag_name`) éliminant les suffixes d'index internes (`\n<id>`) ; intégration des traductions officielles des 7 couleurs macOS (Rouge, Orange, Jaune, Vert, Bleu, Violet, Gris) dans les 31 langues et infobulles localisées dans la liste des fichiers
- Désélection par Maj+Clic et améliorations ergonomiques de la recherche : Prise en charge de Maj+Clic pour désélectionner des plages de fichiers d'un seul geste sans perdre le reste de la sélection (Fixes #96, #99) ; focus automatique sur le champ du motif de fichier dès l'ouverture de la boîte de recherche (Fixes #94, #98) ; correction de l'interruption inopinée de la recherche lors de l'appui sur Entrée (Fixes #95, #97) ; ajustement de l'espacement des onglets
- Modernisation des flux d'intégration et de publication CI/CD : Migration des exécuteurs GitHub Actions macOS vers `macos-latest` afin de bénéficier des dernières chaînes d'outils tout en préservant rigoureusement la matrice de validation x86_64 hébergée

## 2.4.5 (2026-10-31)

- Invite d'authentification réseau intelligente et conservation des identifiants en session : Intégration d'une boîte de dialogue dédiée (`NetworkPasswordDialog`) avec bascule d'affichage du mot de passe et mémorisation dans le trousseau d'accès ; ajout d'un résolveur préalable (`resolve_or_prompt_network_credentials`) interceptant la navigation vers des connexions SFTP, FTP, SMB ou WebDAV non mémorisées avec annulation sécurisée ; conservation des mots de passe temporaires lors de l'enregistrement dans le gestionnaire de connexions et maintien sécurisé dans `VFSSessionCache` pour la session en cours
- Tri des colonnes par clic dans le panneau réseau VFS et synchronisation bidirectionnelle : Implémentation complète de la méthode `sort()` dans `VfsTableModel`, calquée sur les colonnes du panneau local (Nom, Extension, Taille, Date de modification, Attributs) avec maintien systématique des dossiers en tête de liste ; activation du tri par clic d'en-tête via `DividerHeaderView` (`sectionsClickable`) et synchronisation en direct des indicateurs avec le menu principal et les raccourcis
- Audit complet des connexions réseau, gestion des erreurs et paramètres avancés : Élimination absolue des risques de récursion mutuelle entre `VFSSessionCache.disconnect` et `VFSManager.remove_from_cache` lors des déconnexions ; fiabilisation des téléversements WebDAV avec en-tête `Content-Length` explicite, fermeture sécurisée des flux et purge automatique des fichiers partiels en cas d'annulation ; durcissement des vérifications d'état des workers de téléchargement, suppression et montage Samba ; harmonisation des options avancées (validation SSL/TLS, mode passif PASV) dans les 31 langues

## 2.4.4 (2026-10-31)

- Sécurisation du cycle de vie des threads QThread et protection contre les crashs GC : Mise en place d'une protection globale du cycle de vie `QThread` fondée sur la résurrection d'objets (PEP 442), éliminant définitivement les crashs fatals `SIGABRT` (« QThread: Destroyed while thread is still running ») causés par la libération prématurée de threads actifs par le ramasse-miettes (GC) ; renforcement des procédures d'arrêt dans `FileSystemModel` avec `safe_qthread_cleanup`
- Raccourcis globaux sans permission via Carbon et normalisation de la touche Option : Migration complète du moteur de raccourcis globaux macOS vers l'API native Carbon `RegisterEventHotKey`, permettant une utilisation immédiate sans accorder de permissions d'accessibilité dans les Préférences Système ; suppression des conflits de la touche Option (⌥) avec les touches mortes et accents, avec capture en direct et détection de conflits dans les préférences
- Affichage haute résolution de l'icône du Dock macOS : Correction d'une anomalie rendant l'icône du Dock floue dans les paquets `.app` packagés ; injection directe des ressources haute fidélité via l'API native AppKit `NSApplication.setApplicationIconImage_`, évitant tout sous-échantillonnage indésirable par Qt
- Rétablissement de la compatibilité macOS 12 (Monterey) et ajustement des dépendances : Ajustement fin des contraintes de versions de PySide6 afin de restaurer et garantir la rétrocompatibilité complète avec macOS 12 (Monterey), assurant une stabilité optimale sur toutes les générations de systèmes

## 2.4.3 (2026-10-30)

- Outil avancé de recherche des fichiers et dossiers récemment modifiés : Nouveau panneau système « Fichiers récents » optimisé par des commandes natives, offrant des filtres temporels (1 heure, 24 heures, 7 jours, 30 jours) et de taille minimale (>1 Mo, >10 Mo, >100 Mo, >1 Go) ; exploite les métadonnées Spotlight pour accélérer les analyses profondes ; les résultats intègrent le filtrage direct, la navigation par double-clic vers le Finder ou le panneau, et le déplacement groupé vers la corbeille
- Renommage automatique sécurisé au collage et fiabilité du stockage cloud : Ajout automatique d'un suffixe incrémentiel (ex. `nom (1).ext`) lors de conflits de noms au collage de fichiers ou dossiers pour prévenir tout écrasement accidentel (Fixes #92) ; correction de la détection sur Google Drive (Fixes #87, #91) ; intégration des dépendances Dropbox dans les paquets d'installation macOS (Fixes #90)
- Audit approfondi des 31 langues et standardisation des termes techniques : Révision complète des fichiers de traduction PO pour les 31 langues, éliminant les erreurs d'échappement de fin de ligne et les traductions automatiques maladroites (Fixes #88, #93) ; harmonisation de la terminologie du gestionnaire de fichiers et recompilation de tous les catalogues binaires `.mo`
- Finitions de l'interface native macOS et clarté visuelle : Disposition des boutons de dialogue de confirmation harmonisée selon les normes macOS (« Oui/Confirmer » précédant « Non/Annuler ») ; suppression des filets superflus autour des onglets pour un rendu épuré ; netteté de l'icône du Dock macOS améliorée face au sous-échantillonnage de Qt et contraste des séparateurs de colonnes renforcé

## 2.4.2 (2026-10-26)

- Refonte du nettoyeur système et nettoyage ciblé par application : Nouveaux modes de regroupement (par application ou par catégorie) pour analyser et purger les caches et journaux de chaque logiciel (Fixes #85) ; calcul d'espace précis excluant les éléments inconnus, vérification préalable des permissions et retour d'état visuel (Nettoyé 0 o, infobulles explicatives) ; boutons d'accès rapide « Afficher dans le Finder » et « Ouvrir dans le panneau » avec support du double-clic ; dimensions alignées sur l'analyseur d'espace disque
- Pont privilégié atbsys et comptabilisation du stockage renforcés : Synchronisation des contrôles de sécurité Mole pour les plans de nettoyage et de désinstallation (Fixes #80) ; garantit la stricte exécution des plans confirmés, protège les données personnelles/partagées et enregistre les fichiers de plan dans un dossier accessible en écriture dans le bac à sable de l'App Store ; fiabilisation de la gestion des liens physiques, clones APFS, mesures CPU et délais d'expiration
- Chaîne de packaging macOS et validation multi-architecture durcies : Alignement des numéros de version et métadonnées de build ; fixation des compilateurs Go et Qt compatibles macOS 12+ ; correction de la vérification des tranches Mach-O sur hôtes x86_64 avec `-arch all` ; sécurisation du décodage plist de signature et interruption stricte du packaging en cas d'erreur
- Interaction de panneau, icônes contextuelles et affinage linguistique : Résolution définitive du problème de saut du défilement et du focus vers le haut de la liste lors de la suppression ou de l'actualisation (Fixes #81, #82) avec repositionnement intelligent ; ajout d'icônes vectorielles sémantiques pour toutes les actions du menu contextuel (Fixes #83, #84) ; amélioration de la barre d'état du lecteur CSV et correction des termes techniques dans les 31 langues

## 2.4.1 (2026-10-24)

- Refonte des interactions d'en-tête et séparateurs de colonnes style Finder : Intégration d'un composant `DividerHeaderView` dédié aux en-têtes de listes de fichiers, traçant de fins séparateurs verticaux translucides centrés entre les colonnes pour une délimitation nette sans bordures lourdes ; révision complète de `HeaderResizeCursorController` avec une zone de tolérance de 8 px et une séparation rigoureuse entre le tri par clic et le redimensionnement par glisser, éliminant les scintillements de curseur et les conflits de gestes
- Optimisation des performances et anti-saccade à l'annulation dans les Préférences : Amélioration de la fermeture de la boîte de dialogue des options, n'exécutant la réinitialisation globale du thème que si celui-ci a réellement été modifié durant l'aperçu en direct ; supprime la recompilation inutile de la feuille de style globale et le rafraîchissement lourd de tous les composants lors de l'annulation sans changement de thème
- Icônes haute résolution et fiabilisation de la chaîne de compilation macOS : Mise à jour des logos officiels vers des versions graphiques haute fidélité ; correction d'une anomalie dans les scripts de packaging DMG / PKG et Nuitka supprimant accidentellement `AppIcon.icns` lors du nettoyage ; prise en charge de la détection adaptative depuis `.app/Contents/Resources/`, assurant un affichage net des icônes dans le Dock et le Finder

## 2.4.0 (2026-10-23)

- Refonte des onglets en capsules cartes natives macOS : Restructuration complète des barres d'onglets sous forme de capsules arrondies avec arrière-plan en gorge et séparateurs fins, corrigeant les bordures inégales et les rognages ; hiérarchie visuelle claire entre panneau actif (capsule bleue vive) et inactif (gris neutre) ; icônes vectorielles enrichies (cadenas verrouillé, dossier personnel, racine, recherche) ; hauteur standardisée à 28px parfaitement alignée avec les sélecteurs de disques (Fixes #78, #79)
- Détection intelligente de l'encodage dans le visualiseur et l'éditeur : Nouveau moteur d'analyse (`encoding_utils`) combinant l'inspection BOM, les heuristiques chardet et les statistiques de pages de code ; résolution définitive des textes illisibles lors de l'ouverture de fichiers GBK, GB18030, Big5, Shift-JIS et EUC-KR dans le visualiseur (F3) et l'éditeur (F4)
- Allègement architectural et réduction massive du poids des paquets : Suppression totale de la dépendance lourde `opencv-python-headless` (gain de plus de 70 Mo), réimplémentant le traitement d'image et la suppression de filigranes via Pillow et l'API native CoreImage d'Apple ; élimination des bibliothèques de transcodage superflues (libtesseract, libx265), réduisant fortement le volume des DMG/PKG et l'empreinte mémoire
- Audit de sécurité et fiabilisation globale : Élimination absolue du risque de troncature lors de la copie vers une cible physique identique ; préservation stricte des liens symboliques, alertes en lecture seule et synchronisation des remplacements avec Emoji et caractères multi-octets dans l'éditeur ; sécurisation de la commande `cd`, résolution des conflits dans le renommage par lot, annulation immédiate des calculs de sommes de contrôle, robustesse de l'extraction 7z et correction des plantages d'alignement d'image

## 2.3.9 (2026-10-22)

- Raffinement du thème par défaut et modernisation de l'UI : Intégration de jetons sémantiques et de règles de contraste s'adaptant parfaitement aux modes clair et sombre ; réactivation des icônes colorées, du style bleu classique et harmonisation des états actif, marqué et de survol translucide ; barre d'outils agrandie avec gestion native du débordement préservant les barres personnalisées ; sélecteur de disques légèrement élargi avec barres de capacité vertes ; masquage par défaut de la barre de commandes sémantique, maintien des popups de signets dans les panneaux et uniformisation des raccourcis en pied de page
- Détection intelligente de l'encodage des archives et copie depuis les panneaux ZIP : Élimination complète des noms de fichiers corrompus dans les archives non-UTF-8 (GBK, GB18030, CP936, etc.) lors de la compression et de l'extraction (Fixes #74) ; détection dynamique du jeu de caractères lors de la navigation et de l'extraction de fichiers ZIP ; prise en charge complète de la copie d'éléments sélectionnés directement depuis les panneaux virtuels ZIP
- Contrainte de largeur maximale pour la synchronisation de répertoires : Application d'une limite de largeur maximale dans la boîte de dialogue de synchronisation pour éviter l'étirement infini du tableau lors de comparaisons massives (Fixes #76) ; consolidation des algorithmes de synchronisation et de la stabilité sous ARM64 et x86_64
- Améliorations de l'accessibilité (a11y) et terminal dans le menu contextuel : Ajout de noms accessibles sur chaque bouton d'outil avec navigation clavier complète ; intégration de l'action « Ouvrir le terminal système » dans le menu contextuel du panneau pour lancer un terminal dans le dossier actif ; actualisation des 31 catalogues linguistiques pour l'ensemble des nouveaux contrôles

## 2.3.8 (2026-10-20)

- Refonte de l'ergonomie du panneau de fichiers et hiérarchie visuelle : Révision des délégués d'affichage pour intégrer un survol translucide aux bordures arrondies, distinguant nettement le simple survol de la souris (Hover) de la sélection effective de fichiers (Fixes #72) ; suppression de la latence du clic droit tout en conservant les sélections actives (Fixes #60) ; intégration des actions « Nouveau fichier » (Maj+F4) et « Nouveau dossier » (F7) au menu contextuel avec prise en charge complète des 31 langues (Fixes #61, #70) ; réinitialisation automatique de la sélection lors du changement de répertoire pour éviter toute manipulation involontaire (Fixes #67)
- Exécution de commandes dans le terminal et navigation fluide : La touche Entrée sur une commande dans la barre inférieure ouvre automatiquement le terminal par défaut (Terminal.app / iTerm2) et l'exécute dans le dossier courant (Fixes #63) ; la saisie directe d'un chemin ou de la commande `cd` permet de naviguer instantanément avec échappement sécurisé des espaces et caractères spéciaux
- Gestion approfondie du cycle de vie mémoire et tampons circulaires de télémétrie : Application systématique de `WA_DeleteOnClose` et destruction explicite sur le visualiseur universel (F3), l'éditeur (F4) et tous les dialogues modaux pour supprimer toute fuite mémoire après ouvertures répétées ; utilisation de `WeakMethod` pour les notifications i18n, rupture des cycles dans DiskTreeNode et mise en place d'un cache LRU pour QIcon ; adoption de tampons circulaires de 120 échantillons et réutilisation des composants dans le panneau d'état système pour supprimer les surconsommations CPU/RAM lors des rafraîchissements fréquents
- Correction de la configuration de la barre d'outils et cohérence sandbox : Correction d'une anomalie écrasant les nouveaux boutons de la barre d'outils intermédiaire lors de l'enregistrement des préférences (Fixes #62) ; alignement des notifications de la barre d'état relatives à l'accès complet au disque (FDA) en bac à sable avec le menu Configuration

## 2.3.7 (2026-10-16)

- Intégrité de l'exécution macOS et sécurisation de la fermeture de l'application : Correction des imports manquants `os`, `sys` et `traceback` dans les modules plateforme et journalisation pour écarter tout risque de `NameError` en exécution autonome ; optimisation de `MainWindow.closeEvent` supprimant les déconnexions de signaux superflues pour garantir une fermeture propre sans erreur de segmentation `SIGSEGV`
- Simplification de l'intégration de l'accès complet au disque (FDA) et repli défensif : Masquage intelligent du bouton d'ouverture des Réglages Système lorsque le panneau natif de glisser-déposer est disponible, avec mise à jour immédiate vers « Accès complet au disque accordé ✓ » dès activation ; intégration d'un mécanisme de repli défensif réaffichant le bouton si la présentation Cocoa échoue, assurant une autorisation sans friction en toute circonstance

## 2.3.6 (2026-10-16)

- Verrouillage du compilateur Nuitka et élimination des plantages sur Apple Silicon (ARM64) : Verrouillage strict de Nuitka sur la version stable 4.2.2 dans l'ensemble des workflows CI, éliminant une corruption de mémoire critique (`SIGSEGV / EXC_BAD_ACCESS`) introduite par Nuitka 4.3 avec PySide6/Shiboken ; ajout d'assertions d'intégrité sur les signaux/slots Qt et la free-list du compilateur dans `smoke_test.py` ; uniformisation des scripts de compilation avec les pipelines CI
- Consolidation du cycle de vie des fenêtres et de la barre des menus sous macOS 15 Sequoia : Révision complète de la restauration de fenêtre, de l'activation (`activate_app`) et du basculement de l'icône du Dock pour éviter l'envoi d'événements `FocusWindowEvent` invalides causant des plantages en mode headless/test ; arrêt propre et isolation des threads d'écoute de raccourcis globaux pynput pour éliminer les fuites de hooks `CGEventTap` ; réinitialisation sécurisée du presse-papiers à la fermeture évitant les crashs du destructeur `QMimeData`
- Fiabilisation de la suite de tests et optimisation des flux CI : Élimination des erreurs de segmentation sporadiques lors de l'arrêt des tests pytest sur le tray et la fenêtre principale ; optimisation des pipelines CI pour ignorer les compilations lourdes lors de simples modifications de documentation

## 2.3.5 (2026-10-15)

- Intégration native des VFS cloud Google Drive & Dropbox avec OAuth 2.0 : Prise en charge native des systèmes de fichiers virtuels Google Drive (`gdrive://`) et Dropbox (`dropbox://`) ; ajout d'onglets dédiés dans le gestionnaire de connexions avec support des identifiants personnalisés Client ID / Client Secret et authentification rapide OAuth 2.0 via le navigateur ; optimisation des flux directs de téléversement et téléchargement, de la mise en cache des quotas et du chargement différé des répertoires avec sauvegarde automatique
- Gestion centralisée du trousseau d'accès et import/export chiffré des identifiants : Uniformisation des espaces de noms du trousseau pour éliminer les invites d'autorisation superflues au démarrage et fiabiliser la persistance des licences et identifiants ; nouvelle fonctionnalité d'exportation et d'importation chiffrée par mot de passe pour transférer sereinement les connexions entre appareils, disponible dans les 31 langues
- Fiabilisation de l'exécution Nuitka et optimisation de la compression Zip en continu : Résolution des plantages rares au démarrage des exécutables Nuitka et extension des tests de fumée automatisés sur les paquets CI ; perfectionnement du moteur de compression Zip en continu et prévention des réinitialisations inopinées du panneau lors de l'invalidation du cache cloud
- Correction des accès concurrents au tri et guide cloud détaillé : Élimination d'un problème de concurrence lors des tests de tri par dossier et de tri naturel (Fixes #58) ; enrichissement du chapitre 6 du guide d'utilisation avec des instructions détaillées pour la création des identifiants API Google Drive / Dropbox et les recommandations de sécurité OAuth

## 2.3.4 (2026-10-13)

- Refonte de l'intégration des autorisations sandbox et flux d'autorisation unifié : Restauration et fusion de l'autorisation du dossier personnel (`~`) et des volumes externes (`/Volumes`) au sein d'un flux ergonomique à bouton unique (« Accorder les autorisations ») ; introduction d'un mécanisme de promotion de chemin qui élève automatiquement les requêtes d'accès des sous-dossiers vers la racine personnelle ou le volume et mémorise les signets de sécurité (security-scoped bookmarks), éliminant définitivement les invites d'autorisation répétées sous le bac à sable macOS
- Traduction native des boutons de dialogue standard et approfondissement des 31 langues : Implémentation du traducteur `_GettextQtTranslator` pour intercepter et traduire dynamiquement via gettext les boutons standard Qt (Oui, Non, OK, Annuler, Enregistrer, Ne pas enregistrer, Appliquer, Fermer, Ouvrir, Réinitialiser) tout en supprimant les accélérateurs de raccourcis (`&`) ; ajout de la réactualisation dynamique de la langue (`retranslate_ui`) dans les préférences (barre d'outils, raccourcis, onglets favoris, rafraîchissement automatique), le gestionnaire de connexions et le visualiseur de file d'attente ; mise à jour et compilation des catalogues `.po`/`.mo` pour les 31 langues avec tests automatisés

## 2.3.3 (2026-10-10)

- Refonte de la compression, archivage individuel et progression en continu : Ajout de l'option « Créer une archive distincte pour chaque élément sélectionné » permettant de compresser individuellement plusieurs éléments par lot ; suivi de progression en continu pour les gros fichiers (≥1 Mo) sur Zip, Tar et 7z ; gestion thread-safe des conflits de fichiers (Écraser, Ignorer, Renommer automatiquement, Annuler), tolérance aux erreurs et préservation des liens symboliques avec traduction dans les 31 langues
- Restauration depuis la zone de notification et raccourci global macOS fiabilisé : Restauration exacte de la géométrie, de la position et de l'état maximisé de la fenêtre lors de la réactivation depuis la barre des menus/notification ; le menu contextuel du tray n'active plus indûment la fenêtre principale ; fiabilisation du raccourci global de bascule sous macOS par normalisation des touches Option et mise en cache sur le thread principal (évitant les assertions sous macOS Sequoia) ; bascule dynamique dans les Préférences
- Sélecteur de lecteurs et infobulles détaillées des volumes : Intégration des noms de volumes natifs et des icônes de disques matériels dans la barre des lecteurs ; infobulles enrichies indiquant le point de montage, le système de fichiers, l'espace libre et la capacité totale
- Intégrité des paquets Nuitka et tests de fumée automatisés : Ajout de `--include-package=atbcmder` dans tous les scripts de compilation pour éliminer définitivement toute erreur `ModuleNotFoundError` liée aux dialogues différés ; intégration d'un mode de validation sans tête `--smoke-test` exécuté automatiquement sur les DMG, PKG App Store et pipelines CI
- Lancement de la page de présentation multilingue : Déploiement du site officiel de présentation du produit avec routeur linguistique intelligent (français, anglais, chinois, japonais, coréen) mettant en valeur la productivité du double panneau et l'intégration macOS

## 2.3.2 (2026-10-07)

- Optimisation de la mémoire d'exécution PySide6 et compactage du tas sous macOS : Mise en place du chargement différé (lazy proxying) des dialogues secondaires volumineux (`_make_lazy_dialog`) et des exports PEP 562 pour alléger l'empreinte mémoire résidente ; isolation des appels Cocoa/PyObjC dans `objc.autorelease_pool()` éliminant toute accumulation de mémoire lors de la scrutation des étiquettes Finder ; intégration du compactage natif Darwin via `malloc_zone_pressure_relief` lors des périodes d'inactivité et à la fermeture des fenêtres ; limitation du gestionnaire de vignettes à 4 threads avec cache d'icônes optimisé
- Curseur clignotant rétabli et focus automatique dans le visualiseur F3 et l'éditeur F4 : Correction des pertes de focus à l'ouverture en positionnant immédiatement le curseur dans la zone de texte pour une frappe instantanée au clavier ; rétablissement du curseur clignotant net de 1px, séparation des paramètres de curseur entre le visualiseur et l'éditeur, et ajout du raccourci F6 (`cm_ShowCaret`) pour basculer l'affichage du curseur dans le visualiseur universel
- Sécurisation du cycle de vie des ressources et documentation à jour : Configuration de l'attribut `WA_DeleteOnClose` sur le visualiseur universel afin de libérer intégralement les ressources graphiques à la fermeture ; mise à jour du guide d'utilisation et des illustrations

## 2.3.1 (2026-10-06)

- Optimisation du guidage des permissions de sandbox et repositionnement intelligent : Lors de la demande d'accès complet au disque (FDA) et de l'ouverture des Réglages Système, le dialogue d'accueil s'ajuste et se déplace automatiquement sur la gauche de l'écran, s'affichant côte à côte avec la fenêtre macOS sans aucun chevauchement
- Guide pas-à-pas limpide et rappel de redémarrage : Refonte complète des messages d'aide avec un guide numéroté en 4 étapes (repérer ou ajouter ATBCmder, activer le bouton, fermer et relancer l'application) rappelant clairement que l'accès complet prend effet après redémarrage
- Synchronisation du glossaire et des 31 langues : Mise à jour du glossaire de localisation et recompilation de l'ensemble des catalogues `.po` et `.mo` pour les 31 langues prises en charge, garantissant une expérience fluide et soignée à l'international

## 2.3.0 (2026-10-05)

- Étiquettes de couleur natives macOS Finder et synchronisation en direct : Intégration avancée des API Foundation (`NSURLTagNamesKey`) et `NSWorkspace` pour afficher les pastilles de couleur Finder dans les panneaux de fichiers ; prend en charge le tri selon l'ordre natif de Finder, la détection en direct via scrutation toutes les 2 secondes, le masquage/affichage personnalisable dans les Préférences et la localisation complète des noms de couleurs
- Refonte majeure de la synchronisation de répertoires (`cm_SyncDirs`): Réécriture complète du panneau éliminant les blocages d'interface et ajout d'un dialogue dédié aux erreurs (`SyncErrorsDialog`) ; intègre l'inversion des dossiers, la suppression bilatérale (`OP_DELETE_BOTH`), la syntaxe d'exclusion par tube `|`, les statistiques en direct, l'export CSV, des sous-menus de sélection, « Afficher dans le Finder » et la mémorisation des dimensions de fenêtres et largeurs de colonnes
- Cartes d'infobulles interactives en verre dépoli Apple HIG : Nouvelle architecture centralisée avec cartes translucides à 80 % parfaitement adaptées aux modes clair et sombre de macOS ; unification des infobulles sur la barre d'outils, le séparateur, le fil d'Ariane, les touches Fx et les dialogues avec badges de raccourcis macOS natifs et suppression des bulles Qt redondantes
- Harmonisation avec les raccourcis natifs macOS et déduplication automatique : Description et symboles des raccourcis alignés sur les conventions macOS officielles avec synchronisation stricte entre menus et barres d'outils ; élimination des conflits historiques 1 pour 1 et déduplication automatique dans les préférences, le registre et le stockage XML
- Couverture intégrale à 100 % des 31 langues et enrichissement des démos : Atteinte de 100 % de couverture de traduction avec gestion précise des pluriels dans les 31 langues ; la visionneuse universelle (F3) s'enrichit d'un bouton « Ouvrir en mode texte » et les noms de fichiers tronqués s'affichent au survol ; enrichissement des scénarios de démonstration (filtre rapide, renommage groupé, VFS d'archives transparent, synchronisation et arborescence)

## 2.2.0 (2026-10-03)

- Ergonomie de la barre d'outils principale et dégradés Apple HIG : Icônes agrandies à 38px et hauteur de barre ajustée à 42px pour un confort de clic parfait sur écrans Retina ; icônes rafraîchies avec de superbes dégradés de couleurs Apple HIG et contraste accru ; hiérarchie visuelle équilibrée entre la barre principale et centrale
- Raccordement complet des préférences et configuration de l'éditeur : Intégration globale des paramètres jusqu'alors dissociés (zoom de police, options de compression par défaut, indentation automatique, largeur de retour à la ligne du visualiseur) ; correction de la taille des tabulations (`tab_size`) dans `CodeEditorWidget`
- Gestion de la mémoire et optimisation des performances : Refonte du cache des icônes et métadonnées avec chargement différé (lazy loading) des composants lourds ; cycle de vie des widgets renforcé pour éliminer les fuites de mémoire lors du parcours de répertoires volumineux
- Clôture stable des dialogues et maintien du focus de l'arborescence : Élimination des blocages potentiels à la fermeture de `ArchiveDialog` et `SplitLinkDialog` ; préservation continue du focus clavier sur l'onglet actif lors du basculement en mode arborescence (Tree View)
- Optimisation du packaging Nuitka et prévention des plantages : Réduction de l'empreinte mémoire lors de la compilation et allègement de la taille finale de l'application et du DMG ; fiabilisation des dépendances pour supprimer tout risque d'interruption anormale au démarrage

## 2.1.0 (2026-10-02)

- Refonte Apple HIG pour la barre des lecteurs et les onglets : Modernisation complète de la barre des volumes et des boutons de navigation avec des commandes sans bordure de style Apple ; la barre de chemin (Breadcrumbs) et les onglets adoptent des surfaces tonales Apple HIG pour une finition macOS native élégante
- Steppers HIG modernes, info-bulles en capsule et pagination : Les champs numériques (QSpinBox / QDoubleSpinBox) intègrent des flèches pas-à-pas conformes à macOS HIG ; introduction d'info-bulles translucides en forme de capsule alignées sous les icônes ; adaptation des icônes et de la pagination aux normes HIG
- Barre d'outils verticale et hiérarchie des vignettes : Ajout d'une icône dédiée pour « Rendre la cible égale à la source (`cm_TargetEqualSource`) » sur la barre centrale verticale ; correction de la superposition des coches de sélection sur les vignettes ; correction du débordement du zoom dans l'éditeur d'images
- Harmonisation terminologique et révision des 31 langues : Audit exhaustif et uniformisation des termes, menus et dialogues dans l'ensemble des 31 langues prises en charge afin de supprimer toute approximation linguistique
- Optimisation des outils et de l'infrastructure d'automatisation : Intégration du flux de localisation dédié (`atb-python-i18n`), fiabilisation de la résolution des jetons d'assistance et renforcement de l'isolation des tests pour une livraison continue robuste

## 2.0.0 (2026-09-28)

- 🎉 Étape majeure de l'architecture ATBCmder 2.0 : Marque la pleine maturité de notre architecture moderne de gestionnaire de fichiers à double panneau, associant l'efficacité d'un flux de travail classique au clavier à la fluidité et au design natif de macOS
- Localisation complète et globale dans les 31 langues : Traduction native intégrale du parcours d'autorisation et du panneau flottant Drag-to-Grant dans les 31 langues prises en charge ; recompilation de tous les catalogues .mo et intégration de tests de régression multilingues
- Accès complet au disque révolutionnaire « Drag-to-Grant » : Conçu sur un Cocoa NonactivatingPanel natif permettant de glisser l'icône directement dans les Réglages Système sans dérober le focus ; le guide s'arrime à côté des réglages avec l'option sereine « Quitter et rouvrir », sans aucun compte à rebours forcé
- Ergonomie et flux de travail à double panneau soignés : Un double-clic sur la barre ou le séparateur central rééquilibre instantanément les panneaux à 50:50 ; la barre d'outils principale intègre la capsule d'état système avec fermeture rapide et menu contextuel clic droit personnalisable
- Éditeur de texte moderne et suite d'outils système ATBSys : L'éditeur intégré prend en charge les touches Début/Fin de macOS avec navigation intelligente Smart Home ; intégration approfondie du démon système Go `atbsys` pour un nettoyage haute précision 64 bits et une désinstallation complète des applications

## 1.9.9 (2026-09-27)

- Accès complet au disque par glisser-déposer (Drag-to-Grant) et guidage repensé : Panneau flottant exclusif basé sur Cocoa NonactivatingPanel permettant de glisser l'icône directement dans les Réglages Système sans voler le focus ; la boîte d'aide s'aligne automatiquement à côté des réglages et propose l'option « Quitter et rouvrir » dès l'autorisation obtenue, supprimant les redémarrages forcés par compte à rebours
- Égalisation rapide 5:5 des doubles panneaux et optimisation du séparateur central : Un double-clic sur la barre d'outils centrale ou le séparateur réinitialise instantanément la largeur (ou la hauteur) des panneaux à 50:50 avec info-bulle localisée ; élimination des fuites d'abonnements linguistiques et réinitialisation fiable du curseur de la souris
- Navigation clavier dans l'éditeur (Home/End et début de ligne intelligent) : Prise en charge native complète des touches Début et Fin sous macOS avec comportement « Smart Home » (bascule entre le premier caractère non vide et le début absolu de la ligne)
- Gestion de la capsule d'état système et menu contextuel de barre d'outils : La capsule d'état système est activée par défaut avec un bouton de fermeture rapide (×) ; ajout d'un menu contextuel par clic droit pour basculer facilement les composants de la barre d'outils et les indicateurs système
- Tri mixte des dossiers et accélération du rendu des polices : Le mode de tri mixte (`sort_folder_mode = mixed`) imbrique fidèlement dossiers et fichiers sur toutes les colonnes ; suppression des déclarations de pseudo-polices pour accélérer CoreText et fiabilisation de l'affichage des cartes du tutoriel

## 1.9.8 (2026-09-24)

- Précision 64 bits (>2 Go) des outils système et amélioration du désinstalleur : Correction du dépassement d'entier 32 bits des signaux Qt et de la perte de précision 64 bits lors du nettoyage de volumes supérieurs à 2 Go ; ajout de la date d'installation des applications dans le désinstalleur
- Conformité au bac à sable Mac App Store et transmission du dossier personnel réel : Transmission du véritable répertoire utilisateur (`real_home`) au pont `atbsys` pour une détection exacte des fichiers résiduels sous App Sandbox ; renforcement de la conformité App Store pour l'élévation de privilèges, le terminal et les scripts
- Contrôles de disposition des préférences et correctifs des favoris (Hotlist) : Ajout d'options d'affichage de la disposition dans les préférences générales et désactivation par défaut de la capsule d'état système sur la barre d'outils principale pour une interface épurée ; correction des listes déroulantes vides et de la retraduction dynamique dans les options de la liste des favoris
- Harmonisation terminologique et sélecteur de langue amélioré : Unification de la traduction chinoise de « Directory Hotlist » en « 路径收藏夹 » et enrichissement du sélecteur de langue avec affichage bilingue (nom natif et nom traduit)
- Préservation des ACL du Trousseau macOS et fiabilité de la copie en flux : Conservation des listes de contrôle d'accès (ACL) existantes du Trousseau macOS et suppression des écritures redondantes au démarrage pour éviter les demandes d'autorisation répétées ; garantie de l'ordre d'émission du signal `operation_completed` dans `StreamCopyWorker`

## 1.9.7 (2026-09-23)

- Prise en compte immédiate des préférences à l'exécution (Hot Reload) : Les modifications apportées sur 7 pages de paramètres (Opérations de fichiers, Éditeur, Visionneuse, Recherche rapide & Filtre, Onglets, Icônes de liste et Tri) s'appliquent désormais instantanément sans redémarrer ; ajout d'un mode de tri des dossiers (Dossiers en premier, Fichiers en premier, Mixte)
- Sécurisation et parité de la synchronisation de répertoires : Audit approfondi de la synchronisation (Sync Dirs) aligné sur les principes classiques à double panneau ; renforcement des vérifications bidirectionnelles afin de bannir tout risque de désynchronisation asymétrique
- Info-bulles intelligentes pour les noms tronqués avec précision CJK : Affichage sélectif d'une info-bulle uniquement lorsque le nom de fichier est tronqué faute d'espace ; calcul précis de la largeur des caractères asiatiques (CJK) pour éliminer les erreurs d'affichage
- Optimisation du flux de travail à double panneau : L'archivage et l'extraction par clic droit ciblent par défaut le répertoire du panneau opposé avec focus sur le bouton Démarrer ; réorganisation ergonomique du dialogue de confirmation de suppression ; restauration du curseur pointeur sur la barre d'outils centrale
- Dossier personnel réel et accès complet au disque (FDA) en bac à sable MAS : Intégration du moteur `real_home` pour cibler le véritable dossier utilisateur et la liste des favoris sous App Sandbox ; fiabilisation de la détection de l'accès complet au disque avec fermeture automatique du dialogue ; statistiques CPU migrées vers Mach host statistics

## 1.9.6 (2026-09-21)

- Mode de redimensionnement personnalisé dans l'éditeur d'images : Ajout d'un mode « Taille personnalisée (Custom Size) » dans la boîte de dialogue de redimensionnement, permettant la saisie directe de la largeur et de la hauteur en pixels avec verrouillage optionnel des proportions
- Conformité stricte avec les règles de soumission du Mac App Store (App Sandbox) : Alignement rigoureux sur les directives Apple 2.4.5(v) et 2.5.2 ; suppression des invites d'autorisation du répertoire racine en bac à sable et désactivation complète des actions et interfaces de terminaison de processus (SIGKILL/SIGTERM) sous sandbox MAS
- Gestion du débordement de la barre d'outils & stabilité du comparateur Diff : Intégration d'un menu de débordement automatique pour la barre d'outils principale afin d'éviter tout chevauchement d'icônes sur écrans étroits ; résolution d'un blocage intermittent du visualiseur Diff sous macOS x86
- Traduction du menu « Outils » dans les 30 langues : Localisation soignée et intégrale du menu principal « Outils (Tools) » et de ses commandes dans l'ensemble des 30 langues prises en charge
- Performances de l'interface & résilience du pipeline CI/CD : Élimination des résidus de widgets dans le panneau de texte pour accélérer les changements de thème ; prise en charge du basculement paramétré des exécuteurs ARM64 et ajout de mécanismes de réessai automatique pour le transfert des artefacts

## 1.9.5 (2026-09-19)

- Héritage du bac à sable (App Sandbox) pour les exécutables auxiliaires sur le Mac App Store : Ajout d'autorisations dédiées (`com.apple.security.app-sandbox` et `com.apple.security.inherit`) pour tous les exécutables auxiliaires (notamment le binaire d'outils système `atbsys`) situés dans `Contents/MacOS/`. Les processus enfants héritent désormais fidèlement des politiques de sécurité du bac à sable de l'application principale, garantissant une parfaite conformité avec les exigences de soumission du Mac App Store
- Signature avec Hardened Runtime pour les utilitaires des paquets DMG : Activation du Hardened Runtime (`--options runtime`) et des autorisations adaptées pour tous les exécutables Mach-O auxiliaires dans les distributions DMG, assurant une conformité rigoureuse avec la signature de code Developer ID et le processus de notarisation d'Apple
- Nettoyage de l'arborescence du paquet & tests d'intégration : Suppression automatisée des répertoires de binaires redondants (`Contents/Resources/bin`) afin d'optimiser le paquet applicatif ; ajout de tests d'intégration automatisés vérifiant la présence des autorisations et la validité des signatures sur l'ensemble des scripts de build

## 1.9.4 (2026-09-19)

- Suite d'outils système et de maintenance ATBSys : Intégration native complète d'outils de maintenance système, comprenant une capsule d'état système dans la barre d'outils principale (surveillance en temps réel du CPU, de la mémoire, du disque et du débit réseau avec menu contextuel pause/intervalle/masquer et option de basculement dans les préférences), un panneau d'état système complet (métriques matérielles et gestion des processus avec arrêt/fermeture forcée par clic droit), un analyseur d'espace disque (visualisation hiérarchique Treemap, tri interactif par colonnes, actions afficher dans le Finder/mettre à la corbeille et export de rapports CSV/TXT), un nettoyeur système sécurisé en deux étapes (analyse et suppression des caches utilisateur, journaux, fichiers résiduels, catégories Homebrew, CocoaPods, Docker et protection par liste blanche `~/.config/mole/whitelist`), ainsi qu'un désinstallateur d'applications approfondi avec détection des résidus
- Moteur Go natif haute performance et journaux d'audit sécurisés : Propulsé par le binaire autonome et léger `atbsys` conçu en Go natif, communiquant via QProcess asynchrone et non bloquant ; compatible Universal Binary et entièrement intégré aux scripts d'empaquetage automatisés et au pipeline CI/CD ; toutes les opérations de nettoyage et de désinstallation sont consignées dans des journaux d'audit structurés au sein du répertoire de journaux d'ATBCmder
- Didacticiel d'accueil interactif étendu à 27 étapes : Parcours d'initiation enrichi d'étapes pratiques dédiées aux outils de maintenance et de surveillance système ; moteur de positionnement de la surbrillance repensé pour un alignement précis et indépendant de la langue sur la barre de menus native de macOS
- Traduction intégrale en 30 langues et documentation officielle : Localisation soignée de l'ensemble des composants d'ATBSys, des menus de la capsule, des réglages et du didacticiel dans les 30 langues prises en charge ; guide de l'utilisateur en anglais complété par le chapitre 7 (« Chapter 7 System Tools & Maintenance »)
- Finitions de l'interface et fiabilisation de l'empaquetage : Élargissement de la capsule d'état et des étiquettes de débit réseau pour éliminer tout risque de troncature du texte lors de débits élevés ; perfectionnement de la disposition de la capsule à droite et de la désynchronisation des raccourcis ; renforcement des vérifications de sécurité lors de l'injection des bibliothèques dynamiques mono-architecture et universelles sur les exécuteurs macOS 12 x86_64

## 1.9.3 (2026-09-17)

- Aperçu des fichiers .ini dans la visionneuse universelle : Prise en charge native de l'aperçu en texte brut pour les fichiers de configuration `.ini` dans la visionneuse universelle (F3) et la vue rapide (`Ctrl+Q` / `⌘Q`), permettant une consultation instantanée sans éditeur externe
- Empaquetage App Store et signature des bibliothèques dynamiques : Compilation et intégration automatisées de `libATBLicenseKit.dylib` dans `Contents/Frameworks/` pour les versions Mac App Store et DMG ; signature de code et notarisation dédiées pour les bibliothèques dynamiques, amélioration de la recherche de chemins à l'exécution et fusion sécurisée des binaires universels
- Stabilité du didacticiel interactif : Résolution des expirations de délai dans les étapes d'apprentissage des raccourcis Hotlist, réinitialisation propre des états de transition et déconnexion des signaux obsolètes pour éliminer les fuites d'événements

## 1.9.2 (2026-09-17)

- Système de licence et d'essai StoreKit 2 : Système natif d'achat et de licence Mac App Store basé sur Swift StoreKit 2, avec suivi de l'essai par jours calendaires, validation hors ligne et restauration des achats ; badge dans la barre d'outils, dialogue de paiement et prise en charge universelle dès macOS 12+ (Apple Silicon et Intel)
- Exécution de commandes Shell intégrée : La barre de commande inférieure permet d'exécuter des commandes système dans le terminal (Terminal / iTerm2) ; prise en charge de l'autocomplétion par Tabulation et navigation directe des panneaux avec `cd`
- Refonte de la synchronisation de dossiers et Diff par mot : Synchronisation (`cm_SyncDirs`) modernisée avec une grille classique à 7 colonnes et accès direct au comparateur par double-clic ; surbrillance fine au niveau des mots/caractères et boutons premier/dernier écart
- Harmonisation du stockage macOS et renforcement VFS : Calcul de l'espace disque et de la capacité aligné sur les réglages « Stockage » de macOS ; VFS réseau (SFTP/FTP/Samba/WebDAV) sécurisé avec reconnexion automatique et FTPS ; nouvelle icône de barre d'état monochrome

## 1.9.1 (2026-09-14)

- Étape de recherche rapide ajoutée au tutoriel : Le cursus interactif passe à 25 étapes avec la recherche et le filtrage rapides (`⌘S` / `Ctrl+S`) ; ajout de l'action dans le menu Commandes et nettoyage sécurisé de la superposition
- Renforcement du pipeline de build CI : Restauration de la dépendance `ebooklib` pour la prévisualisation complète des fichiers EPUB ; amélioration du nettoyage de l'espace de travail pour éviter les conflits de permissions

## 1.9.0 (2026-09-13)

- Tutoriel interactif pour débutants : Nouveau parcours d'intégration interactif en 24 étapes avec message de bienvenue au premier démarrage (accessible via "Aide → Tutoriel interactif") ; avec masque projecteur, cartes flottantes adaptatives et double affichage menu/raccourci
- Renforcement de la sécurité réseau SFTP : Remplacement de l'acceptation automatique des clés par la politique stricte TOFU (confiance à la première utilisation) ; confirmation interactive des empreintes SHA-256 pour bloquer les attaques MITM et persistance dans `known_hosts`
- Raccourcis et navigation macOS natifs : Correction des conflits de touches sur `Command+Haut` (dossier parent) et `Command+Shift+F1` (vue miniatures), et standardisation des symboles macOS (⌘, ⌥, ⌃, ⇧)
- Performance et chaîne de compilation : Optimisation du moteur de modèles sémantiques et de l'autocomplétion ; refonte des flux de travail GitHub Actions avec protection anti-plantage du bac à sable AppKit

## 1.8.0 (2026-09-11)

- Associations de fichiers intelligentes et applications externes : Nouveau système de gestion des associations (`extassoc.xml`) pour définir des actions et des éditeurs/visionneuses externes par extension ; bascule intelligente vers macOS LaunchServices et boîte de dialogue "Ouvrir avec"
- Transfert de fichiers volumineux et protection anti-dépassement 64 bits : Élimination complète des dépassements d'entier 32 bits dans les signaux de progression pour les fichiers de plus de 2 Go sur volumes montés et partages réseau
- Hiérarchie d'échappement ESC unifiée dans le visualiseur : Fermeture étagée via la touche Échap (barre de recherche → filtre actif → plein écran → fermeture de fenêtre) pour éliminer les conflits et optimiser la navigation
- Retransduction dynamique en direct : La barre des touches de fonction inférieures (F3 à F8) se réactualise immédiatement lors d'un changement de langue sans redémarrage

## 1.7.0 (2026-09-06)

- Visionneuse universelle et aperçu Office : Moteur d'aperçu natif pour Excel (chargement virtuel), Word (pagination et images intégrées) et PowerPoint (cartes de diapositives) ; prise en charge de SQLite, Markdown (avec table des matières), Jupyter Notebooks, polices, archives, audio ; défilement infini pour les gros fichiers texte
- Comparateur de fichiers bidirectionnel : Outil Diff intégré avec surbrillance au niveau des caractères, fusion de blocs, édition en direct et préservation de l'encodage
- Moteur de recherche avancé : Prise en charge par défaut de la recherche floue et regex ; nouvel onglet "Envoyer vers la liste (Feed to Listbox)" ; rendu par lots fluide sans blocage de l'interface
- Opérations de fichiers et interface : Suppression des invites de confirmation en double lors des déplacements inter-disques ; ajout de la date de création dans les propriétés ; barre d'outils verticale activée par défaut

## 1.6.2 (2026-09-03)

- Sélection par rectangle élastique et interactions : Prise en charge de la sélection multiple par glisser-déposer de la souris (sélection élastique) en vue liste et miniatures, et désélection en cliquant dans le vide
- Raccourci global de fenêtre et saisie de touches : Ajout d'un raccourci global configurable pour afficher/masquer la fenêtre ; correction de la détection des combinaisons à 4 touches
- Restauration Dock et barre d'état macOS : Résolution du problème où le clic sur l'icône du Dock ne restaurait pas correctement la fenêtre principale après masquage dans la barre d'état
- Renforcement de la stabilité : Correction des plantages potentiels de cycle de vie et de threads, renforcement du système VFS et fiabilisation des tests

## 1.6.1 (2026-08-27)

- Refonte complète de l'UI/UX macOS : Conforme aux directives Apple HIG avec des palettes clair/sombre optimisées, un contraste de panneau style Finder, des infobulles natives et des animations fluides
- Moteur d'icônes vectorielles et widgets modernes : Intégration d'un générateur d'icônes vectorielles de style SF Symbols et modernisation de la barre des lecteurs et du fil d'Ariane
- Améliorations de l'interaction et de la mise en page : Renommage multiple en 2 colonnes avec détection des conflits en direct ; zoom dynamique `Cmd + Molette` dans la vue miniature ; vues d'état vide unifiées

## 1.6.0 (2026-08-27)

- Pipeline de double distribution : Mise en place de flux de build automatisés distincts pour la version autonome (DMG) et la version Mac App Store (MAS)
- Conformité aux règles de l'App Store : Masquage automatique des menus de mise à jour externes dans la version MAS pour respecter les directives d'Apple, tout en les conservant dans la version DMG
- Correcteur binaire `itms-services` : Outil d'analyse et de correction binaire automatique pour éliminer les chaînes de protocoles privés dans les bibliothèques Qt/PySide6 et valider l'envoi sur App Store Connect

## 1.5.6 (2026-08-22)

- Modes d'affichage indépendants par onglet : Chaque onglet conserve sa propre disposition (vue plate / arborescence), synchronise l'état du menu lors du changement d'onglet et restaure la configuration lors des sessions
- Ouverture intelligente de fichiers et repli système : Détecteur multicouche de types de fichiers (octets magiques / MIME / extension) pour ouvrir les formats pris en charge dans la visionneuse intégrée et basculer sur les apps par défaut

## 1.5.5 (2026-08-21)

- Optimisation de la vérification des mises à jour : Désactivation par défaut de la vérification automatique au démarrage au profit d'une vérification manuelle via `Aide` -> `Rechercher des mises à jour...`, améliorant la vitesse de lancement

## 1.5.4 (2026-08-21)

- Amélioration du focus et de la sélection : Correction du contour de focus persistant sur le panneau inactif lors du changement de panneau ; optimisation de la réinitialisation de la sélection après le déplacement de fichiers

## 1.5.3 (2026-08-19)

- Amélioration du sous-menu en cascade du fil d'Ariane : Alignement vertical précis des sous-dossiers avec la ligne sélectionnée pour une navigation fluide et sans décalage dans les dossiers profonds

## 1.5.2 (2026-08-19)

- Correction du démarrage et des notes de version : Correction d'un problème où la boîte de dialogue des notes de version apparaissait à chaque lancement ; amélioration de la gestion des valeurs par défaut dans `Config.get` pour n'afficher la boîte qu'au premier lancement ou lors d'une mise à jour

## 1.5.1 (2026-08-19)

- Notes de version multilingues : Ajout de 7 nouvelles langues (zh_TW, ja, ko, de, fr, ru, es) avec détection dynamique et système de secours hiérarchique à 5 niveaux
- Signature de code et empaquetage macOS : Amélioration des scripts de build avec ciblage des binaires Mach-O et gestion des nouvelles tentatives d'horodatage

## 1.5.0 (2026-08-17)

- Gestionnaire de session globale : persistance de session au niveau de l'application permettant de restaurer parfaitement tous les onglets des panneaux gauche/droit, chemins, modes d'affichage (Flat/Tree), ratios de panneaux et positions de fenêtres multi-écrans au redémarrage
- Importation/Exportation des paramètres : ajout de l'exportation et de l'importation ZIP en 1 clic pour toutes les configurations et données d'application, facilitant la migration entre appareils
- Améliorations de l'éditeur d'images : ajout du redimensionnement personnalisé avec verrouillage du format d'image et résolutions prédéfinies

## 1.4.9 (2026-08-17)

- Éditeur d'images avancé : recadrage, rotation fine, réglages de filtres et module de suppression de filigrane et de retouche IA (Inpainting) optimisé par OpenCV
- Visionneuse d'images améliorée : prise en charge complète des GIF animés, zoom, panoramique, rotation, métadonnées EXIF et mode diaporama
- Intégration de la recherche Spotlight : intégration poussée de Spotlight natif macOS pour une recherche instantanée de fichiers et une meilleure navigation dans les résultats

## 1.4.8 (2026-08-16)

- Internationalisation complète (i18n) : audit et traduction intégrale de l'interface, de la visionneuse F3 et de l'éditeur F4, améliorant considérablement la localisation des lecteurs multimédias et des aperçus
- Optimisations de la visionneuse F3 : amélioration de la gestion des liens externes et de la recherche circulaire dans le lecteur EPUB léger (SimpleEpubPanel) ; simplification de la barre d'outils du lecteur PDF en retirant les boutons de rotation redondants

## 1.4.7 (2026-08-16)

- Améliorations du lecteur multimédia : nette amélioration de l'interface, de l'expérience utilisateur et de la stabilité des lecteurs audio et vidéo intégrés
- Refactorisation du système de build : renommage de la variable d'environnement `BUILD_EPUB` en `BUILD_WEBENGINE` pour refléter fidèlement le comportement de packaging
- Correction des dépendances : inclusion garantie de `ebooklib` dans les builds DMG légers pour le lecteur EPUB de secours

## 1.4.6 (2026-08-16)

- Lecteur EPUB léger (SimpleEpubPanel) : ajout d'un lecteur EPUB de secours sans WebEngine avec navigation par chapitres et recherche, plus un argument CLI `--epub-reader` pour choisir le moteur de lecture
- Menus déroulants en cascade : refonte du menu du fil d'Ariane en liste défilante sur une colonne avec sous-menus en cascade infinis, résolvant les chevauchements et les blocages de capture souris

## 1.4.5 (2026-08-15)

- Visionneuse de code avancée (F3) : coloration syntaxique (Pygments), suivi de fichier en direct (Tail), recherche par expressions régulières et affichage des numéros de ligne
- Éditeur de code avancé (F4) : conversion dynamique d'encodage/fins de ligne, sauvegarde atomique sécurisée, indentation intelligente et recherche/remplacement
- Glisser-déposer externe global : glisser-déposer fluide de fichiers, y compris issus d'archives profondes, directement vers le bureau macOS ou des éditeurs tiers (ex. VSCode)

## 1.4.4 (2026-08-15)

- Améliorations typographiques : augmentation de la taille des polices dans les menus, boutons, infobulles et paramètres pour une meilleure lisibilité
- Curseurs de redimensionnement : rétablissement des curseurs de souris sur les bordures de fenêtre, séparateurs et en-têtes de colonnes
- Corrections de l'UI macOS : résolution du fond de sélection noir dans les listes déroulantes et des débordements de texte dans les boîtes de groupe

## 1.4.3 (2026-08-14)

- Nouveau thème natif macOS (Aqua Blue) : introduit comme thème par défaut, comprenant un fil d'Ariane interactif, une jauge de stockage style Mac (correction des débordements TB) et une surbrillance de sélection en capsule arrondie
- Finition soignée de l'interface : disposition optimisée du bouton de fermeture d'onglet, correction du chevauchement de la ligne de commande et harmonisation des barres d'outils et bordures
- i18n & Mise à niveau : audit complet de la couverture de traduction ; prise en charge du protocole de partage AList/OpenList dans le module de mise à jour automatique

## 1.4.2 (2026-08-13)

- Filtre sémantique IA amélioré : prise en charge d'extensions courantes supplémentaires, formes plurielles et intégration complète i18n
- Expérience de recherche sémantique : remplacement du curseur d'attente par une QProgressBar et amélioration de la touche Entrée pour la complétion/exécution
- Analyse sémantique de base : amélioration de la détection de type de cible et du filtrage des mots-clés pour une recherche en langage naturel plus précise

## 1.4.1 (2026-08-13)

- Revue et refactorisation complètes du code (Lots A-D)
- Améliorations de la sécurité : correction des vulnérabilités potentielles de traversée de répertoire
- Concurrence et performances : amélioration de la sécurité des threads en arrière-plan et de l'efficacité d'exécution
- Architecture : stabilité et gestion des ressources renforcées dans les composants fondamentaux

## 1.4.0 (2026-08-12)

- Corrections approfondies du VFS réseau : prise en charge multi-encodage, pilotes de protocoles, montage d'archives imbriquées et résolution des conflits
- Module de mise à niveau amélioré : corrections de validation SSL, validation des téléchargements DMG et intégration UI
- Notes de version dans l'UI : affichage de l'historique complet des versions lors des mises à jour automatiques

## 1.3.9 (2026-08-12)

- Ajout d'un lecteur EPUB intégré (aperçu rapide F3)
- Implémentation du mécanisme de détection des mises à jour de l'application
- Correction du gel du worker VFS lors de la résolution de conflits de fichiers

## 1.3.8 (2026-08-08)

- Amélioration de l'interface de la vue en arborescence
- Refactorisation de l'intégration réseau basée sur fsspec
- Meilleure gestion des caractères non valides dans les noms de fichiers

## 1.3.7 (2026-08-06)

- Architecture VFS réseau : refonte des systèmes de fichiers réseau (FTP/WebDAV/SMB) avec `fsspec`, `VfsTableModel` asynchrone, `StreamCopyWorker` en streaming, opérations distantes et consultation/édition F3/F4 à distance
- Zone de notification & Raccourcis : réduction dans la zone de notification, raccourci global (`Option+Cmd+H`), basculement de l'icône Dock macOS et intégration des icônes modèles natives
- Configuration LLM : ajout du singleton de configuration `default_llm.xml` et de l'interface des options pour le filtre sémantique IA
- Améliorations de la navigation : prise en charge des raccourcis PageUp / PageDown / Home / End / Fn dans les panneaux de fichiers et listes favorites
- Internationalisation : internationalisation des messages d'erreur VFS, du panneau d'aperçu rapide et des menus de la zone de notification

## 1.3.6 (2026-08-04)

- Améliorations du VFS réseau : détection automatique de l'encodage FTP (UTF-8/GBK), repli automatique et réinitialisation de socket ; résolution des délais d'attente et des désynchronisations
- Corrections WebDAV & SMB : correction du chemin racine, de la propagation des erreurs, de la fiabilité des connexions et de l'affichage des icônes/titres d'onglets VFS
- Navigation dans les miniatures : navigation fluide au clavier 2D par touches fléchées dans la vue des miniatures
- i18n & Qualité du code : correction de la traduction « Fermer l'onglet » en zh_CN/zh_TW et audit d'optimisation du code

## 1.3.5 (2026-08-03)

- Panneau d'aperçu rapide : fonctionnalité d'aperçu rapide (`cm_QuickView`, `Cmd+Q`/`Ctrl+Q`) avec prévisualisation multi-format, affichage des propriétés de secours, basculement symétrique et intégration i18n
- Composants d'aperçu rapide : intégration de `QuickViewContainer` et `QuickViewPropertiesWidget` dans le panneau de fichiers
- Corrections de l'UI : alignement des en-têtes d'onglets et ajustement de l'espacement dans les options du thème clair

## 1.3.4 (2026-08-02)

- UI du panneau de fichiers : ajout de la sélection multiple Shift+PageUp / Shift+PageDown
- Opérations sur les fichiers : correction des anomalies de copie F5 et de déplacement F6
- Scripts de build : définition exacte des identités de certificat, horodatage du codesign et gestion fluide du statut de notarisation macOS

## 1.3.3 (2026-08-01)

- Moteur de transfert : calcul précis en temps réel de la vitesse de transfert et de l'ETA dans ProcessTransferWorker
- Permissions & Sandbox : séparation des vérifications du bac à sable macOS du flux de détection d'accès complet au disque
- Scripts de build : mise à jour de la configuration de build pour les images DMG 1.3.3 signées

## 1.3.2 (2026-08-01)

- Processus de transfert : correction du gel/échec de lancement du sous-processus de transfert en mode autonome Nuitka et App Store
- Compétences d'agent : ajout d'un contrôle d'exhaustivité i18n à la compétence d'audit de revue de code

## 1.3.1 (2026-08-01)

- Bac à sable macOS : correction d'une fausse détection d'accès complet au disque causée par `os.access`
- Tâches simultanées : élimination des interférences d'état entre opérations en arrière-plan simultanées
- i18n : ajout de la traduction pour la case à cocher par lot dans la boîte de dialogue de suppression définitive
- Compétences d'agent : ajout et mise à jour de la compétence d'audit de revue de code

## 1.3.0 (2026-08-01)

- Moteur de transfert isolé par processus : implémentation de ProcessTransferWorker & ProcessIOEngine pour décharger les I/O de fichiers du thread UI
- Performances & Réactivité de transfert : limitation IPC à 10 Hz, mise en mémoire tampon adaptative et optimisation `F_NOCACHE` macOS pour éviter les blocages de l'interface
- Audit & Sécurisation du code : refactorisation en 4 phases incluant verrous mutex de concurrence, renforcement de la sécurité et nettoyages architecturaux
- Corrections UI : correction de l'erreur de suppression C++ Shiboken, du mode de disposition horizontale et des signaux de progression

## 1.2.0 (2026-07-30)

- Implémentation d'un pool global de processus I/O (IoWorkerPool) pour isoler les opérations de fichiers bloquantes
- Gestion des versions de configuration : lecture/écriture de app_version sur le nœud racine XML et registre de migration automatique
- Glisser-déposer / Presse-papiers : intégration de la passerelle Finder native macOS, dossiers à ouverture automatique et machine à états du presse-papiers
- Expansion de chemins : ajout de l'utilitaire `expand_path` prenant en charge `~`, `$VAR`, `%VAR%` et `%COMMANDER_PATH%`
- Liste favorite : implémentation du singleton HotlistConfig et de la configuration par défaut

## 1.1.0 (2026-07-29)

- Correction de l'ordre des entrées du journal de version pour garantir un tri antichronologique sous le titre Release Note
- Correction du script de gestion des versions pour mettre à jour le nœud System/LastVersion dans default_config.xml
- Raccourcis clavier : ajout des raccourcis Meta+Tab et Meta+Shift+Tab pour la navigation entre onglets
- Onglets favoris : migration automatique et nettoyage des anciens onglets favoris de la configuration principale
- Visionneuse de fichiers : optimisation des performances de chargement et de la mémoire pour les fichiers volumineux

## 1.0.1 (2026-07-22)

> Correction de l'échec de prévisualisation de texte F3 dans les environnements de bac à sable App Store

## 1.0.0 (2026-07-18)

> Implémentation initiale du portage Python de TotalCommander.
