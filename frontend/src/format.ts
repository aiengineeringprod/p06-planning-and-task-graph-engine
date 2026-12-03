import type { RunRecord, RunStatus, TaskState } from "./types";

/** Human-readable latency. Sub-second values stay in milliseconds for the teaching view. */
export function formatLatency(milliseconds: number | null): string {
  if (milliseconds === null || Number.isNaN(milliseconds)) return "not finished";
  if (milliseconds < 1000) return `${Math.round(milliseconds)} ms`;
  return `${(milliseconds / 1000).toFixed(2)} s`;
}

export function label(value: string): string {
  return value.replaceAll("_", " ");
}

export const TASK_STATE_ORDER: TaskState[] = [
  "pending",
  "ready",
  "running",
  "succeeded",
  "blocked",
  "denied",
  "failed",
  "unknown_outcome",
  "cancelled",
];

/** The sentence under a run status: what a caller may safely conclude. */
export function outcomeSentence(run: Pick<RunRecord, "status" | "error">): string {
  const status: RunStatus = run.status;
  switch (status) {
    case "succeeded":
      return "Every task succeeded inside its limits. Each attempt is recorded in the timeline.";
    case "unknown_outcome":
      return "A side-effecting task has an unknown outcome. Reconcile with the target system; do not resend under a new key.";
    case "deadline_exceeded":
      return "The run deadline was reached. Unsettled tasks were stopped, not assumed to have succeeded.";
    case "cancelled":
      return "The run was cancelled at a scheduling point. Tasks that had not started were cancelled.";
    case "rejected":
      return "The proposed graph was refused before anything ran. Nothing was executed.";
    case "running":
      return "Still running under its deadline.";
    default:
      return run.error ? `Stopped: ${run.error.code}. Dependants were blocked, not run.` : "Stopped before every task succeeded.";
  }
}

export function countStates(states: Record<string, string>): Record<string, number> {
  const counts: Record<string, number> = {};
  for (const state of Object.values(states)) counts[state] = (counts[state] ?? 0) + 1;
  return counts;
}

export function budgetPercent(used: number, budget: number): number {
  if (budget <= 0) return 0;
  return Math.min(100, Math.max(0, Math.round((used / budget) * 100)));
}
