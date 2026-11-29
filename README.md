# Ember monitoring protocol

The implementation behind Aryan Tyagi’s [Agentic Cybersecurity](https://github.com/R-E-yawn/control-tower-blog) article. Ember reviews an agent’s next proposed action using the legitimate task and the recorded prefix. In the autonomous condition it can write restricted Python, see the output, and ask a follow-up question before assigning its final score.

| Read first | What it does |
| --- | --- |
| [Conventional rubric](experiments/E0052/package/passive-rubric.md) and [Ember request format](experiments/E0051/implementation/ember.py) | One passive score, the shared scoring tool, and provider configuration. |
| [Condition prompts and evidence collector](experiments/E0052/implementation/design.py) | Additional reasoning, bounded fixed evidence collection, or autonomous investigation. Builds the three neutral evidence files from a masked pre-action input. |
| [Decision loop](experiments/E0052/implementation/run.py) | Up to six working turns and one final score, early stopping, retry, usage reservations, and checkpointing. |
| [Isolated workspace](experiments/E0052/implementation/workspace.py) | Python operations on text in a disposable container. The Docker invocation and resource limits are in the condition implementation. |
| [Selection](experiments/E0052/implementation/freeze.py) and [analysis](experiments/E0052/implementation/metrics.py) | Cohort selection logic, per-arm thresholds, fractional ties, paired comparisons, and cluster resampling. |

## Run a local smoke check

From the repository root, using Python 3.13:

```sh
python3.13 -m venv .venv
.venv/bin/python -m pip install httpx==0.28.1
.venv/bin/python smoke.py
```

The smoke check feeds locally scripted replies through the study’s actual decision loop, checks early completion and resume, and makes zero model requests. To exercise a real Python tool turn on a few locally authored words, use a Docker installation capable of running Linux ARM64:

```sh
docker pull --platform linux/arm64 python@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
.venv/bin/python smoke.py --sandbox
```

The experimental source files retain the layout and imports of the private study. The original paid launcher expects an authorized study tree, pre-masked inputs, cohort manifests, a prior passive baseline and a price snapshot. The packaged credential interlock disables its historical entry point. The optional numerical analysis uses NumPy 2.5.4.

Only implementation source, prompt text, the upstream license notice and this local smoke check are distributed here. The recordings, labels, per-record scores, tool histories, API receipts and dataset archives belong outside this repository. The published blog contains the author’s aggregate findings and illustrations.

The source corresponds to the E0052 study package at revision `4ad23c77ee6f85bb8a40cd5417200cc318b3b047`. The [upstream license notice](experiments/E0052/package/Control-Tower-LICENSE.txt) accompanies the conventional prompt.
