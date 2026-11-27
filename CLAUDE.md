# Aviation Agentic Lab — Project Collaboration Rules

This file contains stable, public-safe rules for people and AI agents working in this repository. It is not a live task board and does not contain private orchestration, account, quota, or application information.

## 1. Sources of truth

- `docs/research-contract.md`: scope, milestones, deliverables, and acceptance.
- `docs/architecture.md`: agent, tools, guardrails, retrieval, and observability design.
- `docs/evaluation.md`: data, experiment protocol, metrics, and evidence rules.
- `docs/decisions.md`: confirmed decisions and their rationale.
- Internal task sequencing, session ownership, resource allocation, and approval state live outside this repository in the maintainer's private planning system. Do not create a second task ledger here.
- Public Issues and pull requests, if enabled later, hold public task discussions and review evidence. Stable conclusions must still be internalized into the relevant repository document.

## 2. Engineering boundaries

- Use pure Python with a documented LLM API integration.
- Do not introduce LangChain or another heavy framework by default. Every dependency must name the problem it solves.
- The initial agent uses a single decision loop and a small set of read-only tools.
- Deterministic guardrails are switchable and independently testable. Guardrail-off/on runs must not silently change the model, prompt, corpus, or retrieval configuration.
- Start with transparent retrieval over the synthetic Markdown corpus. Introduce embeddings or a vector store only after evidence shows why the simpler baseline is insufficient.
- CLI-first. Do not replace agentic architecture, observability, or evaluation work with UI work.
- No production deployment, real maintenance use, proprietary manuals, side-effecting tools, or unsupported safety claims.

## 3. Research and evidence integrity

- Define expected behavior and metrics before full experiment runs.
- Preserve all real outputs, failed runs, negative results, judge disagreements, and configuration changes.
- Do not repeatedly run a stochastic model and retain only a favorable outcome.
- Do not present a single case as statistical evidence or a fault-injection test as a real-model result.
- Distinguish retrieval failure, agent decision failure, generation failure, guardrail failure, dataset ambiguity, and evaluator failure.
- Record observable inputs, tool calls, structured outputs, and system events. Do not record or solicit hidden chain-of-thought.
- Synthetic documents must retain their prominent synthetic-data warnings.

## 4. Testing and review

- Development uses deterministic local fakes by default; real-model calls require explicit task authorization and a hard call budget.
- Implementation includes self-testing and timely fixes.
- Independent review uses a separate, fresh reviewer session and includes both code/document review and independent reruns.
- A merge does not by itself complete a research milestone. Required maintainer runs and understanding checks must also pass.
- User-visible presentation changes require owner visual review before merge, although the initial CLI slice should avoid unnecessary presentation work.

## 5. Git and authorization

- `main` is the shared baseline. Do not commit directly to it, create/delete worktrees or branches, merge, push, or publish unless explicitly authorized.
- New worker sessions begin with a read-only investigation and implementation proposal. Code changes wait for plan approval.
- Commit only named, understood files; never stage the entire workspace indiscriminately.
- Remote creation, public release, push, paid-service registration, external submission, and external video use each require separate owner approval.
- Model, provider, paid-call boundary, concurrency, and failure handling are defined by the current task. Workers must not switch providers, increase budgets, or add paid channels autonomously.

## 6. Documentation and public hygiene

- Public repository documentation uses English as its single canonical language. Do not maintain drifting bilingual copies.
- Keep details in exactly one home and use links elsewhere.
- Record why a decision was made, what alternative was rejected, and when it should be revisited.
- Never include private session personas, internal task codenames, account details, credentials, private application strategy, or personal planning material.
- Never commit `.env`, API keys, tokens, private traces, or unsanitized local artifacts.
- Sanitized experiment evidence belongs in `docs/experiments/`; local caches and credentials remain ignored.

## 7. Documentation maintenance

At each delivery, check whether the actual implementation still matches the architecture and evaluation documents. Update the canonical document rather than leaving new knowledge only in a handoff, chat, or review report. Record recurring engineering lessons here; record task-specific evidence with the relevant experiment or feature documentation.
