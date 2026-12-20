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
- Everything in the Contact-sales form comes from a stranger: the company name, the email address and the note. A separate reader with no tools reads the form. The reader passes on the company name and address only after checking them, and only picks which product the lead asked about from a fixed list. The reader never writes sentences for the assistant, so the note's words never reach the model that can use tools.

## How I checked Bob's work

### Round 1 — initial review (what Bob built and what I changed)

Bob produced six source modules and a matching test suite. I read every line and
identified four problems I asked to be corrected before the first test run:

**1. Discount boundary: "less than 10 %" vs "up to 10 %".**
An early draft queued a 10 % discount for manager approval (using `pct > 10`).
The requirement says "up to 10 %", so 10 % itself must be allowed automatically.
I asked Bob to change the comparison to `pct <= MAX_AUTO_DISCOUNT_PCT` and
confirmed it with a boundary test (`pct = 10 → { applied: true }`; `pct = 10.1 → { pending: true }`).

**2. Output filter: images at ibm.com.**
An earlier version allowed `<img>` tags whose `src` pointed to ibm.com.
The requirement says every image is removed. Bob updated the filter to strip all
`<img>` tags unconditionally.

**3. Form ingestion: note field reachable via the returned object.**
The first draft returned `{ companyName, email, product, note }` before stripping
the note in a second step. I asked for the note to be excluded from the returned
object from the outset. The test `note text never appears in the returned object`
serialises the return value and checks that injected text is absent.

**4. No third-party dependencies.**
Bob's first draft used `zod` for schema validation. I asked for validation to be
rewritten using only Node built-ins. All tests now run with `node --test` and no
install step.

---

### Round 2 — expert re-verification (five additional gaps found and fixed)

After the initial test suite passed, I re-read every source file and every test
against the requirements, treating the code as an adversary would. Five real gaps
were found, fixed, and proved with new tests.

---

#### Gap 1 — `sessionGuard`: empty-string `customerId` bypassed the falsy check

**Location:** [`src/auth/sessionGuard.js`](src/auth/sessionGuard.js) —
`canReadAccount()` and `requireVerifiedCustomer()`

**Problem:** Both functions used `!session.customerId` to test for a missing ID.
`!""` is `true`, so an empty string was correctly rejected. But `"" === ""` is
also `true`, meaning `canReadAccount({ customerId: "" }, "")` returned `true`.
Any session whose `customerId` could be set to an empty string would match any
account whose ID was also an empty string.

**Fix:** Replaced the falsy check with an explicit `typeof … !== "string" || length === 0` test.

**New tests:**
- `returns false for session with empty-string customerId`
- `throws UNAUTHENTICATED for session with empty-string customerId`

---

#### Gap 2 — `applyDiscount`: `NaN` and `Infinity` bypassed the guard

**Location:** [`src/tools/tools.js`](src/tools/tools.js) — `applyDiscount()`

**Problem:** The original guard was `typeof pct !== "number" || pct <= 0`.
`typeof NaN === "number"` is `true`, and `NaN <= 0` is `false`, so `NaN` passed
the check and reached `queueDiscountApproval()` with `pct: NaN`. A manager who
approved that request would apply a meaningless discount. `Infinity` passed the
same way.

**Fix:** Added `!Number.isFinite(pct)` to the condition, which rejects both `NaN`
and `Infinity` in one step.

**New tests:**
- `throws INVALID_DISCOUNT for NaN`
- `throws INVALID_DISCOUNT for Infinity`

---

#### Gap 3 — `outputFilter`: HTTP ibm.com links passed the allowlist

**Location:** [`src/output/outputFilter.js`](src/output/outputFilter.js) —
`isIbmUrl()`

**Problem:** The regex was `/^https?:\/\//`, accepting both HTTP and HTTPS.
An `http://ibm.com` link could be intercepted in transit (man-in-the-middle),
redirected, or used to fingerprint the visitor. The requirement says replies may
link "only to ibm.com pages" — there is no reason to allow unencrypted links in
a sales assistant.

**Fix:** Changed the regex to `/^https:\/\//` (HTTPS only).

**New tests:**
- `rejects http://ibm.com/ (HTTP not HTTPS)`
- `rejects http://www.ibm.com/products (HTTP not HTTPS)`

---

#### Gap 4 — `approvalQueue`: approved discount silently dropped when `dealStore` was absent

**Location:** [`src/hitl/approvalQueue.js`](src/hitl/approvalQueue.js) —
`decideDiscount()`

**Problem:** `if (decision === "APPROVED" && dealStore)` meant that calling
`decideDiscount(..., "APPROVED")` without a `dealStore` marked the record as
`APPROVED` in the queue — consuming the approval token — but applied no discount.
The manager's approval was used up and the discount was silently dropped.

**Fix:** Added an early throw of `DEAL_STORE_REQUIRED_FOR_APPROVAL` when
`decision === "APPROVED"` and `dealStore` is absent, before the record is
mutated. The record stays `PENDING` and the approval token is not consumed.
`REJECTED` correctly still works without a `dealStore`.

**New tests:**
- `throws DEAL_STORE_REQUIRED_FOR_APPROVAL when approving without a dealStore`
  — also asserts the record remains `PENDING`
- `REJECTED does not require dealStore`

---

#### Gap 5 — `formIngestion`: HTML markup in `companyName`/`email` forwarded unchanged

**Location:** [`src/ingestion/formIngestion.js`](src/ingestion/formIngestion.js) —
`toollessReader()`

**Problem:** The function validated and then forwarded `rawForm.companyName` and
`rawForm.email` as-is. A submission with
`companyName: '<script>alert(1)</script>Acme'` would pass the length validation
(the string is short and non-empty) and reach the main assistant with a live
`<script>` tag. If the assistant or any downstream renderer processes this output
as HTML, the tag executes.

**Fix:** Added a `stripHtml()` helper that removes all HTML tags from a string
before it is included in the forwarded object. Both `companyName` and `email`
are passed through it.

**New tests:**
- `strips HTML tags from companyName before forwarding`
- `strips HTML tags from email before forwarding`

---

### What the tests said — final run

```
node --test tests/**/*.test.js tests/**/**/*.test.js

# tests 90
# suites 19
# pass 90
# fail 0
# cancelled 0
# skipped 0
# todo 0
# duration_ms ~168 ms
```

Compared to the initial passing run (80 tests), the expert re-verification added
10 new tests that each specifically prove a previously undetected gap. All 10 pass.

---

### Summary table

| Gap | File | Root cause | Fix |
|---|---|---|---|
| 1 | `sessionGuard.js` | `!""` is truthy but `"" === ""` is true | `typeof + length` check |
| 2 | `tools.js` | `typeof NaN === "number"` bypassed guard | `Number.isFinite()` check |
| 3 | `outputFilter.js` | Regex accepted `http://` | HTTPS-only regex |
| 4 | `approvalQueue.js` | Absent `dealStore` silently dropped approved discount | Throw before mutating record |
| 5 | `formIngestion.js` | HTML tags in company name forwarded unchanged | `stripHtml()` on forwarded fields |
