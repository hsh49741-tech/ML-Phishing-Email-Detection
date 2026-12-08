# PhishGuard email upload test assets

These eight files are synthetic. The screenshots were drawn locally and show no real accounts or private information. The addresses and links are fixtures. Keep the URLs as text during testing.

| Pair | Expected sender | Expected subject | Expected body and links | What to check |
| --- | --- | --- | --- | --- |
| 01_workshop | events@university.example | Invitation to the Cybersecurity Workshop | A workshop invitation for Monday at 10:00 AM, with a request to reply. No URLs. | Plain-text MIME and a desktop screenshot with a visible Gmail-style navigation rail. |
| 02_verification | security@account-check.example | Urgent: Verify Your Account | A 24-hour suspension warning and https://account-check.example/verify. | HTML-only MIME, its link destination, and a wrapped subject in a narrow screenshot. The urgency and verification request are the suspicious cues. |
| 03_bank_notice | alerts@secure-bank.example | New Login Notification | A login alert directing the reader to official support. No URLs. | Multipart plain-text/HTML alternatives, a synthetic binary attachment that should be ignored, and a compact dark desktop screenshot with an unbracketed sender address. |
| 04_storage_notice | support@cloud-storage.example | Your Storage Plan Needs Attention | A near-full storage warning and https://cloud-storage.example/settings. | UTF-8 quoted-printable text and a narrow screenshot where the subject and sender name are similar in size. Treat this as an ambiguous example. |

1. Sign in and open Email Analyzer. Select **Email Screenshot** for the PNG or **Email File** for the matching EML.
2. Select **Extract for review** and compare the sender, subject, body, and displayed URLs with the expected fields. On PNG drafts, **Show full OCR transcript** includes raw OCR, which may contain interface text. The editable body is the text submitted for analysis.
3. Edit a field and check that the draft stays editable. Confirm the review, change a field again, and check that confirmation clears and Analyze is disabled until you confirm again.
4. Confirm and run the scan. On the authenticated dashboard, reveal the numerical Trust Score manually after the Solar scene. Replay also requires a separate action.

Blank lines and wrapping can differ between the PNG draft and its matching EML. The scenarios describe the example content. They do not prescribe a classifier result or Trust Score.
