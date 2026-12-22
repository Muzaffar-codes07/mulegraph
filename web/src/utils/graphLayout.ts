import { DirectedGraph } from "graphology";
import forceAtlas2 from "graphology-layout-forceatlas2";

import type { BankId, CaseStatus, GraphEdge, GraphNode } from "../api/types";

export const MAX_DISPLAY_NODES = 200;

export interface GraphNodeAttrs {
  x: number;
  y: number;
  size: number;
  color: string;
  label: string;
  bank: BankId;
  score: number;
  status: CaseStatus;
  center: boolean;
  incidentAmountPaise: number;
}

export interface GraphEdgeAttrs {
  size: number;
  color: string;
  amount_paise: number;
  count: number;
  last_ts: string;
}

export interface BuiltPaymentGraph {
  graph: DirectedGraph<GraphNodeAttrs, GraphEdgeAttrs>;
  totalNodes: number;
  shownNodes: number;
  totalEdges: number;
  shownEdges: number;
  capped: boolean;
}

function nodeColor(node: GraphNode): string {
  if (node.center) return "#364fc7";
  if (node.id.startsWith("CASH_")) return "#343a40";
  if (node.status === "FROZEN") return "#c92a2a";
  if (node.score >= 0.85) return "#f03e3e";
  if (node.score >= 0.65) return "#f76707";
  if (node.score >= 0.4) return "#f59f00";
  return "#868e96";
}

function formatNodeLabel(node: GraphNode): string {
  if (node.id.startsWith("CASH_")) {
    return `${node.id} · Cash-out`;
  }
  return `${node.id} (Bank ${node.bank})`;
}

/**
 * Builds a positioned directed Graphology graph capped at `maxNodes` (largest incident
 * flow amounts kept first, with the focus node always preserved).
 */
export function buildPaymentGraph(
  nodes: GraphNode[],
  edges: GraphEdge[],
  focusId: string,
  maxNodes = MAX_DISPLAY_NODES,
): BuiltPaymentGraph {
  const incidentAmount = new Map<string, number>();
  for (const edge of edges) {
    incidentAmount.set(edge.src, (incidentAmount.get(edge.src) ?? 0) + edge.amount_paise);
    incidentAmount.set(edge.dst, (incidentAmount.get(edge.dst) ?? 0) + edge.amount_paise);
  }

  const centerNode = nodes.find((n) => n.id === focusId || n.center);
  const otherNodes = nodes.filter((n) => n.id !== centerNode?.id);
  otherNodes.sort((a, b) => {
    const amtDiff = (incidentAmount.get(b.id) ?? 0) - (incidentAmount.get(a.id) ?? 0);
    if (amtDiff !== 0) return amtDiff;
    if (b.score !== a.score) return b.score - a.score;
    return a.id.localeCompare(b.id);
  });

  const keptNodes: GraphNode[] = [];
  if (centerNode) {
    keptNodes.push(centerNode);
  }
  const remainingSlots = Math.max(0, maxNodes - keptNodes.length);
  keptNodes.push(...otherNodes.slice(0, remainingSlots));

  const keptIds = new Set(keptNodes.map((n) => n.id));
  const keptEdges = edges.filter((e) => keptIds.has(e.src) && keptIds.has(e.dst) && e.src !== e.dst);

  // Determine 1-hop incoming / outgoing orientation relative to focus node for readable initial layout.
  const hop1In = new Set<string>();
  const hop1Out = new Set<string>();
  const anchorForHop2 = new Map<string, string>();
  const focusKey = centerNode?.id ?? focusId;

  for (const edge of keptEdges) {
    if (edge.dst === focusKey) hop1In.add(edge.src);
    if (edge.src === focusKey) hop1Out.add(edge.dst);
  }
  for (const edge of keptEdges) {
    if (edge.src !== focusKey && edge.dst !== focusKey) {
      if (hop1In.has(edge.dst) && !hop1In.has(edge.src) && !hop1Out.has(edge.src)) {
        anchorForHop2.set(edge.src, edge.dst);
      } else if (hop1Out.has(edge.src) && !hop1In.has(edge.dst) && !hop1Out.has(edge.dst)) {
        anchorForHop2.set(edge.dst, edge.src);
      }
    }
  }

  const graph = new DirectedGraph<GraphNodeAttrs, GraphEdgeAttrs>();
  const scoreById = new Map(keptNodes.map((n) => [n.id, n.score]));

  const hop1InList = keptNodes.filter((n) => hop1In.has(n.id));
  const hop1OutList = keptNodes.filter((n) => hop1Out.has(n.id) && !hop1In.has(n.id));
  const otherList = keptNodes.filter(
    (n) => n.id !== focusKey && !hop1In.has(n.id) && !hop1Out.has(n.id),
  );

  const coords = new Map<string, { x: number; y: number }>();
  if (centerNode) {
    coords.set(centerNode.id, { x: 0, y: 0 });
  }

  hop1InList.forEach((node, idx) => {
    const spread = hop1InList.length <= 1 ? 0 : idx / (hop1InList.length - 1) - 0.5;
    const angle = Math.PI + spread * Math.PI * 0.85;
    coords.set(node.id, { x: Math.cos(angle) * 3.5, y: Math.sin(angle) * 3.5 });
  });

  hop1OutList.forEach((node, idx) => {
    const spread = hop1OutList.length <= 1 ? 0 : idx / (hop1OutList.length - 1) - 0.5;
    const angle = spread * Math.PI * 0.85;
    coords.set(node.id, { x: Math.cos(angle) * 3.5, y: Math.sin(angle) * 3.5 });
  });

  otherList.forEach((node, idx) => {
    const anchor = anchorForHop2.get(node.id);
    const anchorPos = anchor ? coords.get(anchor) : undefined;
    if (anchorPos) {
      const baseAngle = Math.atan2(anchorPos.y, anchorPos.x);
      const jitter = ((idx % 7) - 3) * 0.22;
      const radius = 6.5 + (idx % 3) * 0.9;
      coords.set(node.id, {
        x: Math.cos(baseAngle + jitter) * radius,
        y: Math.sin(baseAngle + jitter) * radius,
      });
    } else {
      const angle = (idx / Math.max(1, otherList.length)) * Math.PI * 2;
      coords.set(node.id, { x: Math.cos(angle) * 7.2, y: Math.sin(angle) * 7.2 });
    }
  });

  for (const node of keptNodes) {
    const pos = coords.get(node.id) ?? { x: 0, y: 0 };
    const amt = incidentAmount.get(node.id) ?? 0;
    const logScaled = Math.log10(Math.max(100, amt / 100));
    const size = node.center ? 16 : Math.min(13, Math.max(6, 4 + logScaled * 1.4));

    graph.addNode(node.id, {
      x: pos.x,
      y: pos.y,
      size,
      color: nodeColor(node),
      label: formatNodeLabel(node),
      bank: node.bank,
      score: node.score,
      status: node.status,
      center: node.center || node.id === focusId,
      incidentAmountPaise: amt,
    });
  }

  for (const edge of keptEdges) {
    const srcScore = scoreById.get(edge.src) ?? 0;
    const dstScore = scoreById.get(edge.dst) ?? 0;
    const highRisk = Math.max(srcScore, dstScore) >= 0.7;
    const width = Math.min(4.5, Math.max(1.2, Math.log10(Math.max(100, edge.amount_paise / 100)) * 0.7));

    if (graph.hasDirectedEdge(edge.src, edge.dst)) {
      const existingKey = graph.directedEdge(edge.src, edge.dst)!;
      const prevAmt = graph.getEdgeAttribute(existingKey, "amount_paise");
      const prevCount = graph.getEdgeAttribute(existingKey, "count");
      graph.setEdgeAttribute(existingKey, "amount_paise", prevAmt + edge.amount_paise);
      graph.setEdgeAttribute(existingKey, "count", prevCount + edge.count);
      continue;
    }

    graph.addDirectedEdge(edge.src, edge.dst, {
      size: width,
      color: highRisk ? "#ff8787" : "#ced4da",
      amount_paise: edge.amount_paise,
      count: edge.count,
      last_ts: edge.last_ts,
    });
  }

  if (graph.order > 2 && graph.size > 0) {
    forceAtlas2.assign(graph, {
      iterations: 35,
      settings: {
        gravity: 0.9,
        scalingRatio: 3.5,
        slowDown: 2,
        barnesHutOptimize: graph.order > 80,
      },
    });
  }

  return {
    graph,
    totalNodes: nodes.length,
    shownNodes: graph.order,
    totalEdges: edges.length,
    shownEdges: graph.size,
    capped: nodes.length > maxNodes,
  };
}
