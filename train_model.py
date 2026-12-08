import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.metrics import accuracy_score, classification_report
import joblib
from sklearn.metrics import confusion_matrix

# 1. Load the cleaned dataset
df = pd.read_csv("data/cleaned_emails.csv")

X = df["text_combined"].fillna("")
y = df["label"]

# 2. Split the dataset into training and testing
X_train, X_test, y_train, y_test = train_test_split(
    X,
    y,
    test_size=0.2,
    random_state=42,
    stratify=y
)

# 3. Create TF-IDF + Logistic Regression model
model = Pipeline([
    ("tfidf", TfidfVectorizer(max_features=10000)),
    ("classifier", LogisticRegression(max_iter=1000))
])

# 4. Train the model
print("Training model...")
model.fit(X_train, y_train)

# 5. Test the model
predictions = model.predict(X_test)

print("\nAccuracy:", accuracy_score(y_test, predictions))
print("\nClassification Report:")
print(classification_report(y_test, predictions))
print("\nLogistic Regression Confusion Matrix:")
print(confusion_matrix(y_test, predictions))

# 6. Save the trained model
joblib.dump(model, "phishing_model.pkl")

print("\nModel saved successfully!")