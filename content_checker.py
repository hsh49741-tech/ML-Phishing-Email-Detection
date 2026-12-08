def analyze_content(subject, body):
    text = (subject + " " + body).lower()

    suspicious_phrases = [
        "verify your account",
        "verify your identity",
        "confirm your account",
        "update your account",
        "reset your password",
        "click here",
        "urgent",
        "immediately",
        "account suspended",
        "account locked",
        "confirm your password",
        "enter your password",
        "security alert",
        "payment required"
    ]

    found_phrases = []

    for phrase in suspicious_phrases:
        if phrase in text:
            found_phrases.append(phrase)

    return {
        "suspicious_phrases_found": found_phrases,
        "number_of_suspicious_phrases": len(found_phrases),
        "has_suspicious_content": len(found_phrases) > 0
    }