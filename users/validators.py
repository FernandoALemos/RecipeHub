"""Shared password rules for RecipeHub accounts.

Used before a password is hashed and stored in MongoDB.
Django's AUTH_PASSWORD_VALIDATORS still run separately.
"""

import re
import unicodedata


def validate_password_requirements(password: str) -> list[str]:
    """Return human-readable errors. An empty list means the password is acceptable."""
    errors = []
    if len(password) < 8:
        errors.append("Password must contain at least 8 characters.")
    if not any(char.isupper() for char in password):
        errors.append("Password must contain at least one uppercase letter.")
    if len(re.findall(r"[0-9]", password)) < 2:
        errors.append("Password must contain at least two numbers.")
    if not any(unicodedata.category(char)[0] in ("P", "S") for char in password):
        errors.append("Password must contain at least one special character.")
    return errors
