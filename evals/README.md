# Career Copilot Eval Cases

This directory stores static evaluation inputs for regression testing prompts,
schemas, and module behavior. These cases use synthetic resumes and JDs only.

Run:

```bash
career-agent evals --cases evals/cases --out reports/evals
```

The first eval runner does not call live LLM providers. It checks that cases are
well-formed and produces a stable summary for future quality gates.

Current cases cover Agent/RAG, Java backend, computer vision, data engineering,
recommendation/search-ranking directions, and Profile truthfulness boundaries.
Project cases should include quality checks for GitHub evidence URL constraints,
Repository Profiler output, Fit Evaluator output, evidence refs, score/decision
validity, and time-budget usage. Profile rewrite/profile analysis cases should
check that resume wording keeps uncertain facts, metrics, deployment status, and
business outcomes behind explicit user-confirmation boundaries.
