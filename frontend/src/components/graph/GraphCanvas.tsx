import { useRef, useEffect, useImperativeHandle, forwardRef, useState } from "react";
import cytoscape from "cytoscape";
import type { GraphNode, GraphEdge } from "@/api/types";
import { cssVar } from "@/theme/theme";
import { formatCurrency } from "@/utils/format";
import { NodeInfoCard } from "@/components/graph/NodeInfoCard";

declare global {
  interface Window {
    /** Cytoscape instance, exposed only with ?e2e=1 for the label-overlap gate. */
    __cy?: unknown;
  }
}

interface Props {
  nodes: GraphNode[];
  edges: GraphEdge[];
  centerId?: string;
}

export interface GraphCanvasHandle {
  fit: () => void;
  zoomIn: () => void;
  zoomOut: () => void;
}

// Labels are candidates only for the centre node and the highest-value
// neighbours (by total connected R$); everyone else is revealed by hover, by
// zooming in, or when the graph is small. Candidates are then placed greedily
// in priority order and any label whose box would collide with an
// already-placed one stays hidden — the canvas never draws overlapping text.
const TOP_VALUE_LABEL_COUNT = 8;
const REVEAL_ALL_ZOOM = 1.3;
const SMALL_GRAPH_NODES = 15;

// Labels keep a constant on-screen size: font, wrap width and offsets are
// divided by the zoom level on every zoom.
const LABEL_FONT_PX = 12;
const LABEL_MAX_WIDTH_PX = 150;
const LABEL_MARGIN_PX = 6;
const LABEL_PAD_PX = 2;
const COLLISION_GAP_PX = 2;

const FONT_FAMILY = '"Atkinson Hyperlegible", system-ui, sans-serif';

function buildStyle(): cytoscape.StylesheetJson {
  const ink = cssVar("ink");
  const surface = cssVar("surface");
  return [
    {
      selector: "node",
      style: {
        label: "data(label)",
        "font-family": FONT_FAMILY,
        "font-size": LABEL_FONT_PX,
        "font-weight": 700,
        color: ink,
        "text-valign": "bottom",
        "text-halign": "center",
        "text-margin-y": LABEL_MARGIN_PX,
        "text-wrap": "ellipsis",
        "text-max-width": `${LABEL_MAX_WIDTH_PX}px`,
        "text-background-color": surface,
        "text-background-opacity": 0.85,
        "text-background-padding": `${LABEL_PAD_PX}px`,
        "text-opacity": 0,
        width: 18,
        height: 18,
        "background-color": surface,
        "border-width": 2,
        "border-color": ink,
      },
    },
    // Shape, not colour, tells the node types apart (legend matches): parliamentarians are circles
    // (legacy "deputy" and v2 "person"), collective authors diamonds, suppliers rounded squares.
    { selector: 'node[type="deputy"], node[type="person"]', style: { shape: "ellipse", width: 24, height: 24 } },
    { selector: 'node[type="collective_author"]', style: { shape: "diamond", width: 26, height: 26 } },
    // An unresolved author is not a person: dashed outline.
    { selector: "node[?pending_identification]", style: { "border-style": "dashed" } },
    { selector: 'node[type="beneficiary"]', style: { shape: "round-rectangle" } },
    // Centre node: ink fill with a highlighter ring — Cytoscape has no inner
    // dot, so the ring stands in for the Indicator mark.
    {
      selector: "node.center",
      style: {
        width: 40,
        height: 40,
        "background-color": ink,
        "border-color": cssVar("indicator"),
        "border-width": 4,
      },
    },
    { selector: "node.label-on", style: { "text-opacity": 1 } },
    { selector: "node.hovered", style: { "text-opacity": 1, "z-index": 999 } },
    {
      selector: "edge",
      style: {
        width: 2,
        "line-color": cssVar("rule"),
        "curve-style": "bezier",
        "target-arrow-shape": "triangle",
        "target-arrow-color": cssVar("rule"),
        "arrow-scale": 0.6,
        opacity: 0.75,
      },
    },
    {
      selector: 'edge[type="sent_amendment"]',
      style: { "line-color": cssVar("amendment"), "target-arrow-color": cssVar("amendment") },
    },
    {
      selector: 'edge[type="paid_via_quota"], edge[type="paid_via_ceap"]',
      style: { "line-color": cssVar("ceap"), "target-arrow-color": cssVar("ceap") },
    },
    { selector: "edge[weight]", style: { width: "data(weight)" } },
    { selector: "node.dimmed", style: { opacity: 0.2 } },
    { selector: "edge.dimmed", style: { opacity: 0.08 } },
  ];
}

const edgeAmount = (e: cytoscape.EdgeSingular) =>
  Math.max(Number(e.data("value_brl") ?? e.data("amount_brl")) || 1, 1);

type Box = { x1: number; x2: number; y1: number; y2: number };
const intersects = (a: Box, b: Box) =>
  a.x1 - COLLISION_GAP_PX < b.x2 &&
  b.x1 - COLLISION_GAP_PX < a.x2 &&
  a.y1 - COLLISION_GAP_PX < b.y2 &&
  b.y1 - COLLISION_GAP_PX < a.y2;

export const GraphCanvas = forwardRef<GraphCanvasHandle, Props>(
  function GraphCanvas({ nodes, edges, centerId }, ref) {
    const containerRef = useRef<HTMLDivElement>(null);
    const cyRef = useRef<cytoscape.Core | null>(null);
    const tooltipRef = useRef<HTMLDivElement>(null);
    const [selectedNode, setSelectedNode] = useState<GraphNode["data"] | null>(null);
    const [cardPos, setCardPos] = useState<{ x: number; y: number } | null>(null);

    useImperativeHandle(ref, () => ({
      fit: () => cyRef.current?.fit(undefined, 32),
      zoomIn: () => cyRef.current?.zoom(cyRef.current.zoom() * 1.3),
      zoomOut: () => cyRef.current?.zoom(cyRef.current.zoom() * 0.75),
    }));

    // Dismiss the card whenever the graph data is replaced (new entity loaded)
    useEffect(() => {
      setSelectedNode(null);
      setCardPos(null);
    }, [nodes, edges]);

    useEffect(() => {
      const container = containerRef.current;
      if (!container) return;

      const cy = cytoscape({
        container,
        elements: [
          ...nodes.map((n) => ({ data: n.data, classes: n.data.id === centerId ? "center" : "" })),
          ...edges.map((e) => ({ data: e.data })),
        ],
        style: buildStyle(),
        minZoom: 0.1,
        maxZoom: 4,
      });

      // ── Edge weight (log scale, 1–5px) from value_brl (legacy amount_brl) ──
      const moneyEdges = cy.edges('[type="sent_amendment"], [type="paid_via_quota"], [type="paid_via_ceap"]');
      if (moneyEdges.length > 0) {
        const amounts = moneyEdges.map(edgeAmount);
        const logMin = Math.log(Math.min(...amounts));
        const logMax = Math.log(Math.max(...amounts));
        moneyEdges.forEach((e) => {
          const t = logMax === logMin ? 0.5 : (Math.log(edgeAmount(e)) - logMin) / (logMax - logMin);
          e.data("weight", 1 + 4 * t);
        });
      }

      // ── Label priority: centre first, then neighbours by total R$ ──────
      const valueByNode = new Map<string, number>();
      cy.edges().forEach((e) => {
        const amt = edgeAmount(e);
        for (const id of [e.data("source"), e.data("target")] as string[]) {
          valueByNode.set(id, (valueByNode.get(id) ?? 0) + amt);
        }
      });
      const byPriority = cy.nodes().sort((a, b) => {
        if (a.id() === centerId) return -1;
        if (b.id() === centerId) return 1;
        return (valueByNode.get(b.id()) ?? 0) - (valueByNode.get(a.id()) ?? 0);
      });
      const defaultCandidates = byPriority.slice(0, TOP_VALUE_LABEL_COUNT + (centerId ? 1 : 0));

      // Constant on-screen label size: model units = screen px / zoom.
      const scaleLabels = () => {
        const z = cy.zoom();
        cy.nodes().style({
          "font-size": LABEL_FONT_PX / z,
          "text-max-width": `${LABEL_MAX_WIDTH_PX / z}px`,
          "text-margin-y": LABEL_MARGIN_PX / z,
          "text-background-padding": `${LABEL_PAD_PX / z}px`,
        });
      };

      // Greedy, collision-free label placement in rendered coordinates;
      // labels that would be cut off at the canvas edge are skipped too.
      const placeLabels = () => {
        const revealAll = cy.zoom() >= REVEAL_ALL_ZOOM || cy.nodes().length <= SMALL_GRAPH_NODES;
        const candidates = revealAll ? byPriority : defaultCandidates;
        const placed: Box[] = [];
        cy.batch(() => {
          cy.nodes().removeClass("label-on");
          candidates.forEach((n) => {
            const bb = n.renderedBoundingBox({ includeNodes: false, includeEdges: false, includeLabels: true });
            const offCanvas = bb.x1 < 0 || bb.y1 < 0 || bb.x2 > cy.width() || bb.y2 > cy.height();
            if (offCanvas || placed.some((p) => intersects(p, bb))) return;
            placed.push(bb);
            n.addClass("label-on");
          });
        });
      };

      const relabel = () => {
        scaleLabels();
        placeLabels();
      };

      // Layout runs after the label sizes are known so cose spaces nodes by
      // their label boxes too (nodeDimensionsIncludeLabels).
      cy.layout({
        name: "cose",
        animate: false,
        randomize: false,
        nodeDimensionsIncludeLabels: true,
        nodeRepulsion: () => 12000,
        idealEdgeLength: () => 90,
        edgeElasticity: () => 150,
        gravity: 0.8,
        numIter: 1000,
        initialTemp: 250,
        coolingFactor: 0.95,
        minTemp: 1,
        fit: false,
      } as cytoscape.CoseLayoutOptions).run();
      cy.fit(undefined, 32);
      relabel();

      cy.on("zoom", relabel);
      // Label widths depend on the web font; re-place once it has loaded.
      let alive = true;
      document.fonts?.ready.then(() => {
        if (alive) relabel();
      });

      const onThemeChange = () => cy.style(buildStyle()).update();
      window.addEventListener("themechange", onThemeChange);

      const resize = new ResizeObserver(() => {
        cy.resize();
        placeLabels();
      });
      resize.observe(container);

      if (new URLSearchParams(window.location.search).has("e2e")) window.__cy = cy;

      // ── Edge tooltip ───────────────────────────────────────────────────
      cy.on("mouseover", 'edge[type="sent_amendment"], edge[type="paid_via_quota"], edge[type="paid_via_ceap"]', (evt) => {
        const tip = tooltipRef.current;
        if (!tip) return;
        const edge = evt.target as cytoscape.EdgeSingular;
        const amount = Number(edge.data("value_brl") ?? edge.data("amount_brl")) || 0;
        const count = Number(edge.data("edge_count")) || 0;
        tip.textContent = `${formatCurrency(amount)}${count > 1 ? ` · ${count} lançamentos` : ""}`;
        tip.hidden = false;
        const rect = container.getBoundingClientRect();
        const ev = evt.originalEvent as MouseEvent;
        tip.style.left = `${ev.clientX - rect.left + 12}px`;
        tip.style.top = `${ev.clientY - rect.top - 34}px`;
      });
      cy.on("mouseout", "edge", () => {
        if (tooltipRef.current) tooltipRef.current.hidden = true;
      });

      // ── Node hover: dim others, show label ────────────────────────────
      cy.on("mouseover", "node", (evt) => {
        const node = evt.target as cytoscape.NodeSingular;
        const neighborhood = node.closedNeighborhood();
        cy.elements().not(neighborhood).addClass("dimmed");
        neighborhood.removeClass("dimmed");
        node.addClass("hovered");
      });
      cy.on("mouseout", "node", () => {
        cy.elements().removeClass("dimmed hovered");
      });

      // ── Node tap → open floating info card ────────────────────────────
      cy.on("tap", "node", (evt) => {
        const node = evt.target as cytoscape.NodeSingular;
        const pos = node.renderedPosition();
        setSelectedNode(node.data() as GraphNode["data"]);
        setCardPos({ x: pos.x, y: pos.y });
      });

      cyRef.current = cy;
      return () => {
        alive = false;
        resize.disconnect();
        window.removeEventListener("themechange", onThemeChange);
        if (window.__cy === cy) delete window.__cy;
        cy.destroy();
        cyRef.current = null;
        // Cytoscape sets document.body.style.cursor = "grabbing" during drag.
        // Reset it on unmount so navigation doesn't leave a stuck grab cursor.
        document.body.style.cursor = "";
      };
    }, [nodes, edges, centerId]);

    return (
      <div className="relative min-w-0 flex-1">
        <div
          ref={containerRef}
          role="img"
          aria-label="Grafo de ligações. Clique em um nó para ver detalhes."
          className="h-[28rem] w-full cursor-grab rounded-md border border-rule bg-surface lg:h-[36rem]"
        />
        <div
          ref={tooltipRef}
          hidden
          className="pointer-events-none absolute z-10 whitespace-nowrap rounded-sm bg-ink px-2 py-1 font-mono text-sm text-surface shadow-md"
        />
        {selectedNode && cardPos && (
          <NodeInfoCard
            node={selectedNode}
            allEdges={edges.map((e) => e.data)}
            position={cardPos}
            containerWidth={containerRef.current?.clientWidth ?? 600}
            containerHeight={containerRef.current?.clientHeight ?? 448}
            onClose={() => {
              setSelectedNode(null);
              setCardPos(null);
            }}
          />
        )}
      </div>
    );
  }
);
