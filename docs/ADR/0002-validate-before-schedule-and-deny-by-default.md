# ADR 0002: Validate every proposal before scheduling; deny tools by default

Status: accepted (2026-12-03)

## Context

Planners, including a language model, produce task graphs. Those graphs can contain cycles, dangling
dependencies, unknown tools, oversized plans or identity claims. A model can also be steered by text in the
goal. The engine must not let any of that change what runs or who it runs as.

## Decision

1. **Every proposal is validated before any task is scheduled**, whichever planner produced it. Validation
   is structural and deterministic (`graph/validate.py`): limits, duplicate ids, dangling ids, cycles and
   registered tools. A failure is a stable error code (422), and the rejected run is stored.
2. **Proposal models forbid extra fields** (`extra="forbid"`), so tenant, caller or role claims in model output
   are rejected instead of ignored.
3. **Tools are denied by default.** A tool is runnable only if it is in the registry, and its minimum role is
   checked at the policy gate immediately before each attempt, not only at submission.
4. **Identity comes from the credential.** The body must repeat tenant and caller, and a mismatch is 403.
5. **Text is data.** Goals are hashed in storage, and titles are display text. Neither grants authority.

## Alternatives considered

- **Trust the planner and check at execution only.** Bad graphs would then fail halfway through, after side
  effects. Validation up front means refusal costs nothing.
- **Let the model choose the role.** Rejected outright; a model's output is not an authorization decision.
- **Allow unknown tools and rely on the model to pick known ones.** Rejected; deny by default is the only
  position that survives an unexpected tool name.
- **Silently truncate oversized plans.** Rejected; it would change the meaning of the plan without telling anyone.

## Consequences

- The fixture planner includes two deliberately broken proposals (`cyclic_proposal`, `unknown_tool`), so the
  rejection path is exercised end to end, not only in unit tests.
- Adding a tool means adding a file under `app/tools/` and registering it. Nothing else needs to change for the
  validator to accept it, and nothing is runnable until it is registered.
- The policy gate and the validator both check tool names. That duplication is intentional: validation is
  for early, clear feedback; the gate is the enforcement point.
- Residual risk: a valid graph of permitted tools can still be the wrong plan. Human review of plans for
  high-risk templates is an operator control, not something the engine can enforce.
