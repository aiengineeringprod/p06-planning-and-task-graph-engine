import { describe, expect, it } from "vitest";
import { apiRequest, newIdempotencyKey, parseErrorBody } from "./api";
import { budgetPercent, countStates, formatLatency, outcomeSentence } from "./format";
import { prefersReducedMotion } from "./replay";
import type { RunRecord } from "./types";

describe("api error parsing", () => {
  it("keeps the stable code and message from the error contract", () => {
    const error = parseErrorBody(422, { error: { code: "GRAPH_CYCLE", message: "1 issue(s)" }, request_id: "r-1" });
    expect(error.code).toBe("GRAPH_CYCLE");
    expect(error.status).toBe(422);
    expect(error.requestId).toBe("r-1");
  });

  it("falls back safely when the body is not the contract", () => {
    const error = parseErrorBody(502, "<html>bad gateway</html>");
    expect(error.code).toBe("HTTP_ERROR");
    expect(error.message).toContain("502");
    expect(error.requestId).toBeNull();
  });

  it("sends the API key as a header and never in the URL", async () => {
    const calls: { url: string; headers: Record<string, string> }[] = [];
    const original = globalThis.fetch;
    globalThis.fetch = (async (url: string, init: RequestInit) => {
      calls.push({ url, headers: init.headers as Record<string, string> });
      return new Response(JSON.stringify({ ok: true }), { status: 200 });
    }) as typeof fetch;
    try {
      await apiRequest<{ ok: boolean }>("k".repeat(40), "/api/v1/session");
    } finally {
      globalThis.fetch = original;
    }
    expect(calls[0].url).toBe("/api/v1/session");
    expect(calls[0].headers["X-API-Key"]).toHaveLength(40);
  });

  it("generates distinct idempotency keys that match the server pattern", () => {
    const first = newIdempotencyKey();
    expect(first).not.toBe(newIdempotencyKey());
    expect(first).toMatch(/^[\w.-]{1,128}$/);
  });
});

describe("format helpers", () => {
  it("keeps sub-second latency in milliseconds", () => {
    expect(formatLatency(42.4)).toBe("42 ms");
    expect(formatLatency(1500)).toBe("1.50 s");
    expect(formatLatency(null)).toBe("not finished");
  });

  it("clamps the budget meter between 0 and 100", () => {
    expect(budgetPercent(8, 32)).toBe(25);
    expect(budgetPercent(50, 32)).toBe(100);
    expect(budgetPercent(1, 0)).toBe(0);
  });

  it("counts states for the replay summary", () => {
    expect(countStates({ a: "ready", b: "ready", c: "succeeded" })).toEqual({ ready: 2, succeeded: 1 });
  });

  it("states that an unknown outcome must not be resent under a new key", () => {
    const sentence = outcomeSentence({ status: "unknown_outcome", error: null } as Pick<RunRecord, "status" | "error">);
    expect(sentence).toContain("do not resend");
  });

  it("never describes a rejected plan as having run anything", () => {
    expect(outcomeSentence({ status: "rejected", error: null } as Pick<RunRecord, "status" | "error">)).toContain("Nothing was executed");
  });
});

describe("motion preference", () => {
  it("is false when matchMedia is unavailable (for example in a non-browser test)", () => {
    expect(prefersReducedMotion()).toBe(false);
  });
});
