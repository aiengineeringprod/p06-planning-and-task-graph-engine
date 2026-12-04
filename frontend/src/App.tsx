import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, BookOpen, Braces, CircleHelp, Code2, GitBranch, Layers, Play, Pause, RotateCcw, ShieldCheck, SkipForward, Workflow,
} from "lucide-react";
import ApiExplorer, { operationsFrom } from "./ApiExplorer";
import DagView from "./DagView";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import { ApiError, apiRequest, newIdempotencyKey } from "./api";
import { budgetPercent, countStates, formatLatency, label, outcomeSentence } from "./format";
import { clampStep, layoutDag, previewNodes, stateAt, type DagNode } from "./graph";
import { useReplay } from "./replay";
import type {
  ApiOperation, Limits, PlannerInfo, Planner, RunRecord, Scenario, Session, Template, TemplateInfo, ToolInfo,
} from "./types";

const knowledgePages = ["About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary", "API Explorer"];
const workspacePages = ["Plan Lab", "Run History"];
const scenarios: Scenario[] = [
  "none", "transient_failure", "timeout_then_retry", "retries_exhausted", "unknown_outcome",
  "cancel_after_wave", "slow_verification", "cyclic_proposal", "unknown_tool",
];
const defaultLimits: Limits = {
  max_tasks: 12, max_depth: 6, max_attempts: 2, max_parallel: 4, tool_call_budget: 32, deadline_seconds: 10,
};

function Badge({ status }: { status: string }) {
  return <span className={`status status-${status}`}><span />{label(status)}</span>;
}

/** Animated replay of a run's timeline. Reduced motion jumps straight to the final state. */
export function DagReplay({ tasks, timeline, resetKey, title }: {
  tasks: { id: string; title: string; layer: number; depends_on: string[] }[];
  timeline: RunRecord["timeline"];
  resetKey: string;
  title: string;
}) {
  const nodes: DagNode[] = tasks.map((task) => ({ id: task.id, title: task.title, layer: task.layer, depends_on: task.depends_on }));
  const replay = useReplay(timeline.length, resetKey);
  const step = clampStep(replay.step, timeline);
  const states = stateAt(nodes, timeline, step);
  const layout = layoutDag(nodes);
  const counts = countStates(states);
  return (
    <div className="card replay" aria-label={`${title} replay`}>
      <DagView nodes={nodes} states={states} layout={layout} summary={`${title}: step ${step} of ${timeline.length}`} />
      <div className="replay-controls">
        <button className="secondary small" onClick={replay.playing ? replay.pause : replay.play} disabled={step >= timeline.length && !replay.playing}>
          {replay.playing ? <Pause size={14} /> : <Play size={14} />} {replay.playing ? "Pause" : "Play"}
        </button>
        <button className="secondary small" onClick={replay.restart}><RotateCcw size={14} /> Restart</button>
        <button className="secondary small" onClick={replay.finish}><SkipForward size={14} /> Jump to end</button>
        <span className="muted">Step {step} of {timeline.length} · ready {counts.ready ?? 0} · running {counts.running ?? 0} · done {counts.succeeded ?? 0}</span>
      </div>
    </div>
  );
}

export default function App() {
  const [apiKey, setApiKey] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [connectError, setConnectError] = useState<string | null>(null);
  const [page, setPage] = useState("Plan Lab");
  const [module, setModule] = useState("runtime_engine");
  const [source, setSource] = useState("");
  const [templates, setTemplates] = useState<TemplateInfo[]>([]);
  const [tools, setTools] = useState<ToolInfo[]>([]);
  const [planners, setPlanners] = useState<PlannerInfo[]>([]);
  const [runs, setRuns] = useState<RunRecord[]>([]);
  const [selectedRunId, setSelectedRunId] = useState<string | null>(null);
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [operationsError, setOperationsError] = useState<string | null>(null);
  const [goal, setGoal] = useState("Prepare the release checklist for the billing service");
  const [purpose, setPurpose] = useState("Plan a release checklist");
  const [planner, setPlanner] = useState<Planner>("fixture");
  const [template, setTemplate] = useState<Template>("release_checklist");
  const [scenario, setScenario] = useState<Scenario>("none");
  const [limits, setLimits] = useState<Limits>(defaultLimits);
  const [running, setRunning] = useState(false);
  const [current, setCurrent] = useState<RunRecord | null>(null);
  const [rejection, setRejection] = useState<{ code: string; message: string } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refreshRuns = useCallback(async (key = apiKey) => {
    if (!key) return;
    try {
      setRuns(await apiRequest<RunRecord[]>(key, "/api/v1/runs"));
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "Could not load run history.");
    }
  }, [apiKey]);

  const refreshOperations = useCallback(async () => {
    try {
      const spec = await fetch("/openapi.json").then((response) => response.json());
      setOperations(operationsFrom(spec));
      setOperationsError(null);
    } catch {
      setOperationsError("Could not load the OpenAPI document from the API.");
    }
  }, []);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    apiRequest<{ source: string }>(apiKey, `/api/v1/code/${module}`)
      .then((payload) => setSource(payload.source))
      .catch(() => setSource("Could not load this module. Check the API connection."));
  }, [apiKey, module, page, session]);

  async function connect(event: FormEvent) {
    event.preventDefault();
    setConnectError(null);
    try {
      const who = await apiRequest<Session>(apiKey, "/api/v1/session");
      setSession(who);
      const [tplList, toolList, plannerList] = await Promise.all([
        apiRequest<TemplateInfo[]>(apiKey, "/api/v1/templates"),
        apiRequest<ToolInfo[]>(apiKey, "/api/v1/tools"),
        apiRequest<PlannerInfo[]>(apiKey, "/api/v1/planners"),
      ]);
      setTemplates(tplList);
      setTools(toolList);
      setPlanners(plannerList);
      await refreshRuns(apiKey);
    } catch (caught) {
      setSession(null);
      setConnectError(caught instanceof ApiError && caught.status === 401 ? "That API key was not accepted." : "The API is not reachable.");
    }
  }

  async function runPlan() {
    if (!session) return;
    setRunning(true);
    setRejection(null);
    setError(null);
    try {
      const record = await apiRequest<RunRecord>(apiKey, "/api/v1/runs", {
        method: "POST",
        idempotencyKey: newIdempotencyKey(),
        body: {
          tenant_id: session.tenant_id,
          caller_id: session.caller_id,
          purpose,
          goal,
          planner,
          template: planner === "fixture" ? template : null,
          scenario,
          limits,
        },
      });
      setCurrent(record);
      setSelectedRunId(record.id);
      await refreshRuns();
    } catch (caught) {
      if (caught instanceof ApiError && caught.status === 422 && caught.code !== "VALIDATION_FAILED") {
        setRejection({ code: caught.code, message: caught.message });
        setCurrent(null);
        await refreshRuns();
      } else {
        setError(caught instanceof ApiError ? `${caught.code}: ${caught.message}` : "The run could not be started.");
      }
    } finally {
      setRunning(false);
    }
  }

  function setLimit<K extends keyof Limits>(key: K, value: number) {
    setLimits({ ...limits, [key]: value });
  }

  const selectedTemplate = templates.find((item) => item.name === template);
  const previewed = selectedTemplate ? previewNodes(selectedTemplate.proposal.tasks) : null;
  const previewLayout = previewed ? layoutDag(previewed) : null;
  const historyRun = runs.find((run) => run.id === selectedRunId) ?? null;

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><span className="brand-icon"><GitBranch size={20} /></span><div>P06<span>PLANNING ENGINE</span></div></div>
        <div className="project-switch"><span className="project-icon">P06</span><div>Task graph lab<small>Validated plans, bounded runs</small></div></div>
        <nav aria-label="Primary">
          <span className="nav-label">WORKSPACE</span>
          {workspacePages.map((name) => (
            <button key={name} className={`nav-item ${page === name ? "active" : ""}`} aria-current={page === name ? "page" : undefined} onClick={() => setPage(name)}>
              {name === "Plan Lab" ? <Workflow size={15} /> : <Activity size={15} />}{name}{page === name && <span className="nav-indicator" />}
            </button>
          ))}
          <span className="nav-label knowledge-label"><BookOpen size={12} />KNOWLEDGE BASE</span>
          {knowledgePages.map((name) => (
            <button key={name} className={`nav-item sub ${page === name ? "active" : ""}`} aria-current={page === name ? "page" : undefined} onClick={() => setPage(name)}>
              {name === "About this Project" && <ShieldCheck size={14} />}
              {name === "Code Explained" && <Code2 size={14} />}
              {name === "Tools & Frameworks" && <Layers size={14} />}
              {name === "Term Glossary" && <BookOpen size={14} />}
              {name === "API Explorer" && <Braces size={14} />}
              {name}
            </button>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <button className={`nav-item ${page === "Check My Understanding" ? "active" : ""}`} onClick={() => setPage("Check My Understanding")}>
            <CircleHelp size={15} />Check My Understanding
          </button>
          <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} /><div>{session ? "Connected" : "Not connected"}<small>Local fixture mode</small></div></div>
        </div>
      </aside>

      <div className="main-shell">
        <header className="topbar">
          <div><span className="top-label">P06 · PLANNING AND TASK GRAPH ENGINE</span></div>
          <div>{session ? <strong>Connected workspace · {session.tenant_id} · {session.role}</strong> : <strong>Not connected</strong>}</div>
        </header>
        <main>
          {!session && (
            <form className="card connection-card" onSubmit={connect}>
              <div>
                <strong>Connect to the API</strong>
                <p>Paste the local API key from your .env file. It is kept in memory only.</p>
              </div>
              <label style={{ marginLeft: "auto", width: 240 }}>
                API key
                <input type="password" value={apiKey} onChange={(event) => setApiKey(event.target.value)} autoComplete="off" />
              </label>
              <button className="primary" type="submit" disabled={apiKey.length < 8}>Connect</button>
              {connectError && <p role="alert" className="muted">{connectError}</p>}
            </form>
          )}
          {error && <div className="error-banner" role="alert">{error}<button onClick={() => setError(null)} aria-label="Dismiss">×</button></div>}

          {page === "Plan Lab" && (
            <section className="fade-in">
              <div className="section-heading">
                <span className="eyebrow">WORKSPACE</span>
                <h1>Plan Lab</h1>
                <p>Choose a planner and a template, set the limits, and watch the validated graph run. Injected scenarios replay the same faults every time.</p>
              </div>
              <div className="lab-grid">
                <form className="card configuration" onSubmit={(event) => { event.preventDefault(); void runPlan(); }}>
                  <h2>Goal and limits</h2>
                  <p className="muted">Goals are hashed in storage; the text is not retained.</p>
                  <label>Goal<textarea rows={3} value={goal} onChange={(event) => setGoal(event.target.value)} maxLength={500} /></label>
                  <div className="form-grid">
                    <label>Purpose<input value={purpose} onChange={(event) => setPurpose(event.target.value)} maxLength={200} /></label>
                    <label>Planner
                      <select aria-label="Planner" value={planner} onChange={(event) => setPlanner(event.target.value as Planner)}>
                        <option value="fixture">Fixture (offline)</option>
                        <option value="supplied" disabled>Supplied proposal (API only)</option>
                        <option value="azure_openai" disabled={!planners.find((p) => p.name === "azure_openai")?.configured}>Azure OpenAI</option>
                      </select>
                    </label>
                    <label>Template
                      <select aria-label="Template" value={template} onChange={(event) => setTemplate(event.target.value as Template)} disabled={planner !== "fixture"}>
                        {templates.map((item) => <option key={item.name} value={item.name}>{label(item.name)}</option>)}
                      </select>
                    </label>
                    <label>Injected scenario
                      <select aria-label="Injected scenario" value={scenario} onChange={(event) => setScenario(event.target.value as Scenario)}>
                        {scenarios.map((name) => <option key={name} value={name}>{label(name)}</option>)}
                      </select>
                    </label>
                    <label>Max attempts<input type="number" min={1} max={3} value={limits.max_attempts} onChange={(event) => setLimit("max_attempts", Number(event.target.value))} /></label>
                    <label>Max parallel<input type="number" min={1} max={8} value={limits.max_parallel} onChange={(event) => setLimit("max_parallel", Number(event.target.value))} /></label>
                    <label>Tool-call budget<input type="number" min={1} max={64} value={limits.tool_call_budget} onChange={(event) => setLimit("tool_call_budget", Number(event.target.value))} /></label>
                    <label>Deadline (seconds)<input type="number" min={0.5} max={30} step={0.5} value={limits.deadline_seconds} onChange={(event) => setLimit("deadline_seconds", Number(event.target.value))} /></label>
                  </div>
                  <button className="primary send-button" type="submit" disabled={!session || running || goal.trim().length === 0}>
                    {running ? "Running plan…" : "Run plan"}
                  </button>
                </form>

                <div className="lab-side">
                  <div className="card">
                    <h2>Plan preview</h2>
                    <p className="muted">{selectedTemplate?.description ?? "Connect to load the templates."}</p>
                    {previewed && previewLayout && planner === "fixture" && (
                      <DagView nodes={previewed} states={Object.fromEntries(previewed.map((node) => [node.id, "pending"]))} layout={previewLayout} summary="Template preview: every task pending" />
                    )}
                  </div>

                  {rejection && (
                    <div className="card error-card" role="alert">
                      <strong>Plan rejected before anything ran</strong>
                      <p><code>{rejection.code}</code> {rejection.message}</p>
                      <p className="muted">The rejected run is stored in history. No task was executed.</p>
                    </div>
                  )}

                  {current && (
                    <div className="card evidence-panel">
                      <div className="card-heading">
                        <div><span className="eyebrow">RUN</span><h2>{current.id.slice(0, 8)}</h2></div>
                        <Badge status={current.status} />
                      </div>
                      <p className="outcome-sentence">{outcomeSentence(current)}</p>
                      {current.error && <p className="muted"><code>{current.error.code}</code> · {current.error.message}</p>}
                      <div className="mini-metrics">
                        <div><strong>{current.tool_calls} / {current.tool_call_budget}</strong><span>tool calls</span></div>
                        <div><strong>{current.policy_denials}</strong><span>policy denials</span></div>
                        <div><strong>{formatLatency(current.latency_ms)}</strong><span>end-to-end latency</span></div>
                      </div>
                      <div className="budget-bar" aria-label="Tool-call budget used"><span style={{ width: `${budgetPercent(current.tool_calls, current.tool_call_budget)}%` }} /></div>
                      <DagReplay tasks={current.tasks} timeline={current.timeline} resetKey={current.id} title="Run graph" />
                      <table className="taxonomy">
                        <thead><tr><th>Task</th><th>State</th><th>Attempts</th><th>Note</th></tr></thead>
                        <tbody>
                          {current.tasks.map((task) => (
                            <tr key={task.id}>
                              <td>{task.title}<small>{task.id} · {task.tool}</small></td>
                              <td><Badge status={task.state} /></td>
                              <td>{task.attempts.length}</td>
                              <td>{task.error_code ?? (task.output ? "output recorded" : "")}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              </div>
              {tools.length > 0 && (
                <div className="card tool-strip">
                  <h2>Tool registry</h2>
                  <table className="taxonomy">
                    <thead><tr><th>Tool</th><th>Minimum role</th><th>Side effect</th><th>Retry on timeout</th></tr></thead>
                    <tbody>
                      {tools.map((tool) => (
                        <tr key={tool.name}>
                          <td><code>{tool.name}</code><small>{tool.description}</small></td>
                          <td>{tool.min_role}</td>
                          <td>{tool.side_effect}</td>
                          <td>{tool.side_effect === "external" ? "never (unknown outcome)" : "bounded"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          )}

          {page === "Run History" && (
            <section className="fade-in">
              <div className="section-heading">
                <span className="eyebrow">WORKSPACE</span>
                <h1>Run History</h1>
                <p>The latest 50 runs in this tenant. Open one to replay its graph and read the audit trail.</p>
              </div>
              <div className="history-layout">
                <div className="card history-table">
                  <table>
                    <thead><tr><th>Created</th><th>Status</th><th>Planner</th><th>Calls</th><th></th></tr></thead>
                    <tbody>
                      {runs.map((run) => (
                        <tr key={run.id}>
                          <td>{new Date(run.created_at).toLocaleString()}<small>{run.template ?? run.planner} · {label(run.scenario)}</small></td>
                          <td><Badge status={run.status} /></td>
                          <td>{run.planner}</td>
                          <td>{run.tool_calls}</td>
                          <td><button className="text-button" onClick={() => setSelectedRunId(run.id)}>Open</button></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {runs.length === 0 && <p className="muted">No runs yet. Run a plan in Plan Lab.</p>}
                  <button className="secondary small" onClick={() => void refreshRuns()}>Refresh</button>
                </div>
                <div>
                  {historyRun ? (
                    <>
                      <div className="card">
                        <div className="card-heading"><div><span className="eyebrow">RUN {historyRun.id.slice(0, 8)}</span><h2>{historyRun.purpose}</h2></div><Badge status={historyRun.status} /></div>
                        <p className="outcome-sentence">{outcomeSentence(historyRun)}</p>
                        <p className="muted">trace <code>{historyRun.trace_id}</code> · contract p06.v1 · {historyRun.policy_version}</p>
                      </div>
                      <DagReplay tasks={historyRun.tasks} timeline={historyRun.timeline} resetKey={historyRun.id} title="History graph" />
                      <div className="card">
                        <h2>Audit trail</h2>
                        <ul className="evidence-list">
                          {historyRun.audit.map((event, index) => (
                            <li key={`${event.action}-${index}`}><strong>{event.action}</strong><small>{event.actor} · {event.outcome}</small></li>
                          ))}
                        </ul>
                      </div>
                    </>
                  ) : (
                    <div className="card empty"><GitBranch size={36} /><h3>Select a run</h3><p>Its graph replays here with the same states the scheduler recorded.</p></div>
                  )}
                </div>
              </div>
            </section>
          )}

          {knowledgePages.includes(page) && page !== "API Explorer" && (
            <Knowledge page={page} module={module} setModule={setModule} source={source} />
          )}
          {page === "API Explorer" && (
            <ApiExplorer operations={operations} onRefresh={refreshOperations} error={operationsError} />
          )}
          {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
          <footer><span>P06 · local fixture mode · live Azure not verified</span><span>UI 5206</span></footer>
        </main>
      </div>
    </div>
  );
}
