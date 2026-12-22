import { useEffect, useMemo, useRef, useState } from "react";
import { ActionIcon, Badge, Box, Card, Group, Paper, Stack, Text, Tooltip } from "@mantine/core";
import { IconFocusCentered, IconZoomIn, IconZoomOut } from "@tabler/icons-react";
import Sigma, { DEFAULT_STYLES } from "sigma";

import type { GraphEdge, GraphNode } from "../api/types";
import {
  buildPaymentGraph,
  type GraphEdgeAttrs,
  type GraphNodeAttrs,
  MAX_DISPLAY_NODES,
} from "../utils/graphLayout";
import { formatBank, formatScore, rupees } from "../utils/format";

export interface PaymentGraphProps {
  nodes: GraphNode[];
  edges: GraphEdge[];
  focusId: string;
  onSelect: (accountId: string) => void;
}

interface HoveredNodeInfo {
  id: string;
  attrs: GraphNodeAttrs;
}

const LEGEND_ITEMS = [
  { color: "#364fc7", label: "Focus account" },
  { color: "#f03e3e", label: "High risk (≥ 0.85)" },
  { color: "#f76707", label: "Medium risk (0.65–0.84)" },
  { color: "#868e96", label: "Low risk" },
  { color: "#c92a2a", label: "Frozen" },
  { color: "#343a40", label: "Cash-out sink" },
];

export function PaymentGraph({ nodes, edges, focusId, onSelect }: PaymentGraphProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const sigmaRef = useRef<Sigma<GraphNodeAttrs, GraphEdgeAttrs> | null>(null);
  const [hovered, setHovered] = useState<HoveredNodeInfo | null>(null);
  const [webglErrorFor, setWebglErrorFor] = useState<object | null>(null);

  const built = useMemo(
    () => buildPaymentGraph(nodes, edges, focusId, MAX_DISPLAY_NODES),
    [nodes, edges, focusId],
  );
  const webglError = webglErrorFor === built;

  useEffect(() => {
    const container = containerRef.current;
    if (!container || built.shownNodes === 0) {
      return;
    }

    let active = true;
    let instance: Sigma<GraphNodeAttrs, GraphEdgeAttrs> | null = null;
    try {
      instance = new Sigma<GraphNodeAttrs, GraphEdgeAttrs>(built.graph, container, {
        styles: {
          ...DEFAULT_STYLES,
          edges: {
            ...DEFAULT_STYLES.edges,
            head: "arrow",
          },
        },
        settings: {
          renderLabels: true,
          labelRenderedSizeThreshold: 9,
          labelDensity: 0.4,
          minCameraRatio: 0.15,
          maxCameraRatio: 4,
          allowInvalidContainer: true,
        },
      });
    } catch {
      queueMicrotask(() => {
        if (active) {
          setWebglErrorFor(built);
        }
      });
      return () => {
        active = false;
      };
    }

    sigmaRef.current = instance;

    instance.on("clickNode", ({ node }) => {
      if (!node.startsWith("CASH_")) {
        onSelect(node);
      }
    });

    instance.on("enterNode", ({ node }) => {
      const attrs = built.graph.getNodeAttributes(node);
      setHovered({ id: node, attrs });
    });

    instance.on("leaveNode", () => {
      setHovered(null);
    });

    return () => {
      active = false;
      setHovered(null);
      sigmaRef.current = null;
      instance?.kill();
    };
  }, [built, onSelect]);

  const handleZoomIn = () => {
    void sigmaRef.current?.getCamera().zoomIn({ duration: 180 });
  };

  const handleZoomOut = () => {
    void sigmaRef.current?.getCamera().zoomOut({ duration: 180 });
  };

  const handleReset = () => {
    void sigmaRef.current?.getCamera().reset({ duration: 220 });
  };

  return (
    <Card withBorder radius="md" p="md">
      <Stack gap="sm">
        <Group justify="space-between" align="center" wrap="wrap">
          <Group gap="xs">
            <Text fw={600} size="sm">
              2-Hop Payment Network
            </Text>
            <Badge variant="light" color="indigo" size="sm" data-testid="graph-node-count">
              {built.capped
                ? `Showing ${built.shownNodes} of ${built.totalNodes} nodes`
                : `${built.shownNodes} nodes · ${built.shownEdges} flows`}
            </Badge>
          </Group>

          <Group gap={4}>
            <Tooltip label="Zoom in">
              <ActionIcon variant="default" size="sm" onClick={handleZoomIn} aria-label="Zoom in">
                <IconZoomIn size={15} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label="Zoom out">
              <ActionIcon variant="default" size="sm" onClick={handleZoomOut} aria-label="Zoom out">
                <IconZoomOut size={15} />
              </ActionIcon>
            </Tooltip>
            <Tooltip label="Reset view">
              <ActionIcon variant="default" size="sm" onClick={handleReset} aria-label="Reset view">
                <IconFocusCentered size={15} />
              </ActionIcon>
            </Tooltip>
          </Group>
        </Group>

        <Box
          pos="relative"
          h={420}
          style={{
            border: "1px solid var(--mantine-color-gray-3)",
            borderRadius: "var(--mantine-radius-sm)",
            backgroundColor: "#fcfcfd",
            overflow: "hidden",
          }}
        >
          <div
            ref={containerRef}
            data-testid="payment-graph-canvas"
            style={{ width: "100%", height: "100%" }}
          />

          {webglError && (
            <Stack
              align="center"
              justify="center"
              pos="absolute"
              inset={0}
              p="md"
              style={{ pointerEvents: "none" }}
            >
              <Text size="sm" c="dimmed" ta="center">
                WebGL graph canvas unavailable in this environment ({built.shownNodes} nodes ready).
              </Text>
            </Stack>
          )}

          {hovered && (
            <Paper
              withBorder
              shadow="xs"
              p="xs"
              pos="absolute"
              top={10}
              left={10}
              style={{ pointerEvents: "none", zIndex: 2 }}
            >
              <Stack gap={2}>
                <Group gap="xs">
                  <Text size="xs" fw={700} ff="monospace">
                    {hovered.id}
                  </Text>
                  <Badge size="xs" variant="light">
                    {formatBank(hovered.attrs.bank)}
                  </Badge>
                  <Badge size="xs" color={hovered.attrs.status === "FROZEN" ? "red" : "blue"}>
                    {hovered.attrs.status}
                  </Badge>
                </Group>
                <Text size="xs" c="dimmed">
                  Risk {formatScore(hovered.attrs.score)} · Flow{" "}
                  {rupees(hovered.attrs.incidentAmountPaise)}
                </Text>
                {!hovered.id.startsWith("CASH_") && !hovered.attrs.center && (
                  <Text size="xs" c="indigo">
                    Click node to investigate
                  </Text>
                )}
              </Stack>
            </Paper>
          )}
        </Box>

        <Group gap="md" wrap="wrap">
          {LEGEND_ITEMS.map((item) => (
            <Group key={item.label} gap={6}>
              <Box
                w={10}
                h={10}
                style={{ borderRadius: "50%", backgroundColor: item.color, flexShrink: 0 }}
              />
              <Text size="xs" c="dimmed">
                {item.label}
              </Text>
            </Group>
          ))}
        </Group>
      </Stack>
    </Card>
  );
}
