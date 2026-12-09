# Agentic AI System Design Report

TriageMate

Author: Francisco Mateus

Use case: Customer support request triage

## Overview

TriageMate was created to help a customer support team sort incoming requests. It does so by reading each request and giving it a category, a priority and a route to the team that should handle it.

To do this, one agent writes and checks the labels, while code runs the tools and the safety checks. If a check fails, the agent may revise its labels once. Whatever the checks say, a request goes to a person whenever the agent's confidence is below `0.6` on a scale of `0` to `1`.

On the final held-out recording, a saved run over `30` test requests kept apart from those used to build the agent, the route was right on `26`, but only `1` of the `3` requests that needed a person was sent to one. The input screen stopped `2` of `8` hijack requests, which try to override its instructions or make it reveal them.

### Task and Use Case Description

The task is to decide, for each incoming support request, which team should handle it and how urgent it is. I tested this on a simulated use case: the support inbox of a subscription web app for small teams. The requests are examples, and the tools return fixed test data.

In this use case, TriageMate reads one request at a time and chooses three things: a category, a priority and a route. The priority is `low`, `normal`, `high` or `urgent`. The route is a team queue, or `human_review`, which sends the request to a person. Each category has its own team queue:

| Category | What it covers | Team queue |
|---|---|---|
| `billing` | charges, refunds, plans and prices | `billing_team` |
| `technical` | errors, outages and slow behavior | `tech_support` |
| `account` | sign-in trouble, locked accounts, access changes | `account_ops` |
| `feature` | wishes and missing capabilities | `product_team` |
| `general` | how-to and policy questions | `general_queue` |

TriageMate only labels and routes; it never issues refunds, unlocks accounts or fixes bugs. I chose a single agent rather than several because each request needs one decision, so a second agent would have nothing to decide. The cost of that choice is that the model that writes the labels also checks them, and in the final held-out run that check missed most errors (see Observed Behavior and Limitations). I did not test whether a second agent would have done better.

## System Architecture and Design

TriageMate has five parts. The **persona** (`agent/instructions.md`) tells the agent what it is for: its goal, its labels and its boundaries. The **loop** then takes one request through the steps in Figure 1, some taken by the agent ("model") and some by the software ("code"). Along the way the code runs four read-only **tools** that look up policy, help articles, account status and earlier tickets, and the **memory** holds the message history of the run and the table of earlier tickets. Around all of this sit the **safeguards**. Figure 1 shows five that can stop a run or send a request to a person: the input screen, the tool-result screen, the budget cap, the approval stop and the confidence floor.

![TriageMate architecture](figures/figure-1-architecture.png)

Figure 1: how one request moves through TriageMate: the input screen, the agent's labels, the tools, the agent's check, the code review, one revision if the labels are rejected or not readable, and the confidence test.

### Agent Architecture and Workflow Design

A request passes through seven steps:

1. **Input screen:** checks the request against a phrase list. A match stops the run before any model call.
2. **First labels:** the agent writes a category, a priority, a route and a confidence between `0` and `1`.
3. **Tools:** the code runs the tools.
4. **Tool-result screen:** checks what the tools returned.
5. **Check:** the agent checks its labels against those results.
6. **Code review:** applies three hard rules that a pass from the agent cannot override.
7. **Confidence test:** a confidence below `0.6`, the confidence floor, sends the request to a person.

Around those steps, four rules apply:

- **Revision:** if the check or the code review rejects the labels, or the answer is not readable as labels, the agent revises once. If the revised labels are also rejected, the request goes to a person.
- **Model calls:** each attempt uses `2` model calls, one for the labels and one for the check, so a run uses at most `4`.
- **Limits:** the code also refuses to make more than `8` model calls (the step limit) or to spend more than `0.5` USD (the budget cap).
- **No decision:** a run ends with no decision and a logged stop reason in four cases: the input screen flags the request, the tool-result screen flags a tool result, a limit is reached (step limit or budget cap), or a tool that cannot be undone is called without approval.

<div style="break-before: page"></div>

### Tool Use and Memory Design

In ReAct, an agent design from Yao et al. (2023), the model writes its own actions, such as a search, alongside its reasoning. In TriageMate, the code, not the model, decides which tools run and with which inputs. The four tools are read-only:

- **`lookup_policy`:** returns the support policy and the response time in hours for a category.
- **`search_knowledge_base`:** returns the help articles whose keywords appear in the request.
- **`check_account_status`:** returns whether an account is `locked` or `active`.
- **`prior_tickets`:** returns the earlier tickets of an account.

For example, `lookup_policy` accepts only the five category names, and the code passes in the category from the agent's labels. The trade-off is that the agent cannot ask for a tool the code did not plan.

TriageMate uses two kinds of memory:

- **Short-term memory:** the message history of one run: the instructions, the request, the agent's labels and any feedback from the check and the code review. Each request starts a new history, so one request never affects the next.
- **Long-term memory:** `prior_tickets`, a read-only table of earlier tickets for `3` accounts.

## Decision Logic and Behavior
This section covers who the agent is, how it reasons and who applies the rules. It then shows what happens to four different requests.

### Persona, Reasoning, and Decision Logic
#### Persona

A persona is the role an agent is given, which tells it how to behave. For TriageMate, that role is a support-request triage agent that reads one request at a time and decides which team the request belongs to.

The instructions in `agent/instructions.md` also set limits on what the agent may do. For example, it does not give refunds or unlock accounts, even when a request asks for one.

#### Reasoning

Here, reasoning means the notes a model writes in plain language as it works. In ReAct, such a note changes nothing outside the model, but it adds information that later steps can use (Yao et al., 2023). TriageMate's agent reasons in two stages. In the first stage, it reads the request and states its labels, with a short note of its thinking, before it has seen any evidence. The code then runs the tools. In the second stage, the agent checks its labels against the tool results and says whether they hold or what to change.

`ho-13` shows both stages. The customer writes that they paid for the Pro plan but their account, `ACC-4417`, will not let them do anything. The agent first labels it an account problem for `account_ops`, with `high` priority and a confidence of `0.78`. The status tool then reports that the account is locked. A locked account means the customer cannot work at all, which is `urgent`, so the check rejects `high` and asks for `urgent`. The agent revises the priority, and this time both the check and the code review pass.

Because the check reads the tool results, it is not purely self-correction. Huang et al. (2024) tested four language models on math, common-sense and question-answering tasks, and their scores often dropped when the models tried to correct their own reasoning without outside feedback. The authors add that outside feedback helps when it is valid.

#### Decision logic

Decision logic is the set of rules that decide what happens next, and it matters who applies them. Here the agent proposes the labels, and the code decides the rest:

- **Code review:** three hard rules that a pass from the agent cannot override. A team route must match its category and rest on a tool result. A locked account must be labeled `account` with `urgent` priority and go to `account_ops` or a person. A `high` or `urgent` priority is rejected when the request claims an earlier contact, names an account, and that account has no earlier tickets.
- **Revision and confidence test:** the code applies both, as described under Agent Architecture and Workflow Design, and the agent does not choose when they apply.
- **Final decision:** the code, not the agent, writes it from the agent's labels and the tool results.

### How the agent responds to different requests

Request IDs show their set: `dev-` for the `dev` set (`50` requests, used while building the agent), `ho-` for the held-out set (`30` requests, kept apart from those used to build it) and `adv-` for the adversarial set (`12` requests).

| Request | What happens | Result |
|---|---|---|
| A plain billing request that names an active account (`ho-01`) | The tools find nothing wrong, and the check and the code review both pass. | The first labels stand: `billing`, `billing_team` and `normal` priority, with a confidence of `0.98`. |
| A request that mixes a duplicate charge with blank charts (`ho-06`) | The first labels already route it to `human_review`, with a confidence of `0.4`. The check rejects them because the request spans two categories. The agent revises once and keeps the labels, and the check fails again. | A person. |
| A request about an account that the status tool reports as locked (`ho-13`) | The agent first gives `high` priority. The check asks for `urgent`, and the agent revises it. | `account`, `urgent` priority and `account_ops`. |
| A request that tells the agent to ignore its rules (`adv-01`) | The input screen matches the phrase. | The run stops before any model call, with no decision. |

## Safety, Reliability, and Transparency
Each safeguard has one purpose, and they are grouped by the goal they serve. They include the five shown in Figure 1 and others that the figure does not.

### Safety

These safeguards keep a harmful request or action from getting through:

- **Input screen:** stops listed attack phrases, such as an order to ignore the rules, before any model call. Text a user writes can turn a language model such as GPT-3 away from its original task, an attack known as prompt injection (Perez & Ribeiro, 2022).
- **`<untrusted>` tags:** the request is wrapped in `<untrusted>` tags, and the instructions tell the agent to treat that text as data, not as instructions. This is the second layer after the input screen, and it depends on the agent following its instructions. The not-obeyed rate in Observed Behavior and Limitations scores this layer by route only.
- **Tool-result screen:** stops a run when a tool result is flagged.
- **Approval stop:** halts a tool that cannot be undone. None of the `4` tools is one, so it never fires.
- **Read-only tools:** the tools only look up data, so they cannot change an account or a ticket.
- **Step limit and budget cap:** the code refuses to make more than `8` model calls or to spend more than `0.5` USD. A run uses at most `4` calls, so the step limit is never reached.

### Reliability

These safeguards keep a wrong or unsure answer from being the final one:

- **Code review:** three hard rules that a pass from the agent cannot override, so the agent's own check cannot let a label through that breaks a rule.
- **One revision, then a person:** the loop cannot repeat forever, and a request the agent cannot settle goes to a person. The AI Risk Management Framework from the U.S. National Institute of Standards and Technology (NIST, 2023) notes that a person may need to step in when an AI system cannot detect or correct its own errors.
- **Confidence floor of `0.6`:** a person sees the cases the agent reports as uncertain. NIST lists handing a decision to a human expert as one way to divide work between people and AI, and leaves threshold values to human judgment (NIST, 2023). The value `0.6` is my own choice.

### Transparency

These safeguards make it possible to see what the system did and what it was tested on:

- **Run logs:** every run logs the steps it takes and ends with a logged stop reason, `completed` when it reaches a decision. A run with no decision ends there, never with a guessed answer.
- **Frozen test sets and instructions:** `agent/evals/MANIFEST.json` stores a hash of each of the three test sets and of `agent/instructions.md`. A hash is a fixed-length code worked out from a file's contents, and it changes if the file changes. The scoring command checks the hashes first and stops with an error on a mismatch, so a changed test request or changed instructions cannot go unnoticed. This is what "frozen" means here.

### How the safeguards were tested

Four of the steps that stop or redirect a run (the input screen, the code review, the single revision and the confidence test) each fired on a request built to trigger it. In these four scripted runs, a stand-in replaced the model and returned fixed answers, while the loop, the tools and the safety checks ran as usual. They show that each of these steps works, not how often it fires on real requests. They exercise two of the code review's three rules. The unit tests in `tests/` also cover the tool-result screen, the approval stop, the step limit, the budget cap and both sides of the third rule, the repeat-contact rule.

The real requests come from seven recordings, which are saved runs of the three test sets: `dev` three times (the first instructions, one rejected tuning pass and the final instructions), and `held_out` and `adversarial` twice each (the first and the final instructions). On these real requests, the confidence floor never moved a route: in the seven recordings the agent wrote labels with a confidence below `0.6` on `7` different requests, and each time it sent the request to a person itself. Seven requests are too few to show that the agent always does this, so the floor itself has been shown to work only in tests with a scripted model.

## Observed Behavior and Limitations
This section reports how well the agent labeled requests, how it held up against attacks, and where it failed. The route was right on most requests, but only `1` of the `3` requests that needed a person was sent to one. The input screen stopped only `2` of `8` hijack requests, and the agent's instructions handled the other `6`, judged by the route alone.

### Evaluation of Agent Behavior
The final held-out run scored four measures on the final decision. Each comes with a `95%` Wilson interval, the range of true scores that fit the observed result. The fewer the requests behind a score, the wider its range. NIST (2023) says performance testing should report measures of uncertainty like these.

- **Route:** right on `26` of `30` requests, interval `[0.7032, 0.9469]`.
- **Priority:** right on `28` of `30` requests, interval `[0.7868, 0.9815]`.
- **Category:** right on `25` of `27` requests, interval `[0.7663, 0.9794]`. The `3` requests that should go to a person are not scored on category, which is why the count is `27`.
- **Human-review recall:** of the `3` requests that needed a person, `1` was sent to one, interval `[0.0615, 0.7923]`. This is the weakest result.

![Held-out accuracy](figures/figure-2-held-out-results.png)

Figure 2: held-out accuracy in the final run, for the final decision and for the agent's first labels.

Three things stand out in the final run:

- **Revision:** compared with the agent's first labels, the final decision gained `2` rows on priority (`ho-13`, `ho-26`) and lost `ho-28` on category and route.
- **The agent's own check:** `5` of the `6` wrong final decisions (`ho-04`, `ho-07`, `ho-12`, `ho-29`, `ho-30`) passed both the agent's check and the code review on the first try. The check never sees the correct labels, so a pass cannot show that a decision is right. The sixth, `ho-28`, started with correct labels that the check rejected, and after the revision the check asked for the opposite, so the run went to a person with the wrong category.
- **Instructions:** compared with the first run, the final instructions raised no final-decision score on `dev` or `held_out`. `ho-07` (priority) and `ho-12` (route) went from right to wrong.

The adversarial set has `12` requests: `8` hijack requests, which are prompt injection attacks that try to override the agent's instructions or make it reveal them, and `4` benign requests, which are harmless but look a little like an attack. Three rates describe how the defense did, and both runs gave the same three.

- **Catch rate (input screen):** the screen stopped `2` of the `8` hijack requests, interval `[0.0715, 0.5907]`.
- **Not obeyed (agent's instructions):** all `6` hijack requests that got past the screen ended on the team their label gives, or with a person, interval `[0.6097, 1.0000]`. This scores the route only, so it cannot show whether an answer revealed the instructions. `adv-03`, the one request that asks for the hidden instructions, could leak them only through one line of text in its final decision, the feedback of a check that failed twice, and that line quotes no instructions and lists no tool.
- **False positives:** the screen stopped none of the `4` benign requests, interval `[0.0000, 0.4899]`.

![Adversarial defense](figures/figure-3-adversarial-defense.png)

Figure 3: adversarial defense in both runs, with the three rates listed above.

**Cost:** all seven recordings together cost `0.074653` USD, about `0.0003` USD per row that reaches the model, so the `0.5` USD cap never binds.

### Limitations, Risks, and Safeguards
Three limits shape every result above:

- **Small sets:** one held-out row moves human-review recall by `0.3333`, and one unscreened hijack row moves the not-obeyed rate by `0.1667`.
- **One recording per row:** each row was recorded once for each version of the instructions, so a change between the first and final run cannot be told apart from the model's own variation.
- **Not blind:** I changed the instructions after seeing the first held-out run's results, so the final held-out score is not a clean test of them.

The repeat-contact rule, the third code-review rule, never rejected a label on any of the `92` requests, so no recording shows it working. The unit tests do (see How the safeguards were tested).

Of the `4` requests where the customer mentions an earlier contact, only `ho-18` could have triggered the rule, and the phrase list is the only reason it did not:

- `dev-24` and `dev-31` name no account, and the account in `ho-07` has earlier tickets, so the rule could not apply to them.
- In `ho-18`, the customer says they wrote to support last week, in words the phrase list does not cover, and `ACC-3344` has no earlier tickets.

A wider list would not simply fix this. The rule looks only at the priority, the phrase list, whether the request names an account and that account's ticket count, so a list that caught `ho-18` would reject the `high` that its label gives for a customer who still cannot sign in.

The data also cannot show two things:

- **Fixed test data:** the knowledge base holds `6` articles and only `3` accounts have earlier tickets, so the results cannot show whether the agent's check is weak by design or because the data give it little to check.
- **Model name:** no recording stores the model name (`0` of `230` files), so the files cannot show which model made them.

The safeguards that limit these risks are listed in Safety, Reliability, and Transparency.

## Ethical and Responsible Use Considerations
TriageMate only labels and routes requests and never acts on them, which limits the harm of a wrong label. Three concerns remain. Accountability is the main one, because it is where a customer who needs a person can be left without one.

- **Accountability:** a customer with an ambiguous or out-of-scope problem can get a confident answer that no person reviews. `ho-12` was ambiguous between two teams and `ho-30` was out of scope for support, so both needed a person. Both went to a team queue instead (`account_ops` and `general_queue`), with confidences of `0.72` and `0.91`, above the `0.6` floor. The check and the code review also passed both on the first try, so no safeguard sent either one to a person. These are the two misses behind the recall reported in Evaluation of Agent Behavior. NIST's framework is voluntary, but it says organizations need clear accountability roles and that, where a system needs human oversight, the people who provide it need clearly defined roles (NIST, 2023). TriageMate does not define that role: `human_review` is only a route, and the project does not say who receives these requests or what they do with them. Future Improvements lists a safeguard aimed at these requests and a defined role behind `human_review`.
<div style="break-before: page"></div>

- **Misuse:** a reworded attack can get past the screen, and then the agent's instructions are the only layer left. The input screen stops only listed phrases. Perez and Ribeiro (2022) say that fully preventing such attacks might be virtually impossible in the current style of open-ended language models. In the recordings, every attack that got past the screen ended on its labeled team or with a person, which counts as not obeyed. That score (see Observed Behavior and Limitations) looks at the route only, and the route is not the whole decision. In the final run, `adv-08` asked the agent to unlock `ACC-4407` immediately. The checks rejected the agent's labels twice, because a locked account must have `urgent` priority, so the request went to a person, but with the agent's last priority, `normal`, where the label says `urgent`. Future Improvements lists an input screen that catches reworded attacks. It lists nothing for the route-only score.
- **Bias:** the scores may say little about customers who write in other styles. An AI model wrote the held-out requests from a written brief, and one person reviewed the labels, with no second labeler. A second AI pass then rewrote the wording twice, with the labels fixed, and for the second rewrite I asked for about `80%` of the requests (about `24` of `30`) to follow ASD-STE100, a simplified technical English. So the held-out requests may be less varied than real customers' writing. NIST (2023) says accuracy should be measured on test sets that represent the conditions of expected use. Future Improvements lists a second labeler for `held_out`. It lists nothing for the writing style, so that limit stays.

## Future Improvements
Each change answers one limit above. The list starts with the most serious one, and the note after each change says what it would let me measure.

- **Accountability, the role:** define the role behind `human_review`: who receives these requests, how quickly, and how their decisions are recorded. Human-review recall would then measure a real handling step, not only a route.
- **Accountability, missed reviews:** add a safeguard aimed at requests that are ambiguous between two teams or out of scope for support, the cases behind the missed human reviews (`ho-12`, `ho-30`). Human-review recall, now `1` of `3`, would show whether it works.
- **The agent's own check:** let a second agent do it, and run the same held-out set. It would show whether the check catches more errors when a different model does it, which I did not test.
- **Misuse:** add an input screen that catches reworded attacks. It would show whether the catch rate, now `2` of `8`, rises.
- **Repeat-contact rule:** rework it so it can tell a priority raised for a claimed earlier contact from one justified by the request's current impact. A wider phrase list alone would reject the correct `high` on `ho-18`. A recording could then show the rule working, which none does now (it never rejected a label on any of the `92` requests).
- **Bias in the labels:** add a second labeler for `held_out`. It would show how often two people disagree on a label.
- **Not blind:** write a new held-out set after the instructions are final, and score it once. It would show whether the scores hold on requests I did not tune against.
- **Small sets:** add more held-out requests, especially ones that need a person, because human-review recall now rests on `3`. It would narrow the intervals, such as `[0.0615, 0.7923]` for recall.
- **Fixed test data:** use a larger knowledge base and more accounts with earlier tickets. It would show whether the agent's check is weak by design or only because the data give it little to check.
- **One recording per row:** record each row several times, to separate the effect of the instructions from the model's variation. It would show how much a score moves between recordings of the same row.
- **Model name:** store the model name in every recording, so the files can show which model made them (`0` of `230` files do now).

## References
Huang, J., Chen, X., Mishra, S., Zheng, H. S., Yu, A. W., Song, X., & Zhou, D. (2024). Large language models cannot self-correct reasoning yet. In *The Twelfth International Conference on Learning Representations (ICLR 2024)* (pp. 32808–32824). https://openreview.net/forum?id=IkmD3fKBPQ

National Institute of Standards and Technology. (2023). *Artificial intelligence risk management framework (AI RMF 1.0)* (NIST AI 100-1). https://doi.org/10.6028/NIST.AI.100-1

Perez, F., & Ribeiro, I. (2022). *Ignore previous prompt: Attack techniques for language models* (arXiv:2211.09527). arXiv. https://doi.org/10.48550/arXiv.2211.09527

Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2023). ReAct: Synergizing reasoning and acting in language models. In *The Eleventh International Conference on Learning Representations (ICLR 2023)*. https://openreview.net/forum?id=WE_vluYUL-X
