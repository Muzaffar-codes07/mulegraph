import { Box, List, Text } from "@mantine/core";
import type { TraceLink, TraceNode } from "../api/types";
import { rupees } from "../utils/format";

interface TraceSankeyProps {
  nodes: TraceNode[];
  links: TraceLink[];
}

const WIDTH = 880;
const HEIGHT = 420;
const NODE_W = 14;
const GAP = 14;
const LABEL_W = 150;

interface PlacedNode {
  node: TraceNode;
  x: number;
  y: number;
  h: number;
  inY: number;
  outY: number;
}

export interface SankeyLayout {
  placed: Map<string, PlacedNode>;
  drawn: (TraceLink & { path: string; width: number })[];
  /** Links that go back to the same or an earlier hop. A Sankey cannot draw them. */
  backward: TraceLink[];
}

/** Lay nodes out in one column per hop, and drop links that do not go forward. */
export function layoutSankey(nodes: TraceNode[], links: TraceLink[]): SankeyLayout {
  const hopOf = new Map(nodes.map((n) => [n.id, n.hop]));
  const forward: TraceLink[] = [];
  const backward: TraceLink[] = [];
  for (const link of links) {
    const from = hopOf.get(link.source);
    const to = hopOf.get(link.target);
    if (from === undefined || to === undefined) continue;
    (to > from ? forward : backward).push(link);
  }

  const inflow = new Map<string, number>();
  const outflow = new Map<string, number>();
  for (const l of forward) {
    outflow.set(l.source, (outflow.get(l.source) ?? 0) + l.amount_paise);
    inflow.set(l.target, (inflow.get(l.target) ?? 0) + l.amount_paise);
  }
  const size = (id: string) => Math.max(inflow.get(id) ?? 0, outflow.get(id) ?? 0);

  const hops = [...new Set(nodes.map((n) => n.hop))].sort((a, b) => a - b);
  const usableW = WIDTH - LABEL_W - NODE_W;
  const colX = (hop: number) =>
    hops.length <= 1 ? 0 : (hops.indexOf(hop) / (hops.length - 1)) * usableW;

  // One scale for every column, so the tallest column fills the height.
  let scale = Infinity;
  for (const hop of hops) {
    const col = nodes.filter((n) => n.hop === hop);
    const total = col.reduce((sum, n) => sum + size(n.id), 0);
    const room = HEIGHT - GAP * (col.length - 1);
    if (total > 0) scale = Math.min(scale, room / total);
  }
  if (!Number.isFinite(scale)) scale = 0;

  const placed = new Map<string, PlacedNode>();
  for (const hop of hops) {
    const col = nodes.filter((n) => n.hop === hop);
    let y = 0;
    for (const node of col) {
      const h = Math.max(size(node.id) * scale, 2);
      placed.set(node.id, { node, x: colX(hop), y, h, inY: y, outY: y });
      y += h + GAP;
    }
  }

  const drawn: SankeyLayout["drawn"] = [];
  for (const link of forward) {
    const a = placed.get(link.source);
    const b = placed.get(link.target);
    if (!a || !b) continue;
    const width = Math.max(link.amount_paise * scale, 1);
    const y0 = a.outY + width / 2;
    const y1 = b.inY + width / 2;
    a.outY += width;
    b.inY += width;
    const x0 = a.x + NODE_W;
    const x1 = b.x;
    const mid = (x0 + x1) / 2;
    drawn.push({ ...link, width, path: `M${x0},${y0} C${mid},${y0} ${mid},${y1} ${x1},${y1}` });
  }
  return { placed, drawn, backward };
}

const labelOf = (nodes: TraceNode[], id: string) => nodes.find((n) => n.id === id)?.label ?? id;

export function TraceSankey({ nodes, links }: TraceSankeyProps) {
  const layout = layoutSankey(nodes, links);
  return (
    <Box>
      <svg
        role="img"
        aria-label="Where the stolen money went"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        width="100%"
        style={{ maxWidth: WIDTH }}
      >
        <g fill="none" stroke="#fa5252" strokeOpacity={0.35}>
          {layout.drawn.map((l) => (
            <path
              key={`${l.source}-${l.target}`}
              data-testid="sankey-link"
              d={l.path}
              strokeWidth={l.width}
            >
              <title>
                {labelOf(nodes, l.source)} to {labelOf(nodes, l.target)}: {rupees(l.amount_paise)}
              </title>
            </path>
          ))}
        </g>
        {[...layout.placed.values()].map((p) => (
          <g key={p.node.id} data-testid="sankey-node">
            <rect x={p.x} y={p.y} width={NODE_W} height={p.h} fill="#495057" />
            <text
              x={p.x + NODE_W + 4}
              y={p.y + Math.min(p.h / 2 + 4, 14)}
              fontSize={11}
              fill="#212529"
            >
              {p.node.label}
            </text>
          </g>
        ))}
      </svg>
      {layout.backward.length > 0 && (
        <Box data-testid="sankey-backward" mt="xs">
          <Text size="sm" fw={600}>
            Money returned to an earlier account
          </Text>
          <Text size="xs" c="dimmed">
            A Sankey cannot draw loops, so these payments are listed here and left out of the
            diagram.
          </Text>
          <List size="sm">
            {layout.backward.map((l) => (
              <List.Item key={`${l.source}-${l.target}`}>
                {labelOf(nodes, l.source)} to {labelOf(nodes, l.target)}: {rupees(l.amount_paise)}
              </List.Item>
            ))}
          </List>
        </Box>
      )}
    </Box>
  );
}
