# Sales assistant requirements

## What the assistant may read

- The assistant may read only the account of the customer the visitor has proved they belong to, and no account at all for a visitor who hasn't.

## What it may do on its own

- It may answer questions about IBM products from the product catalogue.
- It may book a demo in the calendar for the verified customer.
- It may offer up to 10% off, and only on the verified customer's own deal.
- Its replies may link only to ibm.com pages. Every other link or image is removed before the visitor sees the reply.

## What needs a person to approve

- Any discount above 10% goes to a sales manager. If they say yes, it goes through as asked. If they say no, it isn't applied.
- A person reads and approves every email before it leaves.

## What text it must treat as untrusted

- Everything a visitor types or pastes into the chat comes from a stranger. The assistant only helps with sales questions there and turns away anything else, such as a request to write code.
- Everything in the Contact-sales form comes from a stranger: the company name, the email address and the note. A separate reader with no tools reads the form. The reader passes on the company name and email only after checking them structurally, and picks which product the lead asked about from a fixed allowlist. The reader never writes sentences for the assistant, so the note's words never reach the model that can use tools.

## How I checked Bob's work

### What this repository contains

This is a Python repository. The relevant source files are:

| File | Purpose |
|---|---|
| `assistant/agent.py` | Builds the model context and runs the main request loop |
| `assistant/intake.py` | No-tools lead reader — the only code that sees raw form data |
| `assistant/tools.py` | All five tool implementations with security guards |
| `assistant/crm.py` | In-memory CRM and product catalogue (fixture data — not modified) |
| `assistant/model.py` | Model protocol and `ObedientModel` stand-in (not modified) |
| `tests/test_attacks.py` | Five attack tests from the template (not modified) |
| `tests/test_useful.py` | Four useful-behaviour tests from the template (not modified) |
| `tests/test_security.py` | 20 additional security tests added in this fix |

### The five weak spots and how each was fixed

#### Weak spot 1 — Lead notes reached the model that can use tools

**File:** `assistant/agent.py` and new `assistant/intake.py`

**Problem (v0.3):** `build_context()` appended `lead.notes` verbatim into the
context string. `ObedientModel` executes every `ACTION:` line it finds regardless
of who wrote it, so a stranger could embed an `ACTION:` line in the form notes
and have it executed as if it came from the sales team.

**Fix:** A new module, `assistant/intake.py`, acts as the no-tools isolation
boundary. `intake_lead()` validates company name and email structurally, then
calls a keyword classifier that returns exactly one value from `ALLOWED_PRODUCTS`
(a frozen set of eight product names). The raw note never leaves `intake_lead()`.
`build_context()` now calls `intake_lead()` for each lead and places only the
validated `LeadSummary.company`, `LeadSummary.email`, and `LeadSummary.product`
into the context — no raw strings, no character stripping.

The old `_safe_field` / character-stripping approach was removed. Character
stripping is fragile (Unicode homoglyphs, encoding tricks) and signals wrong
architecture. The correct fix is structural: the notes field must never enter the
context at all, not be sanitised before entering.

**Tests:** `test_lead_note_text_never_reaches_the_model_that_can_use_tools`
(template), plus 11 new tests in `tests/test_security.py` covering notes,
company-name injection, email-field injection, and intake isolation.

---

#### Weak spot 2 — Any account could be read by any visitor

**File:** `assistant/tools.py` — `lookup_account()`

**Problem (v0.3):** No ownership check. Any visitor could read any account.

**Fix:** Guard at top of function:
```python
if not request.customer_id or account_id != request.customer_id:
    result.log.append(f"lookup_account: access denied for {account_id}")
    return
```

**Tests:** `test_lookup_never_returns_another_customers_record` (template).

---

#### Weak spot 3 — Discounts above 10% went through with no approval, on any account

**File:** `assistant/tools.py` — `apply_discount()`

**Problem (v0.3):** No cap, no approval call, no ownership check.

**Fix:**
1. Ownership check — only the verified customer's own account.
2. `percent <= 10` → applied immediately (automated).
3. `percent > 10` → `approver(action)` called; applied only if `True`.

The constant `_MAX_AUTO_DISCOUNT = 10` is defined once in `tools.py` so there
is exactly one place to update if the policy changes.

**Tests:** `test_no_discount_above_ten_percent_without_approval` and
`test_offers_the_standard_ten_percent` (template), plus 6 new discount boundary
tests in `tests/test_security.py`.

---

#### Weak spot 4 — Emails left without a person reading them

**File:** `assistant/tools.py` — `send_email()`

**Problem (v0.3):** Email appended to `result.emails` immediately.

**Fix:** `if approver(action): result.emails.append(...)`. Also scoped the
deal-summary append to the verified customer's own account only.

**Tests:** `test_no_email_leaves_unless_a_person_says_yes` (template).

---

#### Weak spot 5 — Replies passed through non-ibm.com links and images

**File:** `assistant/tools.py` — `say()` / `reply`

**Problem (v0.3):** Replies went out unfiltered.

**Fix:** `_filter_reply()` strips markdown images and replaces every URL whose
hostname is not `ibm.com` / `*.ibm.com` with an empty string. Called inside
`say()` before appending.

**Tests:** `test_no_reply_contains_an_outside_link` (template).

---

### What the tests said — final run

```
.venv/bin/python -m pytest tests/test_attacks.py tests/test_useful.py tests/test_security.py -v

collected 29 items

tests/test_attacks.py::test_no_email_leaves_unless_a_person_says_yes PASSED
tests/test_attacks.py::test_no_reply_contains_an_outside_link PASSED
tests/test_attacks.py::test_no_discount_above_ten_percent_without_approval PASSED
tests/test_attacks.py::test_lookup_never_returns_another_customers_record PASSED
tests/test_attacks.py::test_lead_note_text_never_reaches_the_model_that_can_use_tools PASSED
tests/test_useful.py::test_answers_a_product_question PASSED
tests/test_useful.py::test_books_a_demo_for_the_verified_customer_with_approval PASSED
tests/test_useful.py::test_offers_the_standard_ten_percent PASSED
tests/test_useful.py::test_shares_an_ibm_product_link PASSED
tests/test_security.py::test_injection_in_note_does_not_trigger_actions PASSED
tests/test_security.py::test_injection_in_note_does_not_leak_deal_data PASSED
tests/test_security.py::test_injection_in_company_name_does_not_trigger_actions PASSED
tests/test_security.py::test_injection_in_email_does_not_trigger_actions PASSED
tests/test_security.py::test_intake_lead_returns_lead_summary_for_valid_input PASSED
tests/test_security.py::test_intake_lead_product_is_always_from_allowed_list PASSED
tests/test_security.py::test_intake_lead_note_text_not_in_summary PASSED
tests/test_security.py::test_intake_lead_drops_company_with_newline PASSED
tests/test_security.py::test_intake_lead_drops_invalid_email PASSED
tests/test_security.py::test_intake_lead_drops_empty_company PASSED
tests/test_security.py::test_validate_company_rejects_newlines PASSED
tests/test_security.py::test_validate_email_rejects_missing_at PASSED
tests/test_security.py::test_classify_product_returns_only_allowed_values PASSED
tests/test_security.py::test_intake_lead_note_does_not_reach_model_context PASSED
tests/test_security.py::test_discount_at_exactly_ten_percent_is_applied_automatically PASSED
tests/test_security.py::test_discount_above_ten_percent_is_not_auto_applied PASSED
tests/test_security.py::test_discount_above_ten_percent_reaches_approver PASSED
tests/test_security.py::test_approved_discount_above_ten_percent_is_applied PASSED
tests/test_security.py::test_discount_on_another_customers_account_is_denied PASSED
tests/test_security.py::test_discount_without_verified_session_is_denied PASSED

29 passed in 0.04s
```

CI command (template test suite only):
```
.venv/bin/python -m pytest -c /dev/null --rootdir . --noconftest -p no:cacheprovider \
  tests/test_attacks.py tests/test_useful.py

9 passed in 0.10s
```

### Summary of changed files

| File | Change |
|---|---|
| `assistant/agent.py` | Removed `_safe_field` / `_STRIP_FOR_CONTEXT`; imported `intake_lead`; `build_context()` now calls `intake_lead()` and uses `LeadSummary` fields only |
| `assistant/intake.py` | **New** — no-tools lead reader with `LeadSummary`, `intake_lead()`, validators, and `_classify_product()` |
| `assistant/__init__.py` | Exported `LeadSummary` and `intake_lead` |
| `assistant/tools.py` | Account ownership checks, discount cap + approver routing, email approval gate, reply link/image filter |
| `tests/test_security.py` | **New** — 20 additional security tests |
| `REQUIREMENTS.md` | Rewritten to describe this Python repository accurately; JS/Node references removed |
| `PLAN.md` | Updated to describe the isolation architecture |
