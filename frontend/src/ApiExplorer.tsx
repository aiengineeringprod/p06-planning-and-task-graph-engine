import { useEffect, useState } from "react";
import { ArrowRight } from "lucide-react";
import type { ApiOperation } from "./types";

/** Lists every operation from the live OpenAPI document and embeds Swagger UI from the same origin. */
export function operationsFrom(spec: { paths?: Record<string, Record<string, { summary?: string }>> }): ApiOperation[] {
  const operations: ApiOperation[] = [];
  for (const [path, methods] of Object.entries(spec.paths ?? {})) {
    for (const [method, detail] of Object.entries(methods)) {
      operations.push({ path, method: method.toUpperCase(), summary: detail.summary ?? "" });
    }
  }
  return operations;
}

export default function ApiExplorer({ operations, onRefresh, error }: {
  operations: ApiOperation[];
  onRefresh: () => void;
  error: string | null;
}) {
  const [filter, setFilter] = useState("");
  useEffect(() => { onRefresh(); }, [onRefresh]);
  const visible = operations.filter((op) => `${op.method} ${op.path} ${op.summary}`.toLowerCase().includes(filter.toLowerCase()));
  return (
    <section className="fade-in">
      <div className="section-heading">
        <span className="eyebrow">KNOWLEDGE BASE / P06</span>
        <h1>API Explorer</h1>
        <p>Every operation below comes from the running service's OpenAPI document. Swagger UI is embedded under it.</p>
      </div>
      {error && <div className="error-banner" role="alert">{error}</div>}
      <label>
        Filter operations
        <input value={filter} onChange={(event) => setFilter(event.target.value)} placeholder="runs, cancel, tools" />
      </label>
      <div className="api-list" aria-label="API operations">
        {visible.map((op) => (
          <article className="card api-row" key={`${op.method} ${op.path}`}>
            <span className={`http-method ${op.method.toLowerCase()}`}>{op.method}</span>
            <div>
              <code>{op.path}</code>
              <p>{op.summary}</p>
            </div>
            <ArrowRight size={16} />
          </article>
        ))}
        {operations.length === 0 && <p className="muted">Connect to the API to list operations.</p>}
      </div>
      <iframe className="swagger-frame" title="Swagger UI" src="/docs" />
    </section>
  );
}
