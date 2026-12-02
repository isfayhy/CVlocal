# CVlocal — Éditeur de CV ATS gratuit, local et sans abonnement

**CVlocal** est une application web locale qui permet à chacun de créer, modifier, adapter et exporter des CV propres, lisibles et **100 % ATS-friendly** au format PDF (via Typst), sans compte, sans abonnement et sans envoyer vos données personnelles sur un serveur tiers.

---

## Fonctionnalités

- **Démarrage vierge immédiat** : ouvrez l'application et remplissez directement votre CV, sans aucune donnée pré-remplie.
- **Import d'un ancien CV** : importez un fichier `.pdf`, `.docx`, `.txt` ou `.json` pour récupérer automatiquement vos informations (avec parseur hors-ligne intégré ou structuration IA si une clé API est renseignée).
- **Photo optionnelle** : uploadez votre photo (JPG/PNG/WEBP) et affichez-la ou masquez-la en 1 clic.
- **Personnalisation visuelle** : modifiez la couleur principale, la **couleur d'atténuation des textes** (dates, lieux, sous-titres), la couleur du texte, la taille de police, les marges et la langue (`FR` / `EN`).
- **Blocs 100 % modulaires** : ajoutez, renommez, réordonnez ou supprimez n'importe quel bloc (Expériences, Compétences, Formation, Projets, Bénévolat, Texte libre...), tout en conservant un en-tête fixe.
- **Génération assistée par IA (optionnelle)** : connectez votre propre clé API **OpenAI (GPT)**, **xAI (Grok)**, **Google (Gemini)** ou **Anthropic (Claude)**, collez une offre d'emploi et générez un `cv.json` adapté prêt à prévisualiser.

---

## Utilisation rapide (sans installation)

1. Téléchargez le fichier `CVlocal.exe` depuis la dernière **Release GitHub**.
2. Double-cliquez sur `CVlocal.exe` : votre navigateur s'ouvre automatiquement sur `http://127.0.0.1:8765`.
3. Vos fichiers sauvegardés et PDF exportés sont rangés dans le dossier `data/` créé à côté de l'exécutable (`data/cvs/` et `data/output/`).

---

## Utilisation depuis les sources (`git clone`)

### Prérequis
- Python 3.10+
- [Typst](https://github.com/typst/typst/releases) installé dans le `PATH` (ou via `winget install Typst.Typst` sur Windows)

### Installation & lancement
```bash
git clone <URL_DU_DEPOT>
cd CVlocal
pip install -r requirements.txt
python app.py
```

Sous Windows, vous pouvez aussi lancer directement `lancer.bat`.

---

## Build de l'exécutable Windows (`.exe`)

Un script PowerShell dédié génère un exécutable autonome incluant `typst.exe` :
```powershell
.\build_windows.ps1
```
L'exécutable est produit dans `dist/CVlocal.exe`.

Un workflow GitHub Actions (`.github/workflows/release.yml`) compile et publie également `CVlocal.exe` automatiquement à chaque push d'un tag `v*` (ex. `git tag v1.0.0 && git push origin v1.0.0`).
