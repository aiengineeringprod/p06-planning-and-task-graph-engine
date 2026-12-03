/** Pure DAG helpers: layout, edges and replay state. No React, so every rule is unit-tested. */
import type { TimelineEvent } from "./types";

export interface DagNode {
  id: string;
  title: string;
  layer: number;
  depends_on: string[];
}

export interface Point {
  x: number;
  y: number;
}

export interface DagLayout {
  positions: Record<string, Point>;
  width: number;
  height: number;
}

export const NODE_WIDTH = 176;
export const NODE_HEIGHT = 62;
const COLUMN_GAP = 232;
const ROW_GAP = 92;
const PADDING = 28;

/** Columns are layers; rows inside a column keep the proposal order, centred vertically. */
export function layoutDag(nodes: DagNode[]): DagLayout {
  const columns = new Map<number, DagNode[]>();
  for (const node of nodes) {
    const column = columns.get(node.layer) ?? [];
    column.push(node);
    columns.set(node.layer, column);
  }
  const tallest = Math.max(1, ...Array.from(columns.values(), (column) => column.length));
  const positions: Record<string, Point> = {};
  for (const [layer, column] of columns) {
    const offset = ((tallest - column.length) * ROW_GAP) / 2;
    column.forEach((node, row) => {
      positions[node.id] = { x: PADDING + layer * COLUMN_GAP, y: PADDING + offset + row * ROW_GAP };
    });
  }
  const layers = columns.size;
  return {
    positions,
    width: PADDING * 2 + Math.max(1, layers - 1) * COLUMN_GAP + NODE_WIDTH,
    height: PADDING * 2 + (tallest - 1) * ROW_GAP + NODE_HEIGHT,
  };
}

export interface Edge {
  from: string;
  to: string;
}

export function edgesOf(nodes: DagNode[]): Edge[] {
  return nodes.flatMap((node) => node.depends_on.map((from) => ({ from, to: node.id })));
}

/** The state of every task after the first `step` timeline events. Unseen tasks stay pending. */
export function stateAt(nodes: DagNode[], timeline: TimelineEvent[], step: number): Record<string, string> {
  const states: Record<string, string> = Object.fromEntries(nodes.map((node) => [node.id, "pending"]));
  for (const event of timeline) {
    if (event.step > step) break;
    if (event.task_id) states[event.task_id] = event.to_state;
  }
  return states;
}

export function clampStep(step: number, timeline: TimelineEvent[]): number {
  return Math.max(0, Math.min(step, timeline.length));
}

/** Edge is "live" when its source has finished and its target is ready, running or done. */
export function edgeIsLive(edge: Edge, states: Record<string, string>): boolean {
  const target = states[edge.to];
  return states[edge.from] === "succeeded" && ["ready", "running", "succeeded"].includes(target ?? "");
}

export interface ProposedTask {
  id: string;
  title: string;
  tool: string;
  depends_on: string[];
}

/** Layers for an unrun proposal (template preview). Returns null when a cycle prevents layering. */
export function previewNodes(tasks: ProposedTask[]): DagNode[] | null {
  const layer: Record<string, number> = {};
  let progressed = true;
  while (progressed) {
    progressed = false;
    for (const task of tasks) {
      if (layer[task.id] !== undefined) continue;
      if (task.depends_on.every((dep) => layer[dep] !== undefined)) {
        layer[task.id] = task.depends_on.length === 0 ? 0 : 1 + Math.max(...task.depends_on.map((dep) => layer[dep]));
        progressed = true;
      }
    }
  }
  if (Object.keys(layer).length !== tasks.length) return null;
  return tasks.map((task) => ({ id: task.id, title: task.title, layer: layer[task.id], depends_on: task.depends_on }));
}
