<h1 align="center">Razavi-Bench</h1>

<p align="center">
  <strong>Tracking AI Progress in Analog Circuit Reasoning</strong>
</p>

<p align="center">
  <a href="https://razavi-bench.tokenzhang.com"><img src="https://img.shields.io/badge/Website-Leaderboard-0c9f6e?style=flat-square&logo=googlechrome&logoColor=white" alt="Website & Leaderboard"></a>
  <a href="https://arxiv.org/abs/2611.20935"><img src="https://img.shields.io/badge/arXiv-2611.20935-b31b1b?style=flat-square&logo=arxiv&logoColor=white" alt="arXiv:2611.20935"></a>
  <a href="https://huggingface.co/datasets/Arcadia-2026/razavi-bench"><img src="https://img.shields.io/badge/Dataset-Hugging%20Face-ffd21e?style=flat-square&logo=huggingface&logoColor=000" alt="Hugging Face Dataset"></a>
</p>

<p align="center">
  <a href="https://github.com/Arcadia-1/razavi-bench/stargazers"><img src="https://img.shields.io/github/stars/Arcadia-1/razavi-bench?style=flat-square&logo=github&color=0f172a" alt="GitHub Stars"></a>
  <a href="https://github.com/Arcadia-1/razavi-bench/network/members"><img src="https://img.shields.io/github/forks/Arcadia-1/razavi-bench?style=flat-square&logo=github&color=475569" alt="GitHub Forks"></a>
  <a href="https://github.com/Arcadia-1/razavi-bench/commits/main"><img src="https://img.shields.io/github/last-commit/Arcadia-1/razavi-bench?style=flat-square&color=0c9f6e" alt="Last Commit"></a>
  <a href="https://razavi-bench.tokenzhang.com/#tasks"><img src="https://img.shields.io/badge/Tasks-50%20Multimodal-2563eb?style=flat-square" alt="50 Multimodal Tasks"></a>
  <a href="https://razavi-bench.tokenzhang.com/#leaderboard"><img src="https://img.shields.io/badge/Status-Complete%20(100%20Models)-0c9f6e?style=flat-square" alt="Status: Complete (100 Models)"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Code%20License-Apache%202.0-64748b?style=flat-square" alt="Code License: Apache-2.0"></a>
</p>

---

> [!NOTE]
> **Complete at 100 Models (December 2026):** Across 100 models over 2.5 years, Razavi-Bench has witnessed remarkable progress in analog circuit reasoning, rising from GPT-4o (29.2%, May 2024) to Claude Opus 5.6 (100.0%, Dec 2026). With 100 models evaluated and a perfect score reached, the leaderboard is now complete, and the evaluation pipeline remains open for self-evaluation.

**Razavi-Bench** is an expert-curated benchmark for analog-design reasoning: 50 multimodal questions from Behzad Razavi's *Analog Design Experiments With AI* (Part 1: 30 questions, Part 2: 20), each with a circuit figure where needed and a curated golden answer under [`tasks/`](tasks/). The interactive leaderboard, every model answer, and the judge's scores are published on the [website](https://razavi-bench.tokenzhang.com), and the full methodology and analysis are in our [arXiv paper](https://arxiv.org/abs/2611.20935).

<p align="center">
  <img src="docs/assets/direct_qa_score_vs_release_date.png" alt="Razavi-Bench score vs. model release date" width="900">
</p>

To evaluate a model yourself, see [`tools/README.md`](tools/README.md): one OpenRouter key runs all 50 tasks, grades them with GPT-6 Luna at maximum reasoning effort, and builds the website data.

## Evaluation Protocol

Each answer comes from a single request holding one user message and no system prompt. The message contains two parts:

1. The task's `prompt` text in [`data/tasks.jsonl`](data/tasks.jsonl) — the `## Question` section of `tasks/<task>/instruction.md` and nothing else (no title, headings, figure numbers, or subfigure labels).
2. The task's figure (`figures`) as a PNG image after the text. 46 tasks have one figure and 4 have none; each figure shows only the portion of the circuit the question asks about.

The leaderboard evaluates every model at its highest reasoning effort, with `max_tokens` set to the model's output limit. An answer cut off at that limit is re-run; one cut off on every attempt is graded as returned. Every task is answered across three independent trials (150 answers total) with no tools, web access, reference answers, or prior feedback. GPT-6 Luna at maximum reasoning effort grades each answer on a 0–4 scale against the task's `golden_solution` and [`evaluation_rubric.md`](evaluation_rubric.md).

[`tools/direct_qa_openrouter.py`](tools/direct_qa_openrouter.py) sends these exact requests. The question-only rerun artifacts are in [`experiments/2026-11-09-question-only-rerun`](experiments/2026-11-09-question-only-rerun).

### `data/tasks.jsonl`

| Field | Content |
| --- | --- |
| `task_slug`, `part`, `question_number`, `task_path` | Task identity and folder |
| `prompt` | Exact text sent to the model |
| `figures` | Images sent after the text, in order |
| `instruction` | Full `instruction.md`, for reference (not sent) |
| `golden_solution` | Reference answer the judge grades against (never sent) |

[`tools/export_tasks.py`](tools/export_tasks.py) rebuilds `data/tasks.jsonl` from `tasks/` and refuses any prompt that names its task or cites a figure number.

## Citation

If you use Razavi-Bench in your research, please cite our paper:

```bibtex
@misc{zhang2026razavibench,
  title         = {Razavi-Bench: Tracking AI Progress in Analog Circuit Reasoning},
  author        = {Zhishuai Zhang and Oscar Toomey and Taekwang Jang},
  year          = {2026},
  eprint        = {2611.20935},
  archivePrefix = {arXiv},
  url           = {https://arxiv.org/abs/2611.20935}
}
```

## License

Software code is licensed under Apache-2.0. Benchmark materials (questions, figures, golden solutions, rubrics, model outputs, and scores) adapt Behzad Razavi's articles with his permission and are available for viewing, citation, non-commercial research, and local evaluation only; they may not be redistributed, used for training, or incorporated into other benchmarks or datasets without prior written permission. See [`LICENSE`](LICENSE) for the full terms.

## References

- B. Razavi, "Analog Design Experiments With AI—Part 1 [The Analog Mind]," in *IEEE Solid-State Circuits Magazine*, vol. 17, no. 4, pp. 11–15, Fall 2025.
- B. Razavi, "Analog Design Experiments With AI—Part 2 [The Analog Mind]," in *IEEE Solid-State Circuits Magazine*, vol. 18, no. 2, pp. 8–13, Spring 2026.
