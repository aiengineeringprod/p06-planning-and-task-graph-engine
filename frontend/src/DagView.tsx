import { edgeIsLive, edgesOf, NODE_HEIGHT, NODE_WIDTH } from "./graph";
import type { DagLayout, DagNode } from "./graph";
import { label } from "./format";

const STATE_MARK: Record<string, string> = {
  pending: "waiting",
  ready: "ready",
  running: "running",
  succeeded: "done",
  blocked: "blocked",
  denied: "denied",
  failed: "failed",
  unknown_outcome: "unknown",
  cancelled: "cancelled",
};

/** Task graph as inline SVG. Node colour and motion come from the state map; CSS honours reduced motion. */
export default function DagView({ nodes, states, layout, summary }: {
  nodes: DagNode[];
  states: Record<string, string>;
  layout: DagLayout;
  summary: string;
}) {
  const edges = edgesOf(nodes);
  return (
    <div className="dag-frame" data-testid="dag">
      <svg className="dag" viewBox={`0 0 ${layout.width} ${layout.height}`} role="img" aria-label={summary}>
        <defs>
          <marker id="dag-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
            <path d="M0 0 L10 5 L0 10 z" className="dag-arrowhead" />
          </marker>
        </defs>
        {edges.map((edge) => {
          const from = layout.positions[edge.from];
          const to = layout.positions[edge.to];
          if (!from || !to) return null;
          const startX = from.x + NODE_WIDTH;
          const startY = from.y + NODE_HEIGHT / 2;
          const endX = to.x;
          const endY = to.y + NODE_HEIGHT / 2;
          const mid = (startX + endX) / 2;
          const live = edgeIsLive(edge, states);
          return (
            <path
              key={`${edge.from}-${edge.to}`}
              className={`dag-edge ${live ? "live" : ""}`}
              d={`M${startX} ${startY} C${mid} ${startY}, ${mid} ${endY}, ${endX} ${endY}`}
              markerEnd="url(#dag-arrow)"
            />
          );
        })}
        {nodes.map((node) => {
          const point = layout.positions[node.id];
          const state = states[node.id] ?? "pending";
          return (
            <g key={node.id} transform={`translate(${point.x} ${point.y})`} className={`dag-node state-${state}`} data-state={state} data-task={node.id}>
              <title>{`${node.title}: ${label(state)}`}</title>
              <rect width={NODE_WIDTH} height={NODE_HEIGHT} rx={10} />
              <text x={14} y={24} className="dag-title">{node.title.length > 22 ? `${node.title.slice(0, 21)}…` : node.title}</text>
              <text x={14} y={44} className="dag-meta">{`${node.id} · ${STATE_MARK[state] ?? state}`}</text>
              {state === "succeeded" && <circle cx={NODE_WIDTH - 16} cy={16} r={5} className="dag-tick" />}
              {state === "running" && <circle cx={NODE_WIDTH - 16} cy={16} r={5} className="dag-pulse" />}
            </g>
          );
        })}
      </svg>
      <ul className="dag-legend" aria-label="State legend">
        {["ready", "running", "succeeded", "blocked", "failed"].map((name) => (
          <li key={name}><span className={`swatch state-${name}`} />{label(name)}</li>
        ))}
      </ul>
    </div>
  );
}
