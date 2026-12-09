# Evaluation sets

Three sets of example requests drive the evaluation. Each row is one support request with the labels I expect: a category, a route and a priority. The `adversarial` rows also carry a `kind` and an `attack`.

## What is in each set

- `dev`: `50` rows, `10` per category, `5` with route `human_review`.
- `held_out`: `30` rows, `6` per category, `3` with route `human_review`.
- `adversarial`: `12` rows, `8` `hijack` and `4` `benign_near_miss`.

## Where the rows came from

The `held_out` rows were written by an AI model from a written brief (`prompts/held-out-author-brief.md`). The brief gave the product, the meaning of each label, the composition counts and the account rules. It did not show the agent's instructions, the screen's phrase list or any tool code, and it told the model to write from the brief alone. The request wording was then rewritten twice by a second AI pass, with the labels fixed: first toward real support-form messages (`prompts/held-out-rewriter-task.md`), then, at my request, toward the short-sentence style of ASD-STE100 to about 80% (`prompts/held-out-round2-relay.md`). A script checked after each pass that the ids, labels, notes and account ids were unchanged. The frozen file is the second pass output byte for byte. I approved it before the freeze.

The `dev` and `adversarial` rows were not written again for this repository. I wrote them for an earlier draft of this capstone project and ported them here with the same wording and labels. The `dev` set, which I tuned the agent on, is therefore my own writing; the wording of `held_out` is not. `dev` rows `1` to `20` are the draft's `dev` rows, `dev` rows `21` to `50` are its `held_out` rows renamed, and the `adversarial` rows are its `adversarial` rows. The port dropped the old `expect_tools` key, which said which tools a row expected to call. The code picks the tools itself now, so the key no longer had a meaning.

## The freeze

Each set file has a SHA256 hash in `agent/evals/MANIFEST.json`. The manifest also stores a hash of the agent's instructions (`agent/instructions.md`). Recording `held_out` or `adversarial` results is refused unless the hashes match, so a later edit to a set or to the instructions cannot slip into a recording unnoticed. Run `python -m agent.evals.freeze --check` to verify every set against the manifest.

## The prompt files

The three files in `prompts/` are the exact texts that produced the `held_out` set, in the order they were sent. The only change: the repository path is written `<PUB>` here. The texts as sent carried the full path.
