import pandas as pd

df = pd.read_csv("data/phishing_email.csv")

print("Total emails:", len(df))
print("\nColumns:", df.columns.tolist())
print("\nLabels:")
print(df["label"].value_counts())
print("\nMissing values:")
print(df.isnull().sum())
print("\nDuplicate emails:", df["text_combined"].duplicated().sum())
df_clean = df.drop_duplicates(subset=["text_combined"])

df_clean.to_csv("data/cleaned_emails.csv", index=False)

print("\nCleaned emails:", len(df_clean))
print("Cleaned dataset saved successfully!")
print("\nExample for label 0:")
print(df_clean[df_clean["label"] == 0]["text_combined"].iloc[0][:500])

print("\nExample for label 1:")
print(df_clean[df_clean["label"] == 1]["text_combined"].iloc[0][:500])