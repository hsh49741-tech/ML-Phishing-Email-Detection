# Machine Learning-Based Phishing Email Detection Using Content and URL Analysis

PhishGuard is a Flask application that helps students and everyday email users assess suspicious messages and understand the evidence behind the result. It combines a trained text classifier with separate sender, domain, link and content checks. The report explains the indicators and suggests actions the user can take.

[Portfolio presentation](docs/portfolio.md)

## Features

- **Email intake.** Paste an email, import an `.eml` or Outlook `.msg`, or extract text from a screenshot with local Tesseract. Imported text remains editable and requires confirmation before analysis.
- **Analysis and reporting.** Review the Overview, Email Evidence, Domain & URLs and Recommendations views. The visual scan and Solar scene present progress and category. The numeric Trust Score and model percentage in the authenticated live report use manual Reveal. Replay is a separate action. Printing produces a dedicated summary after Reveal.
- **Guest and member workflows.** Guests can run up to three successful Quick Scans per pass. Members get a dashboard, private and filterable History, optional saved reports, bulk analysis of supported files and CSV/XLSX rows, and an XLSX results export.
- **Account and learning tools.** The interface includes English and Arabic with RTL support, theme and motion settings, a checklist, a phishing-awareness game, and administrator account management and lifecycle activity. Cyber Buddy can use a separate optional local Ollama assistant.

## Screenshots

| Public home | Email Analyzer |
| --- | --- |
| ![PhishGuard public home](docs/screenshots/home.png) | ![Authenticated Email Analyzer](docs/screenshots/analyzer.png) |

- [Report Overview with the score revealed](docs/screenshots/report-overview.png)
- [Arabic Email Analyzer on mobile](docs/screenshots/analyzer-ar-mobile.png)

The screenshots were captured from a local copy with a disposable database and fictional inputs. The public landing card is labelled as an illustrative example. The Overview screenshot shows a completed analysis using the frozen classifier with DNS forced to the unavailable path so that the sample stayed local.

## Architecture

```text
Browser (Jinja views, CSS, JavaScript)
  └── Flask: input review, authenticated routes and access checks
       ├── Subject + body → persisted TF-IDF → Random Forest prediction
       ├── Sender/domain checks + URL and phrase rules → contextual indicators
       ├── Prediction + rule deductions → Trust Score and recommendations
       ├── SQLite → accounts, History summaries and optional report snapshots
       └── Optional local components → Tesseract OCR and Ollama assistant
```

| Area | Source |
| --- | --- |
| Flask entry point and analysis coordination | `app.py`, `analysis_upload.py`, `localization.py` |
| MIME, Outlook, screenshots and bulk input | `email_upload.py`, `outlook_msg.py`, `screenshot_layout.py`, `bulk_analysis.py`, `bulk_workbook.py` |
| Inference and scoring | `ml_model.py`, `scorer.py`, `email_checker.py`, `url_checker.py`, `content_checker.py` |
| Data, access and account workflows | `database.py`, `migrations/`, `account.py`, `access_control.py`, `analysis_history.py`, `saved_reports.py`, `admin.py`, `account_lifecycle.py`, `password_recovery.py` |
| Interface and regression tests | `templates/`, `static/`, `translations.json`, `tests/` |

The classifier consumes the concatenated subject and body. URL extraction scans the body. The scoring layer starts at 100, subtracts up to 50 points according to the model's positive-class estimate, applies contextual deductions, then clamps and rounds the result. Categories are **Potential Phishing** (0–49), **Suspicious – Review Required** (50–69), and **Likely Legitimate** (70–100). The estimate, model label and Trust Score are distinct outputs.

## Run locally

Use Python 3.12. Install Node.js 20 or later to run the JavaScript tests. Run the following in PowerShell from this copy. The start-up command binds the Flask development server to loopback.

```powershell
py -3.12 -m venv .venv
$pgPython = '.\.venv\Scripts\python.exe'
& $pgPython -m pip install -r requirements.txt
$env:PHISHGUARD_SECRET_KEY = (& $pgPython -c 'import secrets; print(secrets.token_hex(32))')
$env:PHISHGUARD_MODEL_PATH = 'C:\path\to\authorised\random_forest_model.pkl'

& $pgPython .\database.py
$pgDb = (Resolve-Path .\phishguard.db).Path
& $pgPython .\migrate_guest_scan.py --database $pgDb
& $pgPython .\migrate_account_settings.py --database $pgDb
& $pgPython .\migrate_admin_roles.py --database $pgDb
& $pgPython .\migrate_saved_reports.py --database $pgDb
& $pgPython .\migrate_guest_scan_allowance.py --database $pgDb
& $pgPython .\migrate_account_lifecycle.py --database $pgDb
& $pgPython -m flask --app app run --host 127.0.0.1 --port 5057
```

Open <http://127.0.0.1:5057>. Use an unused port if another local PhishGuard instance is already running. These steps create a fresh SQLite file in the copy. Use that file for the migration commands. Keep the signing key stable across restarts if existing local sessions should stay valid. The values in [`.env.example`](.env.example) are a reference for shell or service configuration.

- **Optional flags.** Set `PHISHGUARD_ENABLE_SAVED_ANALYSIS_REPORTS=1` and/or `PHISHGUARD_ENABLE_ACCOUNT_DELETION=1` in the same terminal before starting Flask. Both are off by default.
- **OCR.** Obtain Tesseract and the English (`eng`) and Arabic (`ara`) language data from their official distributions. Put the executable on `PATH` or set `PHISHGUARD_TESSERACT`. If discovery cannot locate your language data, set `PHISHGUARD_TESSDATA` to the directory containing the `.traineddata` files.
- **Ollama.** Install and run Ollama locally, then obtain `llama3.1:latest` through Ollama under the applicable model terms. The application uses `http://localhost:11434`. The classifier and rules run independently of the assistant.
- **Administration and recovery.** Register a disposable account for any demo. To bootstrap an administrator on your own database, use `manage_admin.py promote --username <existing-username> --database <path>` in a trusted local terminal. See [account activity](ACCOUNT_ACTIVITY.md) and [password recovery](PASSWORD_RECOVERY.md) for migration, retention and reset details.

### Model and data

Ask the project owner for authorised access to the frozen `random_forest_model.pkl`. Its SHA-256 is `ac2a377058bb9f28ad566e6c9b70e3f2be4b007b9aeb1e19a78a3ea234a572fb`. Use `PHISHGUARD_MODEL_PATH` to point at this file outside the checkout. The loader also accepts a file at the checkout root by the original name. Joblib model files can execute code on loading, so use only the trusted owner-supplied artifact.

`check_dataset.py` and `train_random_forest.py` show the data preparation and training approach. The historical alternative training script is `train_model.py`. The scripts expect authorised local CSVs at `data/phishing_email.csv` and `data/cleaned_emails.csv`. Contact the owner for provenance and source permissions before obtaining any corpus. The repository carries the source and fictional fixtures, while the corpora and trained binaries require separate access. Training is separate from website operation and is unnecessary when the frozen model is available.

## Evaluation

The archived model evaluation applies to the frozen Random Forest pipeline, using a reconstructed internal evaluation partition. Exact deduplication was based on the combined email text. The deduplicated corpus comprised 82,078 rows, with 65,662 assigned to the reconstructed training partition and 16,416 to the evaluation partition using the documented stratified split. The evaluation checked that no exact combined text crossed these reconstructed partitions. The historical split and full corpus provenance remain unverified.

| Recorded measure | Result |
| --- | --- |
| Accuracy | 98.68% |
| Precision, positive class (spam/phishing label) | 98.76% |
| Recall, positive class | 98.72% |
| F1, positive class | 98.74% |
| Confusion matrix (actual rows, predicted columns; legitimate, spam/phishing order) | `[[7741, 106], [110, 8459]]` |

These figures describe internal text-model performance. They cannot establish the accuracy of the full Trust Score, effectiveness against emerging attacks, or performance on Arabic phishing messages. The model's training label combines spam and phishing.

## Regression tests

With the authorised artifact configured, run the tests from the checkout root. Python tests create their own isolated database fixtures. The JavaScript test runner uses Node's built-in testing framework.

```powershell
& $pgPython -m unittest discover -s tests
$pgJsTests = Get-ChildItem .\tests\*.test.js | ForEach-Object { $_.FullName }
& node --test $pgJsTests
```

The [synthetic upload fixtures](testing_assets/email_upload/README.md) support manual review of MIME and screenshot behaviour. Every address and link in those fixtures is fictional.

## Limitations and operational notes

- Results support human judgement. Sender format and DNS/MX observations cannot authenticate a sender. HTTPS scheme detection does not verify a certificate or destination. URL analysis uses structure and heuristics without visiting links or scanning attachments for malware.
- DNS can send the extracted sender domain to a configured public resolver. Offline replies and reserved `.example` domains require careful interpretation. OCR extraction can be incomplete and users must review it.
- Local Ollama is optional and its explanations may be wrong. Saved reports are privacy-minimised snapshots and cannot reconstruct the original email. Deployment beyond a trusted local environment requires a separate security and configuration review.
- Existing upstream notices are documented in [Frontend provenance](FRONTEND_NOTICES.md). The fonts and icons keep their bundled notices. Redistribution rights for the model, datasets and project-owned parts should be confirmed before broader sharing.
