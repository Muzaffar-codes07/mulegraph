import { Box, Text } from "@mantine/core";
import { useEffect, useMemo, useRef } from "react";
import type { AccountGraphResponse } from "../api/types";
import { EDGE_STYLE, MAX_NODES, buildGraph, selectVisible } from "./paymentGraphHelpers";

interface PaymentGraphProps {
  data: AccountGraphResponse;
  height?: number;
}

export function PaymentGraph({ data, height = 480 }: PaymentGraphProps) {
  const container = useRef<HTMLDivElement>(null);
  const visible = useMemo(() => selectVisible(data, MAX_NODES), [data]);

  useEffect(() => {
    const el = container.current;
    // Sigma needs WebGL when it loads, so it is imported only where WebGL exists.
    if (!el || typeof WebGL2RenderingContext === "undefined") return;
    let cancelled = false;
    let kill: (() => void) | undefined;
    void Promise.all([import("sigma"), import("sigma/rendering")]).then(([sigma, rendering]) => {
      if (cancelled) return;
      const renderer = new sigma.default(buildGraph(visible), el, {
        primitives: {
          edges: { paths: [rendering.pathLine()], extremities: [rendering.extremityArrow()] },
        },
        settings: { itemSizesReference: "screen" },
        styles: {
          nodes: [
            {
              color: { attribute: "color" },
              size: { attribute: "size" },
              label: { attribute: "label" },
            },
          ],
          edges: [EDGE_STYLE],
        },
      });
      kill = () => renderer.kill();
    });
    return () => {
      cancelled = true;
      kill?.();
    };
  }, [visible]);

  return (
    <Box>
      <div
        ref={container}
        role="img"
        aria-label="Payment graph"
        style={{ height, width: "100%", border: "1px solid #dee2e6", borderRadius: 4 }}
      />
      <Text size="sm" c="dimmed" mt="xs">
        {`showing ${visible.nodes.length} of ${visible.total}`}
      </Text>
    </Box>
  );
}
