def calculate_trust_score(
    email_valid,
    domain_result,
    url_features,
    content_features,
    ml_result
):
    """
    Calculate a trust score from 0 to 100
    and explain the detected risk indicators.
    """

    score = 100.0
    reasons = []

    # 1. Machine Learning
    ml_probability = float(
        ml_result.get("phishing_probability", 0.0)
    )
    ml_probability = max(0.0, min(1.0, ml_probability))

    score -= ml_probability * 50

    if ml_probability >= 0.5:
        reasons.append(
            "The machine learning model detected "
            "a high risk of phishing or spam."
        )

    # 2. Email format
    if not email_valid:
        score -= 15
        reasons.append("The sender email format is invalid.")

    # 3. Domain checks
    if domain_result["suspicious_domain"]:
        score -= 10
        reasons.append(
            "The sender domain contains a potentially suspicious keyword."
        )

    if not domain_result["domain_exists_format"]:
        score -= 10
        reasons.append("The sender domain format is invalid.")

    # 4. URL analysis
    for url in url_features:

        if not url["uses_https"]:
            score -= 8
            reasons.append(
                "A URL does not use HTTPS."
            )

        if url.get("domain_mismatch", False):
            score -= 5
            reasons.append(
                "A URL domain differs from the sender domain."
            )

        if url["has_ip_address"]:
            score -= 15
            reasons.append(
                "A URL uses an IP address instead of a domain."
            )

        if url["has_many_dots"]:
            score -= 5
            reasons.append(
                "A URL contains many dots in its hostname."
            )

        if url["suspicious_word"]:
            score -= 8
            reasons.append(
                "A URL contains a potentially suspicious keyword."
            )

    # 5. Email content
    suspicious_count = content_features[
        "number_of_suspicious_phrases"
    ]

    score -= min(suspicious_count * 4, 16)

    if suspicious_count > 0:
        reasons.append(
            f"The email contains {suspicious_count} "
            "potentially suspicious phrase(s)."
        )

    # 6. Final score
    score = round(max(0, min(100, score)))

    if score < 50:
        classification = "Potential Phishing"
    elif score < 70:
        classification = "Suspicious - Review Required"
    else:
        classification = "Likely Legitimate"

    if not reasons:
        reasons.append(
            "No obvious suspicious indicators were detected."
        )

    return {
        "trust_score": score,
        "classification": classification,
        "reasons": list(dict.fromkeys(reasons))
    }