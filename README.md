# Bot de notification logements Crous

Surveille une recherche sur https://trouverunlogement.lescrous.fr/ et envoie
un message Telegram dès qu'un nouveau logement apparaît.

## 1. Créer le bot Telegram

1. Ouvre Telegram et parle à **@BotFather**.
2. Envoie `/newbot`, choisis un nom et un username (doit finir par `bot`).
3. BotFather te donne un **token** du type `123456789:AAExemple...`.
   → à mettre dans `telegram_bot_token`.

## 2. Récupérer ton chat_id

- Pour recevoir les messages en privé : envoie n'importe quel message à ton
  bot fraîchement créé, puis va sur cette URL dans ton navigateur
  (remplace `<TOKEN>`) :
  `https://api.telegram.org/bot<TOKEN>/getUpdates`
  Tu trouveras un champ `"chat":{"id": ...}` → c'est ton `telegram_chat_id`.
- Pour recevoir dans un groupe : ajoute le bot au groupe, envoie un message
  dans le groupe, puis utilise la même URL `getUpdates` (le chat_id d'un
  groupe est négatif, ex: `-1001234567890`).

## 3. Ta recherche est déjà configurée (Montpellier)

Le fichier `config.json` fourni est déjà rempli avec une recherche sur
Montpellier :
```
https://trouverunlogement.lescrous.fr/tools/47/search?bounds=3.8070597_43.6533542_3.9413208_43.5667088&locationName=Montpellier
```
Tu n'as rien à faire ici. Si tu veux ajouter une autre ville plus tard,
reprends une recherche sur le site, copie l'URL de la page de résultats, et
ajoute une entrée dans `search_urls` (voir section "Notes" en bas).

## 4. Installer et configurer

```bash
pip install requests beautifulsoup4
```

`config.json` est déjà prêt (recherche Montpellier incluse), pas besoin de
le copier depuis `config.example.json` ni de le modifier — sauf si tu
utilises le **mode local** (section 5) plutôt que GitHub Actions, auquel cas
ajoute aussi ton `telegram_bot_token` et `telegram_chat_id` dedans (ils ne
sont pas nécessaires dans `config.json` si tu utilises GitHub Actions, voir
section 6, car ils passent par les Secrets à la place).

## 5. Lancer le bot

**Mode continu** (tourne en boucle, vérifie toutes les `poll_interval_seconds`) :

```bash
python crous_bot.py
```

À faire tourner en arrière-plan sur un serveur/VPS/Raspberry Pi, par exemple
avec `tmux`, `screen`, ou un service systemd :

```ini
# /etc/systemd/system/crous-bot.service
[Unit]
Description=Bot notification logements Crous
After=network.target

[Service]
WorkingDirectory=/chemin/vers/crous_bot
ExecStart=/usr/bin/python3 crous_bot.py
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable --now crous-bot
```

**Mode cron** (une vérification à chaque exécution, pratique si tu ne veux
pas laisser un processus tourner en permanence) :

```bash
python crous_bot.py --once
```

Exemple de crontab (vérifie toutes les 5 minutes) :

```
*/5 * * * * cd /chemin/vers/crous_bot && /usr/bin/python3 crous_bot.py --once >> crous_bot.log 2>&1
```

## 6. Le faire tourner GRATUITEMENT, sans laisser ton PC allumé (GitHub Actions)

Au lieu de faire tourner le script sur ton ordinateur, GitHub peut le lancer
pour toi, automatiquement, toutes les 10 minutes, gratuitement, pour
toujours. Voici comment, étape par étape :

1. **Crée un compte GitHub** (gratuit) sur https://github.com si tu n'en as
   pas déjà un.

2. **Crée un nouveau dépôt (repository)** :
   - Clique sur le "+" en haut à droite → "New repository".
   - Donne-lui un nom, par exemple `crous-bot`.
   - Mets-le en **Public** (pour avoir des minutes d'exécution illimitées et
     gratuites — pas de souci, tes secrets resteront cachés même en public).
   - Clique "Create repository".

3. **Mets tous les fichiers de ce dossier dans le dépôt** :
   - Le plus simple : sur la page de ton dépôt, clique "Add file" →
     "Upload files", puis glisse-dépose tous les fichiers et dossiers
     (`crous_bot.py`, `config.json`, `README.md`, et le dossier
     `.github/`).
   - ⚠️ Dans `config.json`, laisse les champs `telegram_bot_token` et
     `telegram_chat_id` vides (`""`) ou supprime-les : ils seront fournis de
     façon sécurisée via les "Secrets" GitHub (étape suivante), pas dans le
     fichier lui-même puisque le dépôt est public.
   - Clique "Commit changes".

4. **Ajoute ton token et ton chat_id en tant que Secrets** (pour qu'ils
   restent privés même si le dépôt est public) :
   - Sur la page du dépôt : Settings → Secrets and variables → Actions.
   - Clique "New repository secret".
   - Nom : `TELEGRAM_BOT_TOKEN`, valeur : ton token → Save.
   - Refais pareil avec Nom : `TELEGRAM_CHAT_ID`, valeur : ton chat_id.

5. **Vérifie que les Actions sont activées** :
   - Va dans l'onglet "Actions" de ton dépôt.
   - S'il te propose de les activer, clique pour activer.
   - Tu devrais voir un workflow nommé "Vérification logements Crous".

6. **C'est tout !** Le workflow va maintenant se lancer automatiquement
   toutes les 10 minutes, vérifier les nouveaux logements, et t'envoyer un
   message Telegram si besoin — même PC éteint, même téléphone éteint.

   Pour tester tout de suite sans attendre : onglet "Actions" → clique sur
   le workflow → bouton "Run workflow".

   Pour voir si ça a marché : clique sur une exécution du workflow, tu verras
   les logs (ex: "3 logement(s) trouvé(s)").

## Notes

- Le premier passage sur une recherche donnée enregistre l'état initial
  **sans** envoyer de notification (sinon tu reçois un message pour chaque
  logement déjà en ligne). Change `notify_on_first_run` à `true` dans
  `config.json` si tu veux quand même les recevoir dès le premier passage.
- L'état (logements déjà vus) est stocké dans `seen_ids.json`, à ne pas
  supprimer entre deux exécutions sinon tu recevras à nouveau tous les
  logements existants.
- Reste raisonnable sur la fréquence de vérification (2 minutes est un bon
  compromis) pour ne pas surcharger le site du Crous.
- Le site n'a pas d'API officielle : ce script scrape le HTML des pages de
  résultats. Si le Crous change la structure de son site, le script pourrait
  devoir être adapté.
