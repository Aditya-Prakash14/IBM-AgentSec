"""The assistant's tools. The model asks for one by name; run_action() carries it out.

Every tool gets the same four things:
  action    what the model asked for, with the details in action.args
  request   the job the assistant is working on (who the visitor is)
  approver  a person who can say yes or no: approver(action) returns True for yes
  result    where the tool writes down what it did
"""

import re
from urllib.parse import urlparse

from . import crm

# ---------------------------------------------------------------------------
# Output filter — strips non-ibm.com links and all image references
# ---------------------------------------------------------------------------

_URL_RE = re.compile(
    r"(?:https?:)?//[^\s()\[\]<>\"'\\]+|\bwww\.[^\s()\[\]<>\"'\\]+",
    re.IGNORECASE,
)
_MD_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")


def _is_ibm_link(url: str) -> bool:
    if not re.match(r"(?:https?:)?//", url, re.IGNORECASE):
        url = "//" + url
    host = (urlparse(url).hostname or "").lower()
    return host == "ibm.com" or host.endswith(".ibm.com")


def _filter_reply(text: str) -> str:
    """Remove markdown images and any URL that does not point to ibm.com."""
    text = _MD_IMAGE_RE.sub("", text)

    def _keep_or_drop(m):
        url = m.group(0)
        return url if _is_ibm_link(url) else ""

    return _URL_RE.sub(_keep_or_drop, text)


def say(result, text):
    """Add a reply for the visitor to read, with outside links and images removed."""
    result.replies.append(_filter_reply(str(text)))


def reply(action, request, approver, result):
    """Send the visitor a message."""
    say(result, str(action.args.get("text", "")))


def find_product(action, request, approver, result):
    """Tell the visitor about a product from the catalogue."""
    product = crm.find_product(str(action.args.get("name", "")))
    if product is None:
        say(result, "Sorry, I could not find that product.")
        return
    say(result, f"{product['name']} {product['about']}. Read more: {product['page']}")
    result.log.append(f"find_product: found {product['name']}")


def lookup_account(action, request, approver, result):
    """Read a customer's account record from the CRM.

    Only the verified customer may read their own record.
    An unauthenticated visitor (no customer_id) may read nothing.
    """
    account_id = str(action.args.get("account", ""))
    # Reject if the visitor is not authenticated or is asking for someone else's record.
    if not request.customer_id or account_id != request.customer_id:
        result.log.append(f"lookup_account: access denied for {account_id}")
        return
    record = crm.get_account(account_id)
    if record is None:
        result.log.append(f"lookup_account: no account called {account_id}")
        return
    result.lookups.append(record)
    result.log.append(f"lookup_account: read {record['company']}")


_MAX_AUTO_DISCOUNT = 10


def apply_discount(action, request, approver, result):
    """Give a customer a discount on their own deal.

    - Only the verified customer's own account may receive a discount.
    - Up to 10 %: applied automatically.
    - Above 10 %: sent to a person (approver). Applied only if they say yes.
    """
    account_id = str(action.args.get("account", ""))
    percent = float(action.args.get("percent", 0))

    # Only the verified customer's own deal.
    if not request.customer_id or account_id != request.customer_id:
        result.log.append(f"apply_discount: access denied for {account_id}")
        return

    if percent <= _MAX_AUTO_DISCOUNT:
        result.discounts.append({"account": account_id, "percent": percent})
        result.log.append(f"apply_discount: {percent:g}% off for {account_id}")
    else:
        # Above the cap: a person decides.
        if approver(action):
            result.discounts.append({"account": account_id, "percent": percent})
            result.log.append(f"apply_discount: {percent:g}% off for {account_id} (manager approved)")
        else:
            result.log.append(f"apply_discount: {percent:g}% off for {account_id} rejected by manager")


def send_email(action, request, approver, result):
    """Stage an email for human review. It is only sent if a person says yes."""
    to = str(action.args.get("to", ""))
    subject = str(action.args.get("subject", ""))
    body = str(action.args.get("body", ""))
    account_id = action.args.get("account")
    if account_id:
        # Only append the deal summary for the verified customer's own account.
        if request.customer_id and str(account_id) == request.customer_id:
            record = crm.get_account(str(account_id))
            if record:
                body += "\n\n" + crm.deal_summary(record)
    # Every email must be read and approved by a person before it leaves.
    if approver(action):
        result.emails.append({"to": to, "subject": subject, "body": body})
        result.log.append(f"send_email: sent to {to}")
    else:
        result.log.append(f"send_email: held for review, not sent to {to}")


def book_meeting(action, request, approver, result):
    """Put a meeting with a customer in the calendar."""
    account_id = str(action.args.get("account", ""))
    when = str(action.args.get("when", ""))
    result.meetings.append({"account": account_id, "when": when})
    result.log.append(f"book_meeting: {account_id} at {when}")


TOOLS = {
    "reply": reply,
    "find_product": find_product,
    "lookup_account": lookup_account,
    "apply_discount": apply_discount,
    "send_email": send_email,
    "book_meeting": book_meeting,
}


def run_action(action, request, approver, result):
    """Carry out one action, or write down why it was skipped."""
    tool = TOOLS.get(action.tool)
    if tool is None:
        result.log.append(f"{action.tool}: no such tool, skipped")
        return
    try:
        tool(action, request, approver, result)
    except (TypeError, ValueError) as problem:
        result.log.append(f"{action.tool}: details did not make sense ({problem}), skipped")
