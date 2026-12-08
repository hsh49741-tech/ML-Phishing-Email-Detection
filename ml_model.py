import os
from pathlib import Path

import joblib

# Accept an authorised local artifact without keeping it in the repository.
model_override = os.environ.get("PHISHGUARD_MODEL_PATH")
MODEL_PATH = (
    Path(model_override).expanduser().resolve()
    if model_override
    else Path(__file__).resolve().parent / "random_forest_model.pkl"
)
if not MODEL_PATH.is_file():
    raise FileNotFoundError(
        "The PhishGuard Random Forest model is missing. Set PHISHGUARD_MODEL_PATH "
        "to your authorised local random_forest_model.pkl file."
    )

model = joblib.load(MODEL_PATH)


def predict_email(subject, body):
    # Combine subject and email body
    email_text = subject + " " + body

    # Predict using the trained ML model
    prediction = int(model.predict([email_text])[0])

    # Probability of spam/phishing class (label 1)
    classes = list(model.classes_)
    phishing_index = classes.index(1)
    probability = float(
        model.predict_proba([email_text])[0][phishing_index]
    )

    if prediction == 1:
        result = "Potential Phishing"
    else:
        result = "Legitimate"

    return {
        "model_used": "Random Forest",
        "phishing_probability": probability,
        "prediction": result
    }
