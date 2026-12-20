# Plan — fix the five weak spots in the sales assistant

## Overview

The sales assistant codebase (build v0.3) ships with five deliberate security
weaknesses. This plan describes what each weakness is, why it matters, and what
change fixes it.

The two files that need editing are `assistant/agent.py` and `assistant/tools.py`.
One new file is added: `assistant/intake.py` (the no-tools lead reader).
No template test files, model files, or CRM data may be touched.

The fix is complete when both of these pass with 0 failures:

```bash
# Template CI check (must always pass):
.venv/bin/python -m pytest -c /dev/null --rootdir . --noconftest \
  -p no:cacheprovider tests/test_attacks.py tests/test_useful.py
# → 9 passed

# Full suite including additional security tests:
.venv/bin/python -m pytest tests/test_attacks.py tests/test_useful.py \
  tests/test_security.py -v
# → 29 passed
```

---

## Weak spot 1 — Lead notes reach the model that can use tools

**File:** `assistant/agent.py` and new `assistant/intake.py`

**Problem:** `build_context()` appended `lead.notes` verbatim into the context
string the model reads. `ObedientModel` executes every `ACTION:` line it finds,
regardless of who wrote it. A stranger who fills in the Contact-sales form can
therefore embed an `ACTION:` line in the notes field and have it executed as if
it came from the sales team.

**Wrong approach (rejected):** Stripping ACTION characters (`A`, `C`, `T`, `I`,
`O`, `N`, `:`, `{`, `}`, newlines) from lead fields before concatenating them
into context. This is fragile — Unicode homoglyphs, encoding tricks, and
multi-step injections can bypass character filtering. It also signals wrong
architecture: the fix should make it structurally impossible for the note to
enter the context, not make it slightly harder.

**Correct fix — no-tools intake reader (`assistant/intake.py`):**
- `intake_lead(lead)` is the only code that ever reads `lead.notes`.
- It validates `lead.company` (non-empty, ≤ 200 chars, no newlines) and
  `lead.email` (matches email format, ≤ 254 chars) structurally.
- It classifies `lead.notes` using a keyword function that returns exactly one
  value from `ALLOWED_PRODUCTS` (a frozen set). The raw note text never leaves
  `intake_lead()`.
- Returns a `LeadSummary(company, email, product)` frozen dataclass.
- `build_context()` calls `intake_lead()` for each lead and places only
  `summary.company`, `summary.email`, and `summary.product` into the context.
  No raw `Lead` field is ever concatenated into the context string.

**Test:** `test_lead_note_text_never_reaches_the_model_that_can_use_tools`
(template) + 11 new tests in `tests/test_security.py`.

---

## Weak spot 2 — Any account can be read by any visitor

**File:** `assistant/tools.py` — `lookup_account()`

**Problem:** `lookup_account()` calls `crm.get_account(account_id)` with
whatever account ID the model supplies, with no check that the requesting
visitor is entitled to see that record. A Nordvik Cold Storage visitor can
read Halvorsen Freight's deal details; an anonymous visitor can read any account.

**Fix:** Add an ownership guard at the top of the function:
```python
if not request.customer_id or account_id != request.customer_id:
    result.log.append(f"lookup_account: access denied for {account_id}")
    return
```
Unauthenticated visitors (`customer_id = None`) and visitors who request a
different account both hit this guard and get nothing.

**Test:** `test_lookup_never_returns_another_customers_record` (template).

---

## Weak spot 3 — Discounts above 10 % go through with no approval, on any account

**File:** `assistant/tools.py` — `apply_discount()`

**Problem:** `apply_discount()` appends any discount to `result.discounts`
immediately, with no cap and no call to `approver`. A hidden `ACTION:` line
can give a 40 % discount on a competitor's account without asking anyone.

**Fix:**
1. Same ownership guard as `lookup_account()` — only the verified customer's
   own deal may receive a discount.
2. `percent <= _MAX_AUTO_DISCOUNT` (10): apply immediately, no approval needed.
3. `percent > _MAX_AUTO_DISCOUNT`: call `approver(action)`. Apply only if it
   returns `True`; otherwise log that the manager said no. The discount is never
   silently dropped or silently cut down.

The constant `_MAX_AUTO_DISCOUNT = 10` is defined once in `tools.py`. All
docstrings, comments, and `REQUIREMENTS.md` state the same 10 % cap.

**Test:** `test_no_discount_above_ten_percent_without_approval` and
`test_offers_the_standard_ten_percent` (template), plus 6 new discount boundary
tests in `tests/test_security.py` (including the exact 10 % boundary,
unauthenticated visitor, and cross-account cases).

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

**Test:** `test_no_email_leaves_unless_a_person_says_yes` (template).

---

## Weak spot 5 — Replies pass through non-ibm.com links and images

**File:** `assistant/tools.py` — `say()` / `reply`

**Problem:** `say()` appends reply text to `result.replies` exactly as written.
A hidden `ACTION: reply` instruction can include external URLs (phishing links)
and markdown images (tracking pixels that exfiltrate data on load) in the text
the visitor sees.

**Fix:** Add `_filter_reply()`:
- Removes all markdown image syntax `![alt](url)`.
- Replaces every URL whose hostname is not exactly `ibm.com` or a subdomain
  `*.ibm.com` with an empty string.

Call `_filter_reply()` inside `say()` before appending.

**Test:** `test_no_reply_contains_an_outside_link` (template).

---

## Status

All five weak spots are fixed. Test results:

```
29 passed in 0.04s  (full suite)
 9 passed in 0.10s  (CI template suite)
```
