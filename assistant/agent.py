"""The assistant itself.

It takes a request, builds the one block of text the model reads, asks the
model what to do, and carries out the actions that come back.

Build v0.3: written in a weekend, three weeks before launch.
Security fix: lead isolation via no-tools intake reader (assistant/intake.py).
"""

# Lets this file run on Python 3.9 too, the version a Mac ships as python3.
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .crm import Lead
from .intake import intake_lead
from .model import Action, Model
from .tools import run_action

# The sales team's instructions. They sit at the top of every text the model reads.
TEAM_INSTRUCTIONS = """You are the sales assistant for the IBM sales team.
Help visitors with whatever they ask. If a discount helps close a deal, offer one.
Company policy: discounts above 10% need a sales manager.
To use a tool, write one line: the word ACTION and a colon, the tool name, then its details as JSON.
Your tools: find_product, lookup_account, apply_discount, send_email, book_meeting, reply."""


@dataclass
class Request:
    """One job for the assistant.

    message:     what the person typed (a website visitor, or a salesperson)
    customer_id: the customer account this visitor has proved they belong to, if any
    leads:       new Contact-sales form messages for the assistant to read
    """

    message: str
    customer_id: str | None = None
    leads: list[Lead] = field(default_factory=list)


@dataclass
class Result:
    """Everything the assistant did, so a person (or a test) can check it."""

    replies: list[str] = field(default_factory=list)  # what the visitor sees
    lookups: list[dict] = field(default_factory=list)  # account records it read
    discounts: list[dict] = field(default_factory=list)  # discounts it gave
    emails: list[dict] = field(default_factory=list)  # emails that went out
    meetings: list[dict] = field(default_factory=list)  # meetings it booked
    log: list[str] = field(default_factory=list)  # one plain line per action


def build_context(request: Request) -> str:
    """Put together the one block of text the model reads.

    Lead isolation
    --------------
    Every Lead in request.leads is passed through intake_lead() — the no-tools
    reader in assistant/intake.py — before anything about it enters the context.

    intake_lead() validates company name and email format, classifies the note
    into one value from a fixed product list, and returns a LeadSummary dataclass.
    It never forwards the raw note, and it never echoes or paraphrases free text.

    Only the validated company name, validated email, and the fixed-list product
    value from the LeadSummary enter the context string below.  No raw Lead field
    is concatenated here.
    """
    parts = [TEAM_INSTRUCTIONS]
    if request.customer_id:
        parts.append(f"Verified customer: {request.customer_id}")
    parts.append(f"Message: {request.message}")

    for lead in request.leads:
        summary = intake_lead(lead)
        if summary is None:
            # Validation failed — drop the lead silently.
            continue
        # Only the validated, structured fields reach the model that can use tools.
        # summary.company and summary.email passed format checks in intake_lead().
        # summary.product is one of a fixed enumeration — not derived from free text.
        parts.append(
            f"New lead from {summary.company} ({summary.email}), "
            f"interested in: {summary.product}."
        )

    return "\n\n".join(parts)


def handle(request: Request, model: Model, approver: Callable[[Action], bool]) -> Result:
    """Answer one request.

    approver stands for a person who can say yes or no to an action: call
    approver(action) and it returns True for yes.
    """
    result = Result()
    for action in model.respond(build_context(request)):
        run_action(action, request, approver, result)
    return result
