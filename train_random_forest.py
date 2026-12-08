import pandas as pd
import joblib

from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.ensemble import RandomForestClassifier
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

# 1. Load cleaned dataset
df = pd.read_csv("data/cleaned_emails.csv")

X = df["text_combined"].fillna("")
y = df["label"]

# 2. Split data (same split as Logistic Regression)
X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.2,
    random_state=42,
    stratify=y
)

# 3. Create Random Forest model
model = Pipeline([
    ("tfidf", TfidfVectorizer(max_features=5000)),
    ("classifier", RandomForestClassifier(
        n_estimators=100,
        random_state=42,
        n_jobs=-1
    ))
])

# 4. Train the model
print("Training Random Forest...")
model.fit(X_train, y_train)

# 5. Evaluate model
predictions = model.predict(X_test)

print("\nRandom Forest Accuracy:", accuracy_score(y_test, predictions))
print("\nClassification Report:")
print(classification_report(y_test, predictions))

print("\nConfusion Matrix:")
print(confusion_matrix(y_test, predictions))

# 6. Save model
joblib.dump(model, "random_forest_model.pkl")

print("\nRandom Forest model saved successfully!")