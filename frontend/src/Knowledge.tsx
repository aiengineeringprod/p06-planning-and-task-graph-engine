import { ArrowRight, BookOpen, CheckCircle2, Code2, GitBranch, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const sourceModules = [
  "contracts", "config", "graph_model", "graph_validate", "graph_layers", "graph_scheduler", "runtime_context",
  "runtime_executor", "runtime_engine", "runtime_policy", "runtime_scenarios", "planners", "planner_fixture",
  "planner_azure_openai", "store", "main",
] as const;

const moduleCaptions: Record<string, string> = {
  contracts: "Versioned Pydantic contracts: strict fields, hard limit ceilings, the graph-id rules and the error taxonomy.",
  config: "Environment-only settings: keys come from AUTH_KEYS and the planner needs explicit Azure configuration.",
  graph_model: "The adjacency view of a validated proposal. Pure data, deterministic ordering.",
  graph_validate: "Structural checks that run before scheduling: limits, duplicates, dangling ids, cycles and unknown tools.",
  graph_layers: "Kahn-style layering. Each task's layer is one below its deepest parent; cycle members are reported as leftovers.",
  graph_scheduler: "The task state machine. Illegal moves raise, so terminal tasks can never run again.",
  runtime_context: "The per-run state and the timeline: every state change goes through move() and is recorded with a step number.",
  runtime_executor: "One attempt of one task: policy gate, budget, outcome handling, bounded retry and unknown-outcome rules.",
  runtime_engine: "The LangGraph loop (schedule, dispatch, finish) under the run deadline, and the final run status.",
  runtime_policy: "Least-privilege gate. Deny by default; checked again immediately before every attempt.",
  runtime_scenarios: "Replayable fault injection: deterministic outcomes per task and attempt, used by tests and the UI.",
  planners: "Planner dispatch. Every planner returns a proposal; none of them executes anything.",
  planner_fixture: "Deterministic templates, plus two adversarial proposals that the validator must reject.",
  planner_azure_openai: "Azure chat that must return a strict JSON graph. The goal is sent as delimited data.",
  store: "Durable run records, tenant-scoped idempotency and reconciliation of stale running rows to unknown_outcome.",
  main: "FastAPI routes, authentication, idempotent submission, cancellation, metrics and the allowlisted source endpoint.",
};

const STATES = ["pending", "ready", "running", "succeeded"] as const;

export function Architecture() {
  const steps: [string, string, string][] = [
    ["01", "Authenticate", "Credential sets tenant"],
    ["02", "Plan", "Template, fixture or model"],
    ["03", "Validate", "Limits, cycles, tools"],
    ["04", "Schedule", "Ready set, budget, deadline"],
    ["05", "Persist", "Timeline and audit record"],
  ];
  return (
    <div className="architecture" aria-label="Goal flows through authentication, planning, validation, scheduling and persistence">
      {steps.map(([number, title, caption], index) => (
        <div className="arch-pair" key={number}>
          <div className={`arch-node node-${index % 4}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
          {index < steps.length - 1 && <ArrowRight className="flow-arrow" size={18} />}
        </div>
      ))}
    </div>
  );
}

/** Task state machine: a token moves pending -> ready -> running -> succeeded, with CSS animation. */
export function StateMachine() {
  return (
    <figure className="state-machine card" aria-label="Task state machine">
      <svg viewBox="0 0 760 180" role="img" aria-labelledby="state-title">
        <title id="state-title">A task moves from pending to ready to running to succeeded; failures branch to blocked, denied or unknown outcome</title>
        {STATES.map((name, index) => {
          const x = 40 + index * 180;
          return (
            <g key={name}>
              <rect x={x} y={56} width={120} height={48} rx={10} className={`sm-node sm-${name}`} />
              <text x={x + 60} y={85} textAnchor="middle" className="svg-label">{name}</text>
            </g>
          );
        })}
        {[0, 1, 2].map((index) => (
          <path key={index} className="sm-edge" d={`M${160 + index * 180} 80 H${216 + index * 180}`} />
        ))}
        <circle r={7} className="sm-token"><animateMotion dur="4.8s" repeatCount="indefinite" path="M100 80 H640" /></circle>
        <text x={380} y={150} textAnchor="middle" className="svg-caption">blocked, denied, failed and unknown outcome are terminal branches; they never re-enter the ready set</text>
      </svg>
      <figcaption>Only the scheduler moves a task forward. A side-effect timeout ends in unknown_outcome, not in a retry.</figcaption>
    </figure>
  );
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return (
    <section className="fade-in">
      <div className="section-heading">
        <span className="eyebrow">KNOWLEDGE BASE / P06</span>
        <h1>{page}</h1>
        <p>Turn a goal into a checked graph, then run only what the graph allows.</p>
      </div>
      {page === "About this Project" && (
        <>
          <article className="hero knowledge-hero">
            <div>
              <span className="pill">CHAPTER 06 / PLANNING</span>
              <h2>Plan first.<br />Check the graph.<br />Then run it.</h2>
              <p>
                A planner proposes a task graph. The engine rejects cycles, unknown tools and oversized plans, then
                schedules only tasks whose dependencies succeeded, under a deadline and a tool-call budget.
              </p>
            </div>
            <GitBranch size={100} strokeWidth={1} />
          </article>
          <Architecture />
          <StateMachine />
          <div className="knowledge-grid">
            <article className="card"><BookOpen className="teal" /><h2>A plan is a proposal</h2>
              <p>Fixture, supplied and Azure planners all return a proposal. Each is validated the same way before it can run.</p></article>
            <article className="card"><ShieldCheck className="teal" /><h2>Least privilege at the gate</h2>
              <p>The policy gate checks the caller's role against each tool, and again before each attempt. Model text cannot grant a role.</p></article>
            <article className="card"><Layers className="teal" /><h2>Bounded work</h2>
              <p>Retries, parallel width, tool calls and wall-clock time all have hard limits. A run never exceeds them silently.</p></article>
            <article className="card"><CheckCircle2 className="teal" /><h2>Evidence, not summaries</h2>
              <p>Every state change is a timeline step. The DAG in the UI replays that record; it is not a guess about the result.</p></article>
          </div>
        </>
      )}
      {page === "Term Glossary" && (
        <div className="glossary-grid">
          {glossary.map(([term, definition], index) => (
            <article className="card" key={term}>
              <span className="term-number">{String(index + 1).padStart(2, "0")}</span>
              <h2>{term}</h2>
              <p>{definition}</p>
            </article>
          ))}
        </div>
      )}
      {page === "Tools & Frameworks" && (
        <div className="tools-grid">
          {tools.map(([name, description, tag]) => (
            <article className="card tool-card" key={name}>
              <span className="tag">{tag}</span>
              <Layers size={24} className="teal" />
              <h2>{name}</h2>
              <p>{description}</p>
            </article>
          ))}
        </div>
      )}
      {page === "Code Explained" && (
        <>
          <div className="card code-intro">
            <Code2 className="teal" />
            <div>
              <h2>Read the code that is running</h2>
              <p>These are allowlisted backend modules, read from the API. Configuration secrets and environment files are never exposed.</p>
            </div>
          </div>
          <div className="tabs" role="tablist" aria-label="Source modules">
            {sourceModules.map((name) => (
              <button key={name} role="tab" aria-selected={module === name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>
                {name}.py
              </button>
            ))}
          </div>
          <div className="code-caption">{moduleCaptions[module]}</div>
          <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
        </>
      )}
    </section>
  );
}
