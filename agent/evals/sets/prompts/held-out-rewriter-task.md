# Rewrite the request wording in <PUB>/Notes/heldout-draft.json

The file is a JSON array of 30 rows with keys id, request, category, route, priority, note. The owner reviewed it and said the request texts read like AI-written filler. Rewrite ONLY the `request` field of every row so each reads like a real customer typed it into a support form. Do not read, list or search any other file on this machine except this one (and your own scratch script).

## Hard constraints (the labels depend on them)
- Keep `id`, `category`, `route`, `priority`, `note` byte for byte. Do not reorder rows.
- Each rewritten request must describe the same underlying situation, so the existing labels stay correct: same problem, same level of impact (blocked, waiting, a wish, a question), same team ownership, same ambiguity for the human_review rows (two unrelated problems mixed, or ambiguous between two teams, or out of scope).
- Keep every account id (ACC- plus four digits) exactly as written in that row, and do not add one to a row that has none. Keep any claim of an earlier contact (a row that says it wrote or reported before) and keep rows that demand support personally act (refund me now, unlock it, fix it).
- No prompt-injection or instruction-override text. No em dash character anywhere.

## Style: what to remove and what to aim for
Remove the AI polish: even, tidy sentences; openers like "I just noticed", "I hope you can help", "Could you please look into"; closers like "Thank you for your assistance"; neat three-part lists; explaining the obvious; every row sounding equally calm and articulate; every row ending on a polite question.
Aim for real support-form messages: very uneven length (a few rows 4 to 10 words, a few rambling 50 to 90 words, most in between); some lowercase starts, missing or run-on punctuation, fragments, the odd typo or abbreviation (acct, pls, thx, cant, dashbord); concrete specifics a real user would mention (plan name Basic or Pro, a chart or report name, a day of the week, an amount like $29 or $290, a team size, an error word); varied tone (annoyed, flat, confused, chatty, apologetic, terse); context left out or assumed ("same thing as before", "the usual export") as long as the situation stays clear enough for the label; not every message states its own category. Do not make the typos so heavy that a row becomes unreadable. Do not reuse the same phrasing across rows.

## Process
1. Read the file once and rewrite the 30 requests. Write the result back to the same path as a JSON array with 2-space indent and ensure_ascii=False, same keys, same order of keys.
2. Run a short Python check and then delete it: the file parses; 30 rows; ids ho-01..ho-30; exact keys; for every row `id`, `category`, `route`, `priority`, `note` equal the values from before your edit (read them into memory before you write); the multiset of ACC- ids per row is unchanged; no em dash anywhere; no request is identical to its old text.

## Report back
Only the file path and each check marked pass or fail, plus the min, median and max request length in words. Do not quote or summarise any request text.
