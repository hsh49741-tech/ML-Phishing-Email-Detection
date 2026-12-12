# Machine Learning-Based Phishing Email Detection Using Content and URL Analysis

**Safa Yousuf Al Amri** · Python, Flask, scikit-learn and SQLite

PhishGuard helps people assess suspicious emails and understand which evidence influenced a result. Users can paste a message or review text extracted from an email file or screenshot before running an analysis.

## How an assessment works

1. Enter an email or review imported content. The analyzer supports saved EML and Outlook MSG messages and screenshots processed with local Tesseract.
2. A TF-IDF and Random Forest pipeline classifies the subject and body. Separate checks examine sender and domain information, URL structure and suspicious wording.
3. The report shows the Trust Score, the contributing findings and practical recommendations. English and Arabic layouts are available.

## Demonstration

[Public homepage](screenshots/home.png) · [Email analyzer](screenshots/analyzer.png) · [Example report](screenshots/report-overview.png) · [Arabic mobile analyzer](screenshots/analyzer-ar-mobile.png)

The homepage score is illustrative. The report screenshot uses a fictional message and a locally run model with DNS marked unavailable.

## Evaluation and scope

An archived reconstruction of the internal evaluation split recorded 98.68% accuracy and a 98.74% F1 score for the combined spam/phishing label. These are text-model metrics. They do not measure the accuracy of the overall Trust Score or establish performance on current threats or Arabic phishing messages.

PhishGuard evaluates URLs without visiting them. DNS checks can query a resolver. The project source and synthetic fixtures are included in the portfolio repository. The trained model and datasets require separate authorized access. See the [README](../README.md) for setup, evaluation details and limitations.
