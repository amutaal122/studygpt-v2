"""Who counts as a student. The only evidence used is the email address inside the verified sign-in token.

A school address proves access to a school mailbox, not enrolment: staff and some alumni have one too.
"""

from datetime import datetime, timezone

from app.config import Settings
from app.models import User

# Anyone can open an account here, so these never qualify by domain, even if someone allowlists one by mistake.
FREE_MAIL = frozenset({
    "gmail.com", "googlemail.com", "yahoo.com", "ymail.com", "rocketmail.com", "outlook.com", "hotmail.com", "live.com",
    "msn.com", "icloud.com", "me.com", "mac.com", "aol.com", "proton.me", "protonmail.com", "pm.me", "gmx.com", "gmx.net",
    "mail.com", "zoho.com", "yandex.com", "yandex.ru", "mail.ru", "tutanota.com", "tuta.com", "fastmail.com", "hey.com",
})


def _listed(value: str) -> set[str]:
    return {v.strip().lower().lstrip("@") for v in value.split(",") if v.strip()}


def _academic(labels: list[str]) -> bool:
    """name.edu, name.edu.pk, name.ac.uk. The bare suffix ("edu.pk") is nobody's school."""
    if len(labels) >= 2 and labels[-1] == "edu":
        return True
    return len(labels) >= 3 and labels[-2] in ("edu", "ac") and len(labels[-1]) == 2


def is_student_email(email: str | None, settings: Settings) -> bool:
    """Fails closed: a missing or malformed address is not a student."""
    addr = (email or "").strip().lower()
    local, at, domain = addr.rpartition("@")
    labels = domain.split(".")
    if not at or not local or "@" in local or not domain.isascii() or any(c.isspace() for c in addr) or not all(labels):
        return False
    if addr in _listed(settings.student_emails):
        return True
    if domain in FREE_MAIL:
        return False
    if any(domain == d or domain.endswith("." + d) for d in _listed(settings.student_domains)):
        return True
    return _academic(labels)


def proven_email(claims: dict) -> str | None:
    """The address, only if this sign-in went through its mailbox (an emailed code or link). A password sign-up proves
    nothing when a Supabase project has "Confirm email" off, so it does not count, whatever the project's settings."""
    methods = {m.get("method") for m in claims.get("amr") or [] if isinstance(m, dict)}
    # "email/signup": a first-time sign-in through the emailed link
    return claims.get("email") if methods & {"otp", "magiclink", "email/signup"} else None


def sync_student(user: User, email: str | None, settings: Settings) -> bool:
    """Re-check on every request, so a changed address or a shortened allowlist takes effect at once.
    Returns True when the row changed."""
    ok = is_student_email(email, settings)
    proof = email.strip().lower() if ok and email else None
    if user.is_student == ok and user.student_email == proof:
        return False
    user.is_student, user.student_email = ok, proof
    user.student_verified_at = datetime.now(timezone.utc) if ok else None
    return True
