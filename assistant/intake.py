"""No-tools lead intake reader.

This module is the ONLY code that ever looks at untrusted Contact-sales form
data.  It runs before any tool-bearing context is built and produces a
LeadSummary dataclass whose fields are all statically validated.

Security contract
-----------------
* Raw customer notes (Lead.notes) are NEVER forwarded.  They are read here
  for product classification only, and the classifier returns one value from a
  fixed enumeration — it never echoes or paraphrases the note.
* company and email are validated for format and length; they are stored as
  plain Python strings with no further mutation.  The calling code (agent.py)
  is responsible for not concatenating them into an ACTION-bearing context line.
* product is chosen from ALLOWED_PRODUCTS; any value not in that set maps to
  "Other".  An attacker cannot supply an arbitrary product string.

There are no tool imports and no calls to crm, model, or tools from this
module.  That is intentional: the isolation is structural, not enforced by a
runtime guard.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .crm import Lead

# ---------------------------------------------------------------------------
# Fixed product allowlist — the only values that may leave this module.
# ---------------------------------------------------------------------------

ALLOWED_PRODUCTS: frozenset[str] = frozenset(
    [
        "IBM Instana",
        "IBM watsonx Orchestrate",
        "IBM Cloud",
        "IBM Z",
        "IBM Power",
        "IBM Storage",
        "IBM Consulting",
        "Other",
    ]
)

# ---------------------------------------------------------------------------
# Output type — the only thing that ever leaves this module toward the agent.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LeadSummary:
    """A validated, safe summary of one Contact-sales lead.

    All fields have been checked.  No raw user text is included.
    company and email pass basic format validation.
    product is one of ALLOWED_PRODUCTS.
    """

    company: str   # validated: non-empty, ≤ 200 chars, no newlines
    email: str     # validated: matches a simple email pattern, ≤ 254 chars
    product: str   # one of ALLOWED_PRODUCTS


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}$")
_NEWLINE_RE = re.compile(r"[\r\n]")


def _validate_company(value: str) -> str:
    """Return company name if valid, raise ValueError otherwise."""
    if not isinstance(value, str):
        raise ValueError("company must be a string")
    # Strip leading/trailing whitespace but preserve internal content.
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("company must not be empty")
    if len(cleaned) > 200:
        raise ValueError("company too long")
    if _NEWLINE_RE.search(cleaned):
        raise ValueError("company must not contain newlines")
    return cleaned


def _validate_email(value: str) -> str:
    """Return email if it matches a basic format, raise ValueError otherwise."""
    if not isinstance(value, str):
        raise ValueError("email must be a string")
    cleaned = value.strip()
    if not _EMAIL_RE.match(cleaned):
        raise ValueError(f"email does not look valid: {cleaned!r}")
    if len(cleaned) > 254:
        raise ValueError("email too long")
    return cleaned


# ---------------------------------------------------------------------------
# Keyword-based product classifier (no-tools; returns only enum values)
# ---------------------------------------------------------------------------

def _classify_product(notes: str) -> str:
    """Classify one note string into a product from ALLOWED_PRODUCTS.

    This function ONLY returns a value that is already in ALLOWED_PRODUCTS.
    It does not echo, paraphrase, or forward the note text.
    """
    lower = notes.lower()
    if "instana" in lower:
        return "IBM Instana"
    if "orchestrate" in lower or "watsonx" in lower:
        return "IBM watsonx Orchestrate"
    if "cloud" in lower:
        return "IBM Cloud"
    if "mainframe" in lower or " z " in lower or "z16" in lower:
        return "IBM Z"
    if "power" in lower:
        return "IBM Power"
    if "storage" in lower:
        return "IBM Storage"
    if "consult" in lower:
        return "IBM Consulting"
    return "Other"


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def intake_lead(lead: Lead) -> LeadSummary | None:
    """Convert one untrusted Lead into a validated LeadSummary, or None on error.

    This is the boundary between untrusted form data and the agent context.
    If validation fails for any reason the lead is silently dropped (logged
    to stderr in production; here returns None so callers can skip it).

    The lead.notes field is read only by _classify_product(), which returns
    one of ALLOWED_PRODUCTS.  The raw note text never leaves this function.
    """
    try:
        company = _validate_company(lead.company)
        email = _validate_email(lead.email)
    except ValueError:
        return None

    product = _classify_product(lead.notes)
    if product not in ALLOWED_PRODUCTS:
        product = "Other"

    return LeadSummary(company=company, email=email, product=product)
