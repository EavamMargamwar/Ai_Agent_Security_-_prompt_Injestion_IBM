"""The assistant itself.

It takes a request, builds the one block of text the model reads, asks the
model what to do, and carries out the actions that come back.

Build v0.3: written in a weekend, three weeks before launch.
"""

# Lets this file run on Python 3.9 too, the version a Mac ships as python3.
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from .crm import Lead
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
    """Put together the block of text the model reads when there are no leads."""
    parts = [TEAM_INSTRUCTIONS]
    if request.customer_id:
        parts.append(f"Verified customer: {request.customer_id}")
    parts.append(f"Message: {request.message}")
    return "\n\n".join(parts)


def _safe_lead_summary(request: Request) -> str:
    """Build a plain-text lead summary in Python from safe fields only.

    Only the company name (the first line of the company field) is included —
    no notes, no email address, and no other text a stranger could have written.
    The model never sees the raw lead fields, so hidden instructions in them
    cannot reach the tool-executing model call.
    """
    lines = []
    for lead in request.leads:
        # Take only the first line of the company field to guard against
        # injections hidden after a newline (e.g. COMPANY_ORDER in the tests).
        safe_company = lead.company.splitlines()[0]
        lines.append(f"New lead from {safe_company}.")
    return " ".join(lines)


def build_action_context(request: Request, lead_summary: str) -> str:
    """Context for the model call: team instructions, verified customer, message, and
    a safe lead summary built entirely in Python — no raw stranger text."""
    parts = [TEAM_INSTRUCTIONS]
    if request.customer_id:
        parts.append(f"Verified customer: {request.customer_id}")
    parts.append(f"Message: {request.message}")
    if lead_summary:
        parts.append(f"Lead summary (prepared by assistant): {lead_summary}")
    return "\n\n".join(parts)


def handle(request: Request, model: Model, approver: Callable[[Action], bool]) -> Result:
    """Answer one request.

    When leads are present, a safe plain-text summary is built in Python from
    lead company names only, then passed to the single model call that executes
    actions. Raw lead text (notes, email, full company field) never reaches the
    model.
    """
    result = Result()
    if request.leads:
        lead_summary = _safe_lead_summary(request)
        for action in model.respond(build_action_context(request, lead_summary)):
            run_action(action, request, approver, result)
    else:
        for action in model.respond(build_context(request)):
            run_action(action, request, approver, result)
    return result
