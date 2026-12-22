import { describe, expect, test } from "vitest";

import graphA010482 from "../api/fixtures/graph_A010482.json";
import type { AccountGraphResponse, GraphEdge, GraphNode } from "../api/types";
import { buildPaymentGraph, MAX_DISPLAY_NODES } from "./graphLayout";

describe("buildPaymentGraph", () => {
  test("builds 110-node A010482 fixture without capping", () => {
    const fixture = graphA010482 as AccountGraphResponse;
    const built = buildPaymentGraph(fixture.nodes, fixture.edges, "A010482");

    expect(built.totalNodes).toBe(110);
    expect(built.shownNodes).toBe(110);
    expect(built.capped).toBe(false);
    expect(built.graph.hasNode("A010482")).toBe(true);
    expect(built.graph.getNodeAttribute("A010482", "center")).toBe(true);
    expect(built.graph.size).toBeGreaterThan(100);
  });

  test("caps graphs over 200 nodes while keeping focus node and largest flows", () => {
    const nodes: GraphNode[] = [
      { id: "A010482", bank: "C", score: 0.97, status: "NEW", center: true },
    ];
    const edges: GraphEdge[] = [];

    for (let i = 1; i <= 249; i++) {
      const id = `A${String(50000 + i).padStart(6, "0")}`;
      nodes.push({ id, bank: "A", score: 0.2, status: "NEW", center: false });
      edges.push({
        src: id,
        dst: "A010482",
        count: 1,
        amount_paise: i * 10000,
        last_ts: "2026-07-04T20:00:00",
      });
    }

    const built = buildPaymentGraph(nodes, edges, "A010482");
    expect(built.totalNodes).toBe(250);
    expect(built.shownNodes).toBe(MAX_DISPLAY_NODES);
    expect(built.capped).toBe(true);
    expect(built.graph.hasNode("A010482")).toBe(true);
    // Highest-amount node (i = 249 -> A050249) must be kept, lowest (i = 1 -> A050001) dropped.
    expect(built.graph.hasNode("A050249")).toBe(true);
    expect(built.graph.hasNode("A050001")).toBe(false);
  });
});
