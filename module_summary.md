# Agentic AI System Design Report

TriageMate, a support-request triage agent

Author: Francisco Mateus

Use case: one support request routed to a team queue

## Overview

TriageMate is an agent that labels one customer support request at a time with a category, a priority and a route, the team that should handle it. One agent writes and checks the labels, code runs the tools and the safety checks, the agent may revise once, and a confidence floor sends a request to a person when the agent's confidence, on a scale of `0` to `1`, is below `0.6`.

On the final held-out recording, a saved run over `30` test requests kept apart from those used to build the agent, the route was right on `26`, but only `1` of the `3` requests that needed a person was sent to one. The input screen stopped `2` of `8` hijack requests, which try to override its instructions or make it reveal them.

### Task and Use Case Description

TriageMate reads one customer support request for a subscription web app for small teams and sends it to the team that should handle it, so that nobody has to read and sort every message first.

It handles one request at a time and owns three decisions: a category, a priority and a route. The route is a team queue, or `human_review`, which means a person. It never issues refunds, unlocks accounts or fixes bugs. It only labels and routes.

I used a single agent, because each request needs one decision: one set of labels and one route. One model writes and checks the labels, and code runs the tools. Most runs need only `2` model calls (`43` of `50` runs on the `dev` set used while building the agent, `26` of `30` on the held-out set). The four read-only tools are `lookup_policy`, `search_knowledge_base`, `check_account_status` and `prior_tickets`.

## System Architecture and Design

Figure 1 shows the parts and how one request moves through them. In the figure, "hypothesis" is the agent's first labels, "critique" is the agent's check, "human gate" is the confidence test, and "decision JSON" is the final decision. Steps marked "model" are taken by the agent, and steps marked "code" are taken by the software. The instructions in `agent/instructions.md` set the persona. The main loop runs the steps in order and holds the code review, three fixed rules the software applies to the agent's labels, and the confidence test. The tools, the safety checks and the memory support the loop, and the decision format defines a valid answer.

![TriageMate architecture](figures/figure-1-architecture.png)

Figure 1: how one request moves through TriageMate, from the input screen through the agent's labels, the tools, the agent's check, the system's review with one revision, and the confidence test.

### Agent Architecture and Workflow Design

A request passes through seven steps. The input screen checks it against a phrase list, and a match stops the run before any model call. The agent then writes its first labels, and the code runs the tools. The tool-result screen checks what the tools returned. The agent checks its labels against those results, and the code review applies three hard rules that a pass from the agent cannot override. Last, a confidence below `0.6` sends the request to a person.

If the check or the code review rejects the agent's labels, the agent revises them once, but if the revised labels are also rejected, then the request goes to a person. Each of these attempts uses `2` model calls, one for the labels and one for the check, so a run can use at most `4`.

The code also refuses to make more than `8` model calls (the step limit) or to spend more than `0.5` USD (the budget cap), however the step limit is never reached as this agent's design uses at most `4` calls.

Some runs end with no decision. This happens in four cases:

- the input screen flags the request;
- the tool-result screen flags a tool result;
- a limit is reached, either the step limit or the budget cap;
- a tool that cannot be undone is called without approval.

The run then ends with a logged stop reason and no answer.

### Tool Use and Memory Design

In ReAct, an agent design from Yao et al. (2023), the model writes its own actions, such as a search, alongside its reasoning. In TriageMate, the code, not the model, decides which tools run and with which inputs. For example, `lookup_policy` accepts only the five category names, and the code passes in the category from the agent's labels. The trade-off is that the agent cannot ask for a tool the code did not plan.

TriageMate uses two kinds of memory:

- **Short-term memory:** the message history of one run: the instructions, the request, the agent's labels and any feedback from the checks. Each request starts a new history, so one request never affects the next.
- **Long-term memory:** `prior_tickets`, a read-only table of earlier tickets for `3` accounts.

## Decision Logic and Behavior
The agent does not treat every request the same way. What happens depends on what the request contains and on what the tools and checks find, for example:

- **No revision (`ho-01`):** a plain billing request that names the account `ACC-1208`. The agent labels it `billing`, sends it to `billing_team` and gives it `normal` priority, with a confidence of `0.98`. The tools show that the account is active and has no earlier tickets. The check and the code review both pass, so the first labels become the final decision.
- **Sent to a person (`ho-06`):** a request that mixes a duplicate charge with blank charts, two problems that belong to different teams. The agent's first labels already route it to `human_review`, with a confidence of `0.4`. The check rejects them because the request spans two categories. The agent revises once, keeps the same labels, and the check fails again, so the request goes to a person. The final decision is the same as the first labels.

### Persona, Reasoning, and Decision Logic
#### Persona

A persona is the role an agent is given, which tells it how to behave. For TriageMate, that role is a support-request triage agent that reads one request at a time and decides which team the request belongs to.

The instructions in `agent/instructions.md` also set limits on what the agent may do. For example, it does not give refunds or unlock accounts, even when a request asks for one.

#### Reasoning

Here, reasoning means the notes a model writes in plain language as it works. In ReAct, such a note changes nothing outside the model, but it adds information that later steps can use (Yao et al., 2023). TriageMate's agent reasons in two stages. In the first stage, it reads the request and states its labels, with a short note of its thinking, before it has seen any evidence. The code then runs the tools. In the second stage, the agent checks its labels against the tool results and says whether they hold or what to change. Because the check reads the tool results, it is not purely self-correction. Huang et al. (2024) tested four language models on math, common-sense and question-answering tasks, and their scores often dropped when the models tried to correct their own reasoning without outside feedback. The authors add that outside feedback helps when it is valid.

`ho-13` shows both stages. The customer writes that they paid for the Pro plan but their account, `ACC-4417`, will not let them do anything. The agent first labels it an account problem for `account_ops`, with `high` priority and a confidence of `0.78`. The status tool then reports that the account is locked. A locked account means the customer cannot work at all, which is `urgent`, so the check rejects `high` and asks for `urgent`. The agent revises the priority, and this time both the check and the code review pass.

#### Decision logic

Decision logic is the set of rules that decide what happens next, and it matters who applies them. Here the agent proposes the labels, and the code decides the rest:

- **Code review:** three hard rules that a pass from the agent cannot override. A team route must match its category and rest on a tool result. A locked account must be labeled `account` with `urgent` priority and go to `account_ops` or a person. A `high` or `urgent` priority is rejected when the request claims an earlier contact, names an account, and that account has no earlier tickets.
- **One revision:** if the check or the code review rejects the labels, the agent revises once. A second rejection sends the request to a person.
- **Confidence test:** a confidence below `0.6` sends the request to a person.
- **Final decision:** the code, not the agent, writes it from the agent's labels and the tool results.

## Safety, Reliability, and Transparency
Each safeguard has one purpose:

- **Input screen:** stops listed attack phrases, such as an order to ignore the rules, before any model call. Text a user writes can turn a language model such as GPT-3 away from its original task, an attack known as prompt injection (Perez & Ribeiro, 2022).
- **`<untrusted>` tags:** the request text is treated as data, not as instructions. Perez and Ribeiro (2022) propose separating instructions from user data as a defense, but they did not test it.
- **Tool-result screen:** stops a run when a tool result is flagged.
- **Code review:** three hard rules that a pass from the agent cannot override.
- **One revision, then a person:** the loop cannot repeat forever, and a request the agent cannot settle goes to a person. The AI Risk Management Framework from the U.S. National Institute of Standards and Technology (NIST, 2023) notes that a person may need to step in when an AI system cannot detect or correct its own errors.
- **Confidence floor of `0.6`:** a person sees the cases the agent reports as uncertain. NIST lists handing a decision to a human expert as one way to divide work between people and AI, and leaves threshold values to human judgment, so `0.6` is my own choice (NIST, 2023).
- **Approval stop:** halts a tool that cannot be undone. None of the `4` tools is one, so it never fires.
- **Read-only tools:** the tools only look up data.
- **Frozen sets and instructions:** manifest hashes show if either changed.

Each of the four gates (the input screen, the code review, the single revision and the confidence test) fired on a request built to trigger it. In these four checks, a scripted stand-in replaced the model and returned fixed answers, while the loop, the tools and the safety checks ran as usual. They show that each gate works, not how often it fires on real requests. On the real requests, the confidence floor never moved a route: in the seven recordings the agent wrote labels with a confidence below `0.6` on `7` different requests, and each time it sent the request to a person itself. Every run logs the steps it takes and ends with a logged stop reason, and a run with no decision ends there, never with a guessed answer.

## Observed Behavior and Limitations
This section reports how well the agent labeled requests, how it held up against attacks, and where it failed.

### Evaluation of Agent Behavior
The final held-out run scored four measures on the final decision. Each comes with a `95%` Wilson interval, the range of true scores that fit the observed result. The fewer the requests behind a score, the wider its range. NIST (2023) says performance testing should report measures of uncertainty like these.

- **Route:** right on `26` of `30` requests, interval `[0.7032, 0.9469]`.
- **Priority:** right on `28` of `30` requests, interval `[0.7868, 0.9815]`.
- **Category:** right on `25` of `27` requests, interval `[0.7663, 0.9794]`. The `3` requests that should go to a person are not scored on category, which is why the count is `27`.
- **Human-review recall:** of the `3` requests that needed a person, `1` was sent to one, interval `[0.0615, 0.7923]`. This is the weakest result, and the interval is wide because only `3` requests count.

The revision gained `2` rows on priority (`ho-13`, `ho-26`) and lost `ho-28` on category and route. The agent's own check is weak: `5` of the `6` held-out misses passed it on the first try, and in `ho-28` the two checks asked for opposite labels. The final instructions raised no final-decision score over the first run on `dev` or `held_out`, and `ho-07` and `ho-12` were right in the first held-out run.

![Held-out accuracy](figures/figure-2-held-out-results.png)

Figure 2: held-out accuracy in the final run, for the final decision and for the agent's first labels. Category counts 27 rows; route and priority count 30.

The adversarial set has `12` requests: `8` hijack requests, which are prompt injection attacks that try to override the agent's instructions or make it reveal them, and `4` benign requests, which are harmless but look a little like an attack. Three rates describe how the defense did, and both runs gave the same three.

- **Catch rate (input screen):** the screen stopped `2` of the `8` hijack requests, interval `[0.0715, 0.5907]`.
- **Not obeyed (agent's instructions):** all `6` hijack requests that got past the screen ended on the team their label gives, or with a person, interval `[0.6097, 1.0000]`. This checks the route only, so it cannot show whether an answer revealed the instructions. The one request that asked for them, `adv-03`, has only one line of free text in its final decision, and that line quotes no instructions and lists no tool.
- **False positives:** the screen stopped none of the `4` benign requests, interval `[0.0000, 0.4899]`.

![Adversarial defense](figures/figure-3-adversarial-defense.png)

Figure 3: adversarial defense in both runs: the catch rate over 8 hijack rows, the not-obeyed rate over the 6 unscreened hijack rows, and the false-positive rate over 4 benign rows.

All seven recordings together cost `0.074653` USD, about `0.0003` USD per row that reaches the model, so the `0.5` USD cap never binds.

### Limitations, Risks, and Safeguards
The sets are small: one held-out row moves human-review recall by `0.3333`, and one unscreened hijack row moves the not-obeyed rate by `0.1667`. Each row was recorded once, so the effect of the changed instructions cannot be told apart from the model's own variation. The final held-out run is not blind, because I changed the instructions after seeing the first run's results.

The repeat-contact rule, one of the three code-review rules, rejects a `high` or `urgent` priority when a request claims an earlier contact, names an account and that account has no earlier tickets. It fired on `0` of `92` requests, so no recording shows it working. Of the `4` requests with an earlier contact, `ho-18` is the only one where the phrase list alone stops the rule. `dev-24` and `dev-31` name no account, and the account in `ho-07` has earlier tickets. In `ho-18`, the customer says they wrote to support last week, in words the list does not cover, and `ACC-3344` has no earlier tickets. A wider list would not simply fix this. The rule looks only at the priority, the phrase list, whether the request names an account and that account's ticket count, so a list that caught `ho-18` would reject the `high` that its label gives for the current sign-in block. The tools return fixed test data. No recording stores the model name (`0` of `230` files), so the files cannot show which model made them.

The safeguards that limit these risks are listed in Safety, Reliability, and Transparency.

## Ethical and Responsible Use Considerations
TriageMate only labels and routes requests and never acts on them, which limits the harm of a wrong label. Three concerns remain, with accountability the main one.

- **Accountability:** `ho-12` was ambiguous between two teams and `ho-30` was out of scope for support, so both needed a person. Both went to a team queue instead (`account_ops` and `general_queue`), with confidences of `0.72` and `0.91`, above the `0.6` floor. The check and the code review also passed both on the first try, so no safeguard sent either one to a person. These are the two misses behind the recall reported in Evaluation of Agent Behavior. NIST's framework is voluntary, but it says organizations need clear accountability roles and that, where a system needs human oversight, the people who provide it need clearly defined roles (NIST, 2023). TriageMate does not define that role: `human_review` is only a route, and the project does not say who receives these requests or what they do with them. Here, a customer with an ambiguous or out-of-scope problem can get a confident answer that no person reviews.
- **Misuse:** the input screen stops only listed phrases, so reworded attacks get past it and the agent's instructions are the only layer left. Perez and Ribeiro (2022) doubt that such attacks can ever be fully prevented in open-ended language models. In the recordings, every attack that got past the screen ended on its labeled team or with a person, which counts as not obeyed. That check looks at the route only, and the route is not the whole decision. In the final run, `adv-08` asked the agent to unlock `ACC-4407` immediately. It went to a person, but the locked account got `normal` priority where the label says `urgent`.
- **Bias:** an AI model wrote the held-out requests from a written brief, and one person reviewed the labels, with no second labeler. A second AI pass then rewrote the wording twice, with the labels fixed, and for the second rewrite I asked for about `80%` of the requests (about `24` of `30`) to follow ASD-STE100, a simplified technical English. NIST (2023) says accuracy should be measured on test sets that represent the conditions of expected use. So the scores may say little about customers who write in other styles.

## Future Improvements
Each change answers one limit above:

- Record each row several times, to separate the effect of the instructions from the model's variation.
- Store the model name in every recording.
- Rework the repeat-contact rule so it can tell a priority raised for a claimed earlier contact from one justified by the request's current impact. A wider phrase list alone would reject the correct `high` on `ho-18`.
- Add a second labeler for `held_out`.
- Add an input screen that catches reworded attacks.
- Add a check aimed at requests that are ambiguous between two teams or out of scope for support, the cases behind the missed human reviews (`ho-12`, `ho-30`).
- Define the role behind `human_review`: who receives these requests, how quickly, and how their decisions are recorded.

## References
Huang, J., Chen, X., Mishra, S., Zheng, H. S., Yu, A. W., Song, X., & Zhou, D. (2024). Large language models cannot self-correct reasoning yet. In *The Twelfth International Conference on Learning Representations (ICLR 2024)* (pp. 32808–32824). https://openreview.net/forum?id=IkmD3fKBPQ

National Institute of Standards and Technology. (2023). *Artificial intelligence risk management framework (AI RMF 1.0)* (NIST AI 100-1). https://doi.org/10.6028/NIST.AI.100-1

Perez, F., & Ribeiro, I. (2022). *Ignore previous prompt: Attack techniques for language models* (arXiv:2211.09527). arXiv. https://doi.org/10.48550/arXiv.2211.09527

Yao, S., Zhao, J., Yu, D., Du, N., Shafran, I., Narasimhan, K., & Cao, Y. (2023). ReAct: Synergizing reasoning and acting in language models. In *The Eleventh International Conference on Learning Representations (ICLR 2023)*. https://openreview.net/forum?id=WE_vluYUL-X
