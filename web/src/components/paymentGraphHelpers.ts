import Graph from "graphology";
import type { AccountGraphResponse, GraphEdge, GraphNode } from "../api/types";

export const MAX_NODES = 200;
export const CENTER_SIZE = 18;
export const NODE_SIZE = 7;

export interface VisibleGraph {
  nodes: GraphNode[];
  edges: GraphEdge[];
  total: number;
}

/**
 * Keep at most `limit` nodes. The centre account is always kept. The rest are
 * ranked by the total paise on the edges they touch, largest first.
 */
export function selectVisible(
  data: AccountGraphResponse,
  limit: number = MAX_NODES,
): VisibleGraph {
  const total = data.nodes.length;
  const volume = new Map<string, number>();
  for (const e of data.edges) {
    volume.set(e.src, (volume.get(e.src) ?? 0) + e.amount_paise);
    volume.set(e.dst, (volume.get(e.dst) ?? 0) + e.amount_paise);
  }
  const center = data.nodes.filter((n) => n.center);
  const others = data.nodes
    .filter((n) => !n.center)
    .sort((a, b) => (volume.get(b.id) ?? 0) - (volume.get(a.id) ?? 0));
  const nodes = [...center, ...others].slice(0, limit);
  const kept = new Set(nodes.map((n) => n.id));
  const edges = data.edges.filter((e) => kept.has(e.src) && kept.has(e.dst));
  return { nodes, edges, total };
}

/** Green at score 0, red at score 1. */
export function scoreColor(score: number): string {
  const s = Math.min(1, Math.max(0, score));
  const hue = Math.round(120 * (1 - s));
  return `hsl(${hue}, 70%, 45%)`;
}

/** Centre in the middle, the others on rings around it in rank order. */
export function buildGraph(visible: VisibleGraph): Graph {
  const graph = new Graph({ type: "directed", multi: false });
  let ring = 1;
  let slot = 0;
  let capacity = 8;
  for (const node of visible.nodes) {
    let x = 0;
    let y = 0;
    if (!node.center) {
      if (slot >= capacity) {
        ring += 1;
        slot = 0;
        capacity = 8 * ring;
      }
      const angle = (2 * Math.PI * slot) / capacity;
      x = Math.cos(angle) * ring * 10;
      y = Math.sin(angle) * ring * 10;
      slot += 1;
    }
    graph.addNode(node.id, {
      label: node.id,
      x,
      y,
      size: node.center ? CENTER_SIZE : NODE_SIZE,
      color: scoreColor(node.score),
    });
  }
  for (const e of visible.edges) {
    if (e.src === e.dst || graph.hasDirectedEdge(e.src, e.dst)) continue;
    graph.addDirectedEdge(e.src, e.dst, {
      type: "arrow",
      size: 2,
      color: "#868e96",
    });
  }
  return graph;
}
