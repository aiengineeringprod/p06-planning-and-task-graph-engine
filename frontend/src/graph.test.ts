import { describe, expect, it } from "vitest";
import { clampStep, edgeIsLive, edgesOf, layoutDag, NODE_HEIGHT, NODE_WIDTH, previewNodes, stateAt, type DagNode } from "./graph";
import type { TimelineEvent } from "./types";

const diamond: DagNode[] = [
  { id: "root", title: "Root", layer: 0, depends_on: [] },
  { id: "left", title: "Left", layer: 1, depends_on: ["root"] },
  { id: "right", title: "Right", layer: 1, depends_on: ["root"] },
  { id: "join", title: "Join", layer: 2, depends_on: ["left", "right"] },
];

const timeline: TimelineEvent[] = [
  { step: 1, task_id: "root", from_state: "pending", to_state: "ready", note: "" },
  { step: 2, task_id: "root", from_state: "ready", to_state: "running", note: "" },
  { step: 3, task_id: "root", from_state: "running", to_state: "succeeded", note: "" },
  { step: 4, task_id: "left", from_state: "pending", to_state: "ready", note: "" },
  { step: 5, task_id: "right", from_state: "pending", to_state: "ready", note: "" },
];

describe("layoutDag", () => {
  it("places each layer in its own column, left to right", () => {
    const { positions } = layoutDag(diamond);
    expect(positions.root.x).toBeLessThan(positions.left.x);
    expect(positions.left.x).toBe(positions.right.x);
    expect(positions.join.x).toBeGreaterThan(positions.left.x);
  });

  it("centres a shorter column against the tallest one", () => {
    const { positions } = layoutDag(diamond);
    expect(positions.root.y).toBeGreaterThan(positions.left.y);
  });

  it("reports a canvas big enough for the node sizes", () => {
    const layout = layoutDag(diamond);
    expect(layout.width).toBeGreaterThanOrEqual(NODE_WIDTH);
    expect(layout.height).toBeGreaterThanOrEqual(NODE_HEIGHT);
  });
});

describe("edges", () => {
  it("lists one edge per dependency", () => {
    expect(edgesOf(diamond)).toHaveLength(4);
    expect(edgesOf(diamond)).toContainEqual({ from: "left", to: "join" });
  });

  it("is live only when its source succeeded and its target is ready or further", () => {
    const states = { root: "succeeded", left: "ready", right: "pending", join: "pending" };
    expect(edgeIsLive({ from: "root", to: "left" }, states)).toBe(true);
    expect(edgeIsLive({ from: "root", to: "right" }, states)).toBe(false);
    expect(edgeIsLive({ from: "left", to: "join" }, states)).toBe(false);
  });
});

describe("stateAt replay", () => {
  it("starts with every task pending", () => {
    expect(stateAt(diamond, timeline, 0)).toEqual({ root: "pending", left: "pending", right: "pending", join: "pending" });
  });

  it("applies events up to the step, in order", () => {
    expect(stateAt(diamond, timeline, 2).root).toBe("running");
    expect(stateAt(diamond, timeline, 3).root).toBe("succeeded");
    expect(stateAt(diamond, timeline, 4).left).toBe("ready");
    expect(stateAt(diamond, timeline, 4).right).toBe("pending");
  });

  it("never moves a task beyond the last recorded step", () => {
    const final = stateAt(diamond, timeline, 999);
    expect(final.root).toBe("succeeded");
    expect(final.join).toBe("pending");
  });

  it("clamps requested steps to the timeline length", () => {
    expect(clampStep(-3, timeline)).toBe(0);
    expect(clampStep(50, timeline)).toBe(timeline.length);
  });
});

describe("previewNodes", () => {
  it("layers a valid proposal the same way the engine does", () => {
    const nodes = previewNodes([
      { id: "a1", title: "A", tool: "read_inventory", depends_on: [] },
      { id: "b1", title: "B", tool: "draft_summary", depends_on: ["a1"] },
    ]);
    expect(nodes?.map((node) => node.layer)).toEqual([0, 1]);
  });

  it("returns null for a cycle rather than inventing a layout", () => {
    expect(previewNodes([
      { id: "a1", title: "A", tool: "read_inventory", depends_on: ["b1"] },
      { id: "b1", title: "B", tool: "read_inventory", depends_on: ["a1"] },
    ])).toBeNull();
  });
});
