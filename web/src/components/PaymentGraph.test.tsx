import { MantineProvider } from "@mantine/core";
import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import fixture from "../api/fixtures/account_graph.json";
import type { AccountGraphResponse, GraphEdge, GraphNode } from "../api/types";
import { PaymentGraph } from "./PaymentGraph";
import {
  EDGE_STYLE,
  MAX_NODES,
  buildGraph,
  scoreColor,
  selectVisible,
} from "./paymentGraphHelpers";

function bigGraph(n: number): AccountGraphResponse {
  const nodes: GraphNode[] = [];
  const edges: GraphEdge[] = [];
  for (let i = 0; i < n; i++) {
    nodes.push({ id: `N${i}`, bank: "A", score: (i % 10) / 10, status: "NEW", center: i === 0 });
    if (i > 0) {
      edges.push({
        src: "N0",
        dst: `N${i}`,
        count: 1,
        amount_paise: i * 100,
        last_ts: "2026-07-04T10:00:00",
      });
    }
  }
  return { nodes, edges };
}

test("keeps at most 200 nodes, the centre first, then the largest amounts", () => {
  const v = selectVisible(bigGraph(350));
  expect(MAX_NODES).toBe(200);
  expect(v.nodes).toHaveLength(200);
  expect(v.total).toBe(350);
  expect(v.nodes[0]?.center).toBe(true);
  expect(v.nodes.map((n) => n.id)).toContain("N349");
  expect(v.nodes.map((n) => n.id)).not.toContain("N1");
  const ids = new Set(v.nodes.map((n) => n.id));
  expect(v.edges.every((e) => ids.has(e.src) && ids.has(e.dst))).toBe(true);
});

test("shows the 100-node mock graph in full, with a larger centre and direction", () => {
  const data = fixture as AccountGraphResponse;
  const v = selectVisible(data);
  expect(v.nodes).toHaveLength(data.nodes.length);
  const g = buildGraph(v);
  const centre = data.nodes.find((n) => n.center)!;
  const other = data.nodes.find((n) => !n.center)!;
  expect(g.getNodeAttribute(centre.id, "size")).toBeGreaterThan(g.getNodeAttribute(other.id, "size"));
  expect(g.type).toBe("directed");
  const first = data.edges[0]!;
  expect(g.hasDirectedEdge(first.src, first.dst)).toBe(true); // payer -> receiver
  expect(g.hasDirectedEdge(first.dst, first.src)).toBe(false);
  expect(EDGE_STYLE.head).toBe("arrow");
});

test("node colours are hex, because Sigma draws hsl() as black", () => {
  expect(scoreColor(0)).toBe("#2f9e44");
  expect(scoreColor(1)).toBe("#e03131");
  for (const s of [0, 0.25, 0.5, 0.97, 1, -1, 2, Number.NaN]) {
    expect(scoreColor(s)).toMatch(/^#[0-9a-f]{6}$/);
  }
  const g = buildGraph(selectVisible(fixture as AccountGraphResponse));
  g.forEachNode((_, attrs) => expect(attrs.color).toMatch(/^#[0-9a-f]{6}$/));
});

test("the caption says showing 200 of N", () => {
  render(
    <MantineProvider>
      <PaymentGraph data={bigGraph(350)} />
    </MantineProvider>,
  );
  expect(screen.getByText("showing 200 of 350")).toBeTruthy();
});
