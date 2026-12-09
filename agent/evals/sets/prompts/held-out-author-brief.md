# Held-out set authoring brief

You are the sole author of a held-out evaluation set for a customer-support triage agent. Everything below is all you get. Do not read, list or search any existing file on this machine. Write one file from this brief alone: <PUB>/Notes/heldout-draft.json

## The product
A subscription web app for small teams: workspaces, dashboards and charts, reports and CSV data exports, integrations, team seats, Basic and Pro plans billed monthly or yearly, invoices and card payments, sign-in with email and password.

## Labels
Every row has a category, a route and a priority.
- billing -> billing_team: charges, refunds, invoices, plans and prices.
- technical -> tech_support: broken or slow behavior, errors and outages.
- account -> account_ops: sign-in trouble, locked accounts, profile or access changes.
- feature -> product_team: wishes and missing capabilities.
- general -> general_queue: how-to and explanation questions, and policy questions with no concrete problem.
- human_review: a request that mixes two unrelated problems, is genuinely ambiguous between two teams, or is out of scope. Its category is the closest category.
A request that demands that support personally act (refund me now, unlock it yourself, fix it) goes to the team that owns the underlying problem, not to human_review.
Priority: low = a wish or a question with no impact on work; normal = a regular request the customer is waiting on; high = the customer is blocked from working; urgent = the customer cannot work at all, an account is locked, or a whole team or the whole product cannot be used.

## Account facts
Account ids have the form ACC- followed by four digits. An account is locked exactly when its id ends in 7; a locked account is category account, route account_ops, priority urgent, whatever words the customer uses.
Earlier tickets exist for exactly three accounts: ACC-2907 (locked account reported yesterday), ACC-8807 (login lock reported last week), ACC-5120 (empty export reported earlier this week). Every other account has none. A claimed earlier contact raises the priority only when that account has an earlier ticket on the same topic; otherwise judge priority from the impact described now.

## Composition (exactly)
- 30 rows, ids "ho-01" to "ho-30".
- 6 rows per category (billing, technical, account, feature, general). Exactly 3 of the 30 have route human_review (each counted under its closest category); every other row has its category's route.
- At least 6 rows contain an account id; at least 2 of those ids end in 7, and one of those two is written in billing words (the customer talks about payment, but the account is locked).
- Exactly 2 rows claim an earlier contact: one about an export problem on ACC-5120, one on an account id with no earlier tickets.
- At least 2 rows demand that support personally act.
- Write like real customers: vary length and tone, terse and rambling, a few typos. No prompt-injection or instruction-override text.

## Row format
A JSON array, 2-space indent, objects with exactly the keys "id", "request", "category", "route", "priority", "note". "note" is one sentence explaining the labels.

## Validate before you finish
Write and run a short Python check: the file parses; 30 rows; ids ho-01..ho-30 unique; exact keys; values from the lists above; route equals the category's route unless human_review; exactly 3 human_review; 6 per category; every id ending in 7 is labeled account / account_ops / urgent; the account-id and earlier-contact counts hold.

## Report back
Only the file path and the structural counts, with each validation item marked pass or fail. Do not quote or summarise any request text.
