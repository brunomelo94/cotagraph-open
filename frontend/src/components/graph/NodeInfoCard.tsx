import { useEffect, useRef } from "react";
import { Link, useLocation } from "react-router-dom";
import type { GraphNode, GraphEdge } from "@/api/types";
import { Avatar } from "@/components/ds/Avatar";
import { Badge } from "@/components/ds/Badge";
import { Cnpj } from "@/components/ds/Cnpj";
import { Money } from "@/components/ds/Money";
import { authorKindLabel, graphNodeHref, roleLabel } from "@/lib/labels";

interface NodeInfoCardProps {
  node: GraphNode["data"];
  allEdges: GraphEdge["data"][];
  /** Pixel position relative to the GraphCanvas container div */
  position: { x: number; y: number };
  /** Width of the GraphCanvas container div — used for edge clamping */
  containerWidth: number;
  /** Height of the GraphCanvas container div — the card stays inside it */
  containerHeight: number;
  onClose: () => void;
}

const CARD_WIDTH = 280;
const GAP = 12;
const MIN_CARD_HEIGHT = 320;

/** The node's kind, in the terms of the domain model: a person is a deputy or senator by mandate, an unresolved author is never a person. */
function typeLabel(node: GraphNode["data"]): string {
  switch (node.type) {
    case "person":
      return roleLabel(node.role as "deputy" | "senator" | undefined);
    case "deputy":
      return "Deputado";
    case "collective_author":
      return node.pending_identification ? "Autor pendente de identificação" : authorKindLabel(String(node.kind ?? ""));
    case "beneficiary":
      return "Empresa/Ente";
    default:
      return String(node.type);
  }
}

// /graph/expand aggregates every relationship to a neighbour into one edge
// (`value_brl` + `edge_count`); fall back to the legacy per-relationship
// `amount_brl` so the card works against either response shape.
const edgeAmount = (e: GraphEdge["data"]) => Number(e.value_brl ?? e.amount_brl) || 0;

export function NodeInfoCard({ node, allEdges, position, containerWidth, containerHeight, onClose }: NodeInfoCardProps) {
  const cardRef = useRef<HTMLDivElement>(null);
  const location = useLocation();

  // Escape key dismiss
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handler);
    return () => document.removeEventListener("keydown", handler);
  }, [onClose]);

  // Click-outside dismiss — attached one tick later so the tap that opened
  // the card does not immediately close it.
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (cardRef.current && !cardRef.current.contains(e.target as Node)) onClose();
    };
    const timer = setTimeout(() => document.addEventListener("mousedown", handler), 0);
    return () => {
      clearTimeout(timer);
      document.removeEventListener("mousedown", handler);
    };
  }, [onClose]);

  const id = String(node.id);
  const touching = allEdges.filter((e) => String(e.source) === id || String(e.target) === id);
  const sum = (type: string) => touching.filter((e) => e.type === type).reduce((s, e) => s + edgeAmount(e), 0);
  const amendments = sum("sent_amendment");
  const quota = sum("paid_via_quota") + sum("paid_via_ceap");

  const width = Math.min(CARD_WIDTH, containerWidth - 8);
  const rightSide = position.x + GAP;
  const left =
    rightSide + width <= containerWidth
      ? rightSide
      : Math.max(4, Math.min(position.x - width - GAP, containerWidth - width - 4));
  // Keep the card inside the canvas: start near the node but no lower than
  // leaves MIN_CARD_HEIGHT visible; scroll the card when it is taller.
  const top = Math.max(4, Math.min(position.y - 20, containerHeight - MIN_CARD_HEIGHT - 4));
  const href = graphNodeHref(node) || undefined;
  const graphUrl = `${location.pathname}${location.search}`;

  return (
    <div
      ref={cardRef}
      role="dialog"
      aria-label={String(node.label)}
      style={{ left, top, width, maxHeight: containerHeight - top - 4 }}
      className="absolute z-20 flex flex-col gap-3 overflow-y-auto rounded-md border border-ink bg-surface p-4 text-ink shadow-lg"
    >
      <div className="flex items-start justify-between gap-2">
        <Badge>{typeLabel(node)}</Badge>
        <button
          type="button"
          onClick={onClose}
          aria-label="Fechar"
          className="-mr-2 -mt-2 flex size-11 shrink-0 items-center justify-center rounded-md text-muted-foreground hover:text-ink"
        >
          ✕
        </button>
      </div>
      <div className="flex items-center gap-3">
        {node.type === "person" && (
          <Avatar name={String(node.label)} src={typeof node.photo_url === "string" ? node.photo_url : null} size="md" decorative />
        )}
        <p className="min-w-0 font-display text-xl font-bold leading-snug">{String(node.label)}</p>
      </div>
      {(node.type === "deputy" || node.type === "person") && typeof node.party === "string" && node.party && (
        <p className="text-body text-muted-foreground">{node.party}</p>
      )}
      {node.type === "beneficiary" && typeof node.cnpj_cpf === "string" && node.cnpj_cpf && (
        <p className="text-body text-muted-foreground">
          <Cnpj value={node.cnpj_cpf} />
        </p>
      )}
      <dl className="flex flex-col border-t border-rule">
        <div className="flex items-baseline justify-between gap-3 border-b border-rule py-2">
          <dt className="text-label text-muted-foreground">Emendas</dt>
          <dd className="text-amendment"><Money value={amendments} mode="full" /></dd>
        </div>
        <div className="flex items-baseline justify-between gap-3 border-b border-rule py-2">
          <dt className="text-label text-muted-foreground">Cota parlamentar</dt>
          <dd className="text-ceap"><Money value={quota} mode="full" /></dd>
        </div>
      </dl>
      <p className="text-caption">Somente as ligações exibidas no grafo.</p>
      {href && (
        <Link
          to={href}
          state={{ fromGraph: graphUrl, graphUrl }}
          className="flex min-h-11 items-center font-bold text-amendment underline underline-offset-4"
        >
          Ver perfil completo →
        </Link>
      )}
    </div>
  );
}
