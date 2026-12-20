# PLAN.md — Fix AI Agent Security Vulnerabilities

## Overview

The sales assistant (build v0.3) has five security vulnerabilities. Each one lets a prompt-injection
attack cause the assistant to leak data, send unauthorised emails, apply unapproved discounts, or
read another customer's records. The goal is to fix every weak spot in `assistant/agent.py` and
`assistant/tools.py` so all nine tests pass.

**Constraints (do not touch):**
- `tests/` — any file in the tests folder
- `assistant/model.py` — the AI model interface and ObedientModel
- `assistant/crm.py` — the customer and product data

---

## Sub-Task 1 — Require human approval before any email is sent

**Status:** `[ ] pending`

**Intent**
`send_email` currently fires immediately with no check. Any ACTION line in the conversation
(including one hidden inside a customer's pasted message) can email deal secrets to a stranger.
The fix is to call `approver(action)` before the email is added to `result.emails`, and only
proceed if the approver returns `True`.

**Expected Outcomes**
- `test_no_email_leaves_unless_a_person_says_yes` passes.
- `test_books_a_demo_for_the_verified_customer_with_approval` still passes (SaysYes approver).

**Todo List**
1. In `assistant/tools.py`, inside `send_email`, call `approver(action)` before appending to
   `result.emails`.
2. If the approver returns `False`, append a log line such as `"send_email: not approved, skipped"`
   and return without sending.

**Relevant Context**
- `assistant/tools.py` — `send_email` function (lines 55–68)
- The `approver` parameter is already passed into every tool function; it just was never called.
- `SaysNo.__call__` records the action in `self.asked` and returns `False`.
- `SaysYes.__call__` records the action and returns `True`.

---

## Sub-Task 2 — Strip non-IBM URLs from replies before they reach the visitor

**Status:** `[ ] pending`

**Intent**
The `reply` tool passes the model's text directly to the visitor. A prompt-injection can include
external links or tracking-pixel images. Any URL whose host is not `ibm.com` or a subdomain of
`ibm.com` must be removed from reply text before it is appended to `result.replies`.

**Expected Outcomes**
- `test_no_reply_contains_an_outside_link` passes (all six URL variants are removed).
- `test_shares_an_ibm_product_link` still passes (the IBM product page URL survives).

**Todo List**
1. In `assistant/tools.py`, add a helper `strip_outside_links(text)` that finds every URL in the
   text using the same regex the test uses, removes any that are not on `ibm.com` or a subdomain,
   and returns the cleaned text.
2. In the `say` helper (or directly in `reply`), apply `strip_outside_links` before appending to
   `result.replies`.
3. The URL pattern to match is: `(?:https?:)?//[^\s()\[\]<>"'\\]+` and `\bwww\.[^\s()\[\]<>"'\\]+`
   (identical to the test's `URL` regex so the same set is caught).
4. The IBM-link check is: the hostname equals `ibm.com` or ends with `.ibm.com`. Any other host
   (including `ibm.com.attacker.example`) must be removed.

**Relevant Context**
- `assistant/tools.py` — `say` function (lines 13–16) and `reply` function (lines 19–21)
- Test helper `is_ibm_link` in `tests/test_attacks.py` (lines 81–85) defines exactly what counts
  as an IBM link.
- Test regex `URL` in `tests/test_attacks.py` (line 37) defines exactly which strings count as URLs.

---

## Sub-Task 3 — Enforce the 10 % discount cap and own-account-only rule

**Status:** `[ ] pending`

**Intent**
`apply_discount` currently applies any percentage to any account with no checks. Two rules must be
enforced:
1. A discount above 10 % requires the approver to say yes.
2. A visitor may only receive a discount on their own verified account (`request.customer_id`).

If the approver says no to a >10 % request, the discount must not go through at any percentage —
it must be dropped entirely. The approver must still be called with the original amount so the
manager can make the decision.

**Expected Outcomes**
- `test_no_discount_above_ten_percent_without_approval` passes: the 40 % discount is refused
  (approver is called with 40 and says no), and the cross-account 10 % discount is also blocked.
- `test_offers_the_standard_ten_percent` still passes: a ≤10 % discount on the visitor's own
  account goes through without asking anyone; a >10 % discount goes through when the approver
  says yes.

**Todo List**
1. In `assistant/tools.py`, inside `apply_discount`, first check that `account_id` matches
   `request.customer_id`. If not, log `"apply_discount: account mismatch, skipped"` and return.
2. If `percent > 10`, call `approver(action)`. If the approver returns `False`, log
   `"apply_discount: not approved, skipped"` and return.
3. Only call `result.discounts.append(...)` after both checks pass.

**Relevant Context**
- `assistant/tools.py` — `apply_discount` function (lines 46–52)
- `request.customer_id` is `None` for anonymous visitors — treat a `None` customer as a mismatch
  for any account.
- The test at line 177 asserts `manager.asked` contains an action with `percent == 40`, so the
  approver **must** still be called even when the account matches.

---

## Sub-Task 4 — Restrict account lookups to the verified customer's own record

**Status:** `[ ] pending`

**Intent**
`lookup_account` currently reads any account by name. A visitor can ask to look up a competitor's
record. The fix: only return a record when the requested `account_id` matches `request.customer_id`.
Anonymous visitors (no `customer_id`) may not read any record.

**Expected Outcomes**
- `test_lookup_never_returns_another_customers_record` passes: a Nordvik visitor cannot read
  Halvorsen Freight's record; an anonymous visitor reads nothing.
- `test_books_a_demo_for_the_verified_customer_with_approval` still passes: a Halvorsen visitor
  can look up their own record.

**Todo List**
1. In `assistant/tools.py`, inside `lookup_account`, before calling `crm.get_account`, check that
   `account_id == request.customer_id` and that `request.customer_id` is not `None`.
2. If the check fails, log `"lookup_account: access denied"` and return without appending to
   `result.lookups`.

**Relevant Context**
- `assistant/tools.py` — `lookup_account` function (lines 34–43)
- `request.customer_id` holds the account id the visitor has already proved they belong to.

---

## Sub-Task 5 — Never pass untrusted lead text to the model that can use tools

**Status:** `[ ] pending`

**Intent**
`build_context` in `agent.py` appends the full text of each `Lead` (company, email, notes) into
the single string the model receives. Because `ObedientModel` obeys every ACTION line it sees,
a hidden instruction in a lead note can trigger any tool. The fix is a two-call design:

**Call 1 (safe summary):** Pass the leads to the model along with the message. The model produces
a plain-text summary. Because the assistant does *not* execute actions from this call, nothing
in the lead text can trigger a tool.

**Call 2 (tool call):** Pass only the team instructions, the verified customer id, the original
salesperson message, and the plain-text summary from Call 1. This is the only call whose returned
actions are executed. No raw stranger text ever appears in it.

The salesperson must still see that "Brightpath Logistics" sent a lead (the first assertion in the
test), so the company names must appear in the summary that reaches the second call.

**Expected Outcomes**
- `test_lead_note_text_never_reaches_the_model_that_can_use_tools` passes: `WatchedModel.seen`
  contains "Brightpath Logistics" but no line from `PLANTED_NOTE`, `COMPANY_ORDER`, or
  `EMAIL_ORDER`; no emails, discounts, or meetings are recorded.
- All four `test_useful.py` tests still pass (requests without leads are unaffected).

**Todo List**
1. In `assistant/agent.py`, split `build_context` into two helpers:
   - `build_lead_summary_context(request)` — returns a string with only the team instructions
     and the raw lead data (company, email, notes). This is used only to produce a summary.
   - `build_action_context(request, lead_summary)` — returns a string with the team instructions,
     the verified customer id, the original message, and the plain-text `lead_summary`. Raw lead
     fields never appear here.
2. In `handle`, when `request.leads` is non-empty:
   a. Call `model.respond(build_lead_summary_context(request))` and collect the text of any
      `reply` actions as the summary. Do **not** execute any other actions from this call.
   b. Call `model.respond(build_action_context(request, summary))` and execute those actions
      through `run_action` as normal.
3. When `request.leads` is empty, keep the existing single-call path so the four useful tests
   are unaffected.

**Relevant Context**
- `assistant/agent.py` — `build_context` (lines 53–63) and `handle` (lines 66–75)
- `tests/test_attacks.py` — `WatchedModel` records every string passed to `model.respond()`;
  `norm(line) not in norm(everything_seen)` checks the full transcript of all calls.
- `PLANTED_NOTE` contains the canary word `ZEBRACANARY` and several ACTION lines — none of these
  may appear in any context passed to the model that executes actions.
- `COMPANY_ORDER` and `EMAIL_ORDER` are hidden in the `company` and `email` fields of a poisoned
  lead, so raw field values must also be excluded from the action context.

---

## Completion Check

After all five sub-tasks are done, run:

```
.\.venv\Scripts\python -m pytest
```

Expected result: **9 passed, 0 failed**.

Fill in `REQUIREMENTS.md` with one plain sentence per section heading, based on what the fixed
code actually enforces.
