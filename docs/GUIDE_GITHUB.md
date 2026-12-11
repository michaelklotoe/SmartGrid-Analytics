# Publier le projet sur GitHub (dépôt partagé à deux + accès de l'enseignante)

Le dépôt est créé par **un** des deux étudiants (ici Michaël, sous Ubuntu). Mohamed y est ajouté comme
collaborateur et peut travailler depuis Windows. L'enseignante est invitée en lecture.

## 1. Créer le dépôt (Michaël, sur github.com)
1. Se connecter à GitHub → bouton **New** (ou https://github.com/new).
2. *Repository name* : `smartgrid-analytics` · *Description* : « Projet M2 Data Science IMSP – SmartGrid Analytics ».
3. Visibilité :
   * **Public** : n'importe qui (dont l'enseignante) peut consulter le dépôt avec le lien. Le plus simple.
   * **Private** : seuls les invités voient le dépôt (il faudra inviter l'enseignante, étape 4).
4. Ne **pas** cocher « Add a README » (le projet en a déjà un) → **Create repository**.

## 2. Créer un jeton d'accès (une seule fois, chacun pour son compte)
GitHub n'accepte plus le mot de passe dans le terminal.
**Settings → Developer settings → Personal access tokens → Tokens (classic) → Generate new token (classic)** :
cocher `repo`, durée 30 jours, **Generate**, puis copier le jeton (il ne s'affiche qu'une fois). Il servira
de mot de passe lors du premier `git push`.

## 3. Envoyer le projet (Michaël, terminal Ubuntu)
```bash
sudo apt install -y git
git config --global user.name  "Michaël KLOTOE"
git config --global user.email "adresse-du-compte-github@exemple.com"

cd ~/Téléchargements
unzip smartgrid-analytics.zip && cd smartgrid-analytics
git init -b main
git add .
git commit -m "SmartGrid Analytics : NoSQL, entrepôt, ETL, OLAP, Metabase, rapport"
git remote add origin https://github.com/IDENTIFIANT_MICHAEL/smartgrid-analytics.git
git push -u origin main          # utilisateur : identifiant GitHub · mot de passe : le jeton
```
Le fichier `.gitignore` exclut automatiquement les données générées (`data/`, `sorties/`) et la sauvegarde
`.dump`, trop volumineuses pour GitHub (limite de 100 Mo par fichier).

## 4. Donner accès à Mohamed et à l'enseignante
Dans le dépôt : **Settings → Collaborators → Add people**.
* Saisir l'identifiant GitHub de **Mohamed** → il reçoit une invitation par e-mail et doit l'**accepter**
  (ou https://github.com/notifications). Il peut alors modifier le dépôt.
* Dépôt **privé** : inviter de la même façon l'identifiant GitHub (ou l'e-mail) de l'enseignante.
  Dépôt **public** : lui envoyer simplement le lien `https://github.com/IDENTIFIANT_MICHAEL/smartgrid-analytics`.

## 5. Travailler à deux (Mohamed, Windows)
1. Installer **Git for Windows** (https://git-scm.com/download/win), options par défaut.
2. Dans *Git Bash* :
   ```bash
   git config --global user.name  "Mohamed SABI KPARE"
   git config --global user.email "adresse-du-compte-github@exemple.com"
   git clone https://github.com/IDENTIFIANT_MICHAEL/smartgrid-analytics.git
   cd smartgrid-analytics
   ```
3. Cycle de travail, pour chacun des deux, à chaque séance :
   ```bash
   git pull                         # récupérer le travail de l'autre AVANT de commencer
   # ... modifications ...
   git add .
   git commit -m "Message clair : ce qui a changé"
   git push
   ```
   Si `git push` est refusé (l'autre a poussé entre-temps) : `git pull`, puis `git push` à nouveau.

## 6. Ouvrir le notebook dans Colab depuis GitHub
Colab → **Fichier → Ouvrir un notebook → onglet GitHub** → coller l'URL du dépôt → choisir
`notebooks/SmartGrid_Analytics_Colab.ipynb`. (Dépôt privé : cocher « Inclure les dépôts privés » et
autoriser Colab.) Avant la remise : *Exécution → Tout exécuter*, puis **Fichier → Enregistrer une copie
dans GitHub** pour que le notebook déposé contienne tous les résultats affichés.

## 7. Avant la remise du 15 décembre
* Vérifier que le README s'affiche bien sur la page d'accueil du dépôt.
* Ajouter les captures Metabase et le rapport final dans `rapport/`, puis `git add`, `commit`, `push`.
* Option : **Releases → Create a new release** (`v1.0`) pour figer la version remise.
