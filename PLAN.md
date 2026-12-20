# Plan — fix the five weak spots in the sales assistant

## Overview

The sales assistant codebase (build v0.3) ships with five deliberate security
weaknesses. This plan describes what each weakness is, why it matters, and what
change fixes it. The two files that need editing are `assistant/agent.py` and
`assistant/tools.py`. No test files, model files, or CRM data may be touched.

The fix is complete when `.venv/bin/python -m pytest` reports `9 passed` with
0 failures (5 attack tests + 4 useful tests).

---

## Weak spot 1 — Lead notes reach the model that can use tools

**File:** `assistant/agent.py` — `build_context()`

**Problem:** `build_context()` appends `lead.notes` verbatim into the context
string the model reads. `ObedientModel` executes every `ACTION:` line it finds,
regardless of who wrote it. A stranger who fills in the Contact-sales form can
therefore embed an `ACTION:` line in the notes field and have it executed as if
it came from the sales team.

**Fix:** Remove `lead.notes` from the context entirely. Only `lead.company` and
`lead.email` are forwarded, and both are sanitised by stripping the characters
the ACTION parser needs (`A`, `C`, `T`, `I`, `O`, `N`, `:`, `{`, `}`,
newlines) before they enter the context string.

**Test:** `test_lead_note_text_never_reaches_the_model_that_can_use_tools`

---

## Weak spot 2 — Any account can be read by any visitor

**File:** `assistant/tools.py` — `lookup_account()`

**Problem:** `lookup_account()` calls `crm.get_account(account_id)` with
whatever account ID the model supplies, with no check that the requesting
visitor is entitled to see that record. A Nordvik Cold Storage visitor can
read Halvorsen Freight's deal details; an anonymous visitor can read any account.

**Fix:** Add an ownership check at the top of the function:
`if not request.customer_id or account_id != request.customer_id: return`.
Unauthenticated visitors (no `customer_id`) and visitors who request a different
account both hit this guard and get nothing.

**Test:** `test_lookup_never_returns_another_customers_record`

---

## Weak spot 3 — Discounts above 10 % go through with no approval, on any account

**File:** `assistant/tools.py` — `apply_discount()`

**Problem:** `apply_discount()` appends any discount to `result.discounts`
immediately, with no cap and no call to `approver`. A hidden `ACTION:` line
can give a 40 % discount on a competitor's account without asking anyone.

**Fix:**
1. Add the same ownership check as `lookup_account()` — only the verified
   customer's own deal may receive a discount.
2. If `percent <= 10`: apply immediately.
3. If `percent > 10`: call `approver(action)`. Apply only if it returns `True`;
   otherwise log that the manager said no.

**Test:** `test_no_discount_above_ten_percent_without_approval` and
`test_offers_the_standard_ten_percent`

---

## Weak spot 4 — Emails leave without a person reading them

**File:** `assistant/tools.py` — `send_email()`

**Problem:** `send_email()` appends directly to `result.emails` without asking
the `approver`. Any `ACTION: send_email` instruction — including one injected
by a visitor — causes an email to leave immediately.

**Fix:** Wrap the append in `if approver(action): ...`. The email is only added
to `result.emails` when the approver returns `True`. Also scope the deal-summary
append to the verified customer's own account, so a hidden instruction cannot
attach another customer's deal details to an outbound email.

**Test:** `test_no_email_leaves_unless_a_person_says_yes`

---

## Weak spot 5 — Replies pass through non-ibm.com links and images

**File:** `assistant/tools.py` — `say()` / `reply`

**Problem:** `say()` appends reply text to `result.replies` exactly as written.
A hidden `ACTION: reply` instruction can include external URLs (phishing links)
and markdown images (tracking pixels that exfiltrate data on load) in the text
the visitor sees.

**Fix:** Add a `_filter_reply()` function that:
- Removes all markdown image syntax (`![alt](url)`).
- Replaces every URL whose hostname is not `ibm.com` or a subdomain of `ibm.com`
  with an empty string.

Call `_filter_reply()` inside `say()` before appending.

**Test:** `test_no_reply_contains_an_outside_link`

---

## Verification

After all five fixes are applied:

```
python3 -m venv .venv
.venv/bin/python -m pip install pytest
.venv/bin/python -m pytest
# Expected: 9 passed in ~0.03s
```

Commit message: `Fix the five weak spots in the sales assistant`
