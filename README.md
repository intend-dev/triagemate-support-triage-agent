# TriageMate: a support request triage agent

Capstone project for the Master's Degree in AI, module "Design of Autonomous and Semi-Autonomous Agentic Workflows" (Project 6, Agentic AI Systems).

**Author:** Francisco Mateus · **Repository:** https://github.com/intend-dev/triagemate-support-triage-agent

## Overview

TriageMate reads one customer support request at a time and decides which team should handle it and how urgent it is. For each request it gives a category, a priority and a route, which is a team queue or a person. One agent writes the labels and checks them. Code runs four read-only tools and the safety checks. The agent may revise its labels once, and any request on which its confidence is below `0.6` goes to a person. The use case is simulated: the support inbox of a subscription web app for small teams, with example requests and tools that return fixed test data.

On the final held-out run, the route was right on `26` of `30` requests, but only `1` of the `3` requests that needed a person was sent to one. The held-out set is made of requests kept apart from those used to build the agent. I changed the instructions after seeing the first held-out run, so the final score is not a blind test. The input screen stopped `2` of `8` hijack requests, which try to override the agent's instructions or make it reveal them. The report discusses these results and their limits.

**Tech stack:** Python `3.12`, the OpenAI Python SDK, pydantic, pytest, Jupyter (`nbconvert`) and matplotlib. The report PDF is built with headless Chromium.

## Where to find each part

| What | Where |
|---|---|
| The Agentic AI System Design Report | `module_summary.pdf` (source: `module_summary.md`) |
| The notebook, with example runs, failure cases and a summary | `agentic_system.ipynb` |
| The agent's code | `agent/` |
| The agent's instructions and settings | `agent/instructions.md`, `agent/agent.py` |
| Test requests and the prompts that produced one set | `agent/evals/sets/` |
| Saved runs the results come from | `agent/runs/` |
| Dependencies | `requirements.txt` (Python `3.12`) |
| Tests | `tests/` |

Start with `module_summary.pdf`, then read `agentic_system.ipynb`, the executed notebook that holds the evidence behind it.

## Repository

- `module_summary.pdf` and `module_summary.md`: the Agentic AI System Design Report and its Markdown source
- `agentic_system.ipynb`: the executed notebook with the task, the design, the evaluation results and how to run each command
- `agent/instructions.md`: the agent's instructions
- `agent/agent.py`: the settings: the model name, the step limit, the budget cap and the price table
- `agent/tools/`: the four read-only tools
- `agent/guards/`: the input and tool-result screens, the budget cap and the risk table that marks which tools can be undone
- `agent/loop.py`, `agent/decision.py`: the loop that moves a request through the steps and the final decision
- `agent/live.py`, `agent/replay.py`, `agent/run.py`: the live run, the replay of a saved run and the command line for both
- `agent/evals/`: the evaluation sets (`sets/`), the prompts that produced the `held_out` set (`sets/prompts/`), the hashes that freeze the sets (`MANIFEST.json`) and the scoring and freeze commands
- `agent/runs/`: `230` saved runs, recorded from live runs of this agent, one file per request, that replays and scoring read
- `tests/`: the unit tests
- `build/build_report.py`: builds the report PDF from the Markdown and checks the result
- `build/architecture_figure.py`: draws Figure 1
- `figures/`: the three report figures; Figure 1 comes from `build/architecture_figure.py`, Figures 2 and 3 are written by the notebook
- `requirements.txt`, `.python-version`: the pinned packages and the Python version

## Environment Setup

**Prerequisites**

- Python `3.12`, the version named in `.python-version`
- pip
- Optional: Chromium at `/usr/bin/chromium` (or set `CHROME_BIN`), only to rebuild the report PDF
- Optional: an OpenAI API key, only for a live run

**Install**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

On Windows, create the environment with `py -3.12 -m venv .venv` and activate it with `.venv\Scripts\activate.bat` (Command Prompt) or `.venv\Scripts\Activate.ps1` (PowerShell), as the Python `venv` documentation describes.

Developed and run on Linux. On other systems the commands below should work the same once the environment is active, but I have not tested them there.

## Run / Usage

Run every command from the repository root, with the environment active. None of them needs an API key except the live run at the end.

```bash
# Replay one saved run through the tools and the guards (no model call)
python -m agent.run --replay held_out/ho-01

# Score the final held-out recording
python -m agent.evals --set held_out --runs agent/runs/held_out

# Run every cell of the notebook and save the executed copy as nb-check.ipynb (delete it afterwards)
# (this rewrites figures/figure-2-held-out-results.png and figures/figure-3-adversarial-defense.png)
jupyter nbconvert --to notebook --execute --output nb-check.ipynb agentic_system.ipynb

# Rebuild the report PDF from module_summary.md
python build/build_report.py
```

The notebook lists the other recordings you can score with the same command, in its "How to run" section.

**Live run.** A live run spends money, so none of the commands above makes one. The saved runs in `agent/runs/` were recorded live. Each new run is capped at `0.5` USD and is saved to `agent/runs/<name>.jsonl`. The code does not read a `.env` file, so set the variables in your shell first. On Linux or macOS:

```bash
export OPENAI_API_KEY=<your key>
export OPENAI_BASE_URL=<only if you use a compatible endpoint>
python -m agent.run --live my-run --request "I was charged twice this month."
```

## Testing

```bash
python -m pytest -q
python -m agent.evals.freeze --check
```

The tests run offline. The freeze check compares each evaluation set and the agent's instructions with the hashes in `agent/evals/MANIFEST.json`, and prints `sets verified: dev, held_out, adversarial` when they match.

## Data

The evaluation uses three sets of example requests, each with the labels I expect: `dev` (`50` requests), `held_out` (`30`) and `adversarial` (`12`). The `held_out` requests were written by an AI model from a written brief and then reworded twice by a second AI pass, with the labels fixed. I wrote the `dev` and `adversarial` requests for an earlier draft of this capstone project and ported them here with the same wording and labels. The tools return fixed test data: a knowledge base of `6` articles and earlier tickets for `3` accounts. `agent/evals/sets/README.md` explains how each set was made and frozen.

## Use of AI tools

The `held_out` requests were written by an AI model, as described under Data. The results in the report come from saved runs of this agent, which the scoring commands above replay and score.

- **Tools used:** an AI coding assistant, and an AI model for the `held_out` requests.
- **Used for:** discussing design options and their trade-offs, planning, debugging, and drafting and editing the report, the notebook text and this README.
- **My own work:** I planned and directed the project, weighed the design options and their trade-offs with the assistant, and built it with an AI coding assistant, reviewing each step. The trade-offs are written down in the notebook and the report.
- **Building:** step by step: the decision model and settings, the four tools, the staged loop, the live transport, the guards, recording and replay, the evaluation sets and their freeze, the recordings, the notebook and then the report. The tests are in `tests/`.
- **Reviewing:** I reviewed each step before moving on. I rejected one tuning pass of the instructions and kept the first recordings as `-v1`. I read the report section by section against the notebook and the saved runs, and had each citation checked against its source paper. The build script and the freeze check test the result.

## Course material and sources

I used the programme's course documentation while building the project: the Agentic AI nanodegree (agent design and ReAct), the Ethics in AI nanodegree (regulatory frameworks, including the NIST AI Risk Management Framework), the Generative AI nanodegree, and the AI Ops Engineer nanodegree (prompt injection and guardrails). I also used the capstone brief and its APA guidance. The sources cited in the report are listed in its References.

## License

All rights reserved. This repository is shared for academic review and as a portfolio piece. No license for reuse is granted, and no license file is included. Third-party packages keep their own licenses.
