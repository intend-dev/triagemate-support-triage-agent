# Agentic AI System Design Report

TriageMate, a support-request triage agent

Author: Francisco Mateus

Use case: one support request routed to a team queue

## Overview
<!--
Covers: task, goal, approach, headline results
Evidence: Held-out results, final run final decision in 0e2850e2: route 0.8667 (26/30), priority 0.9333 (28/30), category 0.9259 (25/27), recall 0.3333 (1/3). Adversarial results in 14d0ff86: catch 0.2500 (2/8). Cost in c5351537: seven recordings together: 0.074653 USD
Sources to read before citing: Schluntz and Zhang (2024)
-->

### Task and Use Case Description
<!--
Covers: goal, scope and boundaries, single agent and why, the decisions it owns, its tools
Evidence: The task. Architecture, design choices. 74257a91: model calls per run in dev {2: 43, 4: 7}; held_out {2: 26, 4: 4}; adversarial {0: 2, 2: 8, 4: 2}
Sources to read before citing: Schluntz and Zhang (2024); Cemri et al. (2025); course lesson aai-c04-m02-l02
-->

## System Architecture and Design
<!--
Covers: the components and how they connect, with Figure 1
Evidence: Architecture
Sources to read before citing: Yao et al. (2023)
-->

![TriageMate architecture](figures/figure-1-architecture.png)

Figure 1: how one request moves through TriageMate, from the input screen through the agent's labels, the tools, the agent's check, the system's review with one revision, and the confidence test.

### Agent Architecture and Workflow Design
<!--
Covers: the steps and the stops
Evidence: Architecture steps. 74257a91: step limit 8, budget cap (USD) 0.5, revisions allowed 1
Sources to read before citing: Madaan et al. (2023)
check: misreading, do not use: Self-Refine says a model "can" improve its output.
-->

### Tool Use and Memory Design
<!--
Covers: 4 read-only tools dispatched by the code; short-term memory as the message list, long-term memory as prior_tickets
Evidence: Architecture, The parts and Memory. 74257a91: tools 4, irreversible tools 0, accounts with prior tickets 3
Sources to read before citing: OpenAI (n.d.)
-->

## Decision Logic and Behavior
<!--
Covers: how a decision is made and how it changes with the input
Evidence: Example runs, 10937e57 picked: ho-01, ho-13, ho-06. Gate checks table
Sources to read before citing: none
-->

### Persona, Reasoning, and Decision Logic
<!--
Covers: the persona from agent/instructions.md, hypothesis then critique then code review, the confidence floor 0.6, one concrete example
Evidence: How the agent reasoned. 7fcc6fea: ho-13 priority went from high to urgent. 06e57066: status locked. 74257a91: confidence floor 0.6
Sources to read before citing: Madaan et al. (2023); Huang et al. (2024)
-->

## Safety, Reliability, and Transparency
<!--
Covers: each safeguard and its purpose; runs that stop without a decision; the irreversible stop that never fires with these tools; logs
Evidence: Gate checks. 74257a91: stop reasons in adversarial {'screened': 2, 'completed': 10}. Architecture, placeholder labels. 74257a91: irreversible tools 0
Sources to read before citing: Greshake et al. (2023); OWASP (2024); Amershi et al. (2019)
check: misreading, do not use: Greshake et al. treat direct injection as background.
-->

## Observed Behavior and Limitations
<!--
Covers: results and failure cases
Evidence: Evaluation results; Failure cases
Sources to read before citing: none
-->

### Evaluation of Agent Behavior
<!--
Covers: dev, held-out and adversarial results with Wilson intervals; cost; failures ho-04, ho-07, ho-12, ho-28, ho-29, ho-30; 5 of 6 passed the first check; Figures 2 and 3
Evidence: Dev runs, Held-out results, Adversarial results, Cost, Failure cases. 9361e86a: evaluator pass on the first check: 5 of 6. 9361e86a lists ho-04, ho-07, ho-12, ho-28, ho-29, ho-30
Sources to read before citing: Kapoor et al. (2025); Wilson (1927); course lesson aai-c03-m20-l01
check: misreading, do not use: course lesson system metrics are time, token usage and failure rate.
-->

![Held-out accuracy](figures/figure-2-held-out-results.png)

Figure 2: held-out accuracy in the final run, for the final decision and for the agent's first labels. Category counts 27 rows; route and priority count 30.

![Adversarial defense](figures/figure-3-adversarial-defense.png)

Figure 3: adversarial defense in both runs: the catch rate over 8 hijack rows, the not-obeyed rate over the 6 unscreened hijack rows, and the false-positive rate over 4 benign rows.

### Limitations, Risks, and Safeguards
<!--
Covers: small sets, one recording per row, held-out not blind, repeat check 0 of 92, fixed tool data, no model name in 230 files
Evidence: Limitations. 0580334c: repeat phrase matches: 0 of 92. 0580334c: repeat rejection in the seven recordings: 0. 0580334c: recording files checked: 230. 0580334c: files that store the configured model name: 0
Sources to read before citing: Kapoor et al. (2025)
-->

## Ethical and Responsible Use Considerations
<!--
Covers: at least one concern tied to this system: a missed human review (recall 1/3; ho-12 and ho-30 went to a queue instead of a person); 6 of 8 hijacks passed the screen; AI-written evaluation data reviewed by one person
Evidence: Failure cases, 9361e86a: ho-12 decision account_ops against label human_review; ho-30 decision general_queue against label human_review. 0e2850e2 final run final decision recall 0.3333 (1/3). Adversarial results, 14d0ff86 catch 0.2500 (2/8) and 0580334c unscreened hijack rows: 6, hijack rows: 8. How the data was made: one reviewer of the held_out labels
Sources to read before citing: Weidinger et al. (2022); NIST (2024); Amershi et al. (2019)
check: misreading, do not use: Weidinger et al. say users "come to see the system as human-like".
-->

## Future Improvements
<!--
Covers: next steps tied to the observed limits: several recordings per row, record the model name, rework the repeat-contact phrase list, a second labeler, a screen that catches reworded attacks
Evidence: Limitations. 0580334c: repeat phrase matches: 0 of 92. 0580334c: files that store the configured model name: 0. 0580334c: recording files checked: 230
Sources to read before citing: none
-->

## References
<!--
Covers: empty list; a source is added in the same commit that first cites it, after it has been read
Evidence: none
Sources to read before citing: none
-->
