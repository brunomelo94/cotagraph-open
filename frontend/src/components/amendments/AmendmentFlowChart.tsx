import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import type { AmendmentDetail } from "@/api/types";
import { Badge } from "@/components/ds/Badge";
import { ChartCard } from "@/components/ds/ChartCard";
import { Cnpj } from "@/components/ds/Cnpj";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Money } from "@/components/ds/Money";
import {
  buildAmendmentFlow,
  type FlowNode,
  type MobileBeneficiaryItem,
} from "@/lib/amendmentFlow";
import { cn } from "@/lib/utils";
import { convenenteHref } from "@/lib/labels";
import { formatCnpj, formatCurrency, formatNumber } from "@/utils/format";

function truncateLabel(text: string, maxChars: number): string {
  if (text.length <= maxChars) return text;
  return `${text.slice(0, maxChars - 1).trimEnd()}…`;
}

function nodeFill(node: FlowNode): string {
  if (node.column === 2) return "var(--chart-6)";
  if (node.role === "intermediary" || node.role === "aggregate" || node.role === "unidentified") {
    return "var(--chart-neutral)";
  }
  return "var(--chart-1)";
}

function linkStroke(kind: "payment" | "intermediary" | "convenio"): string {
  if (kind === "convenio") return "var(--chart-6)";
  if (kind === "intermediary") return "var(--chart-neutral)";
  return "var(--chart-1)";
}

type TableSummaryRow = {
  id: string;
  stage: string;
  name: string;
  detail: string;
  valueBrl: number;
  kindLabel: string;
  href: string;
};

const summaryColumns: Column<TableSummaryRow>[] = [
  { id: "stage", header: "Etapa", kind: "text", value: (r) => r.stage },
  { id: "name", header: "Entidade / Convênio", kind: "link", value: (r) => r.name, href: (r) => r.href },
  { id: "detail", header: "Classificação", kind: "text", value: (r) => r.detail },
  { id: "kindLabel", header: "Natureza do valor", kind: "text", value: (r) => r.kindLabel },
  { id: "value", header: "Valor", kind: "money", value: (r) => r.valueBrl },
];

function MobileMoneyTrail({
  amendment,
  flow,
}: {
  amendment: AmendmentDetail;
  flow: ReturnType<typeof buildAmendmentFlow>;
}) {
  const authorNode = flow.nodes.find((n) => n.column === 0);
  const authorHref =
    authorNode?.href ??
    (amendment.author.person_id != null ? `/people/${amendment.author.person_id}` : "");
  const authorLabel = amendment.author.pending_identification
    ? "Autor pendente de identificação"
    : amendment.author.name;

  return (
    <div
      className={cn("flex flex-col gap-4", flow.hasPayments && "sm:hidden")}
      data-testid="amendment-flow-mobile"
    >
      <div className="flex flex-col gap-2">
        <span className="text-label text-muted-foreground">1. Autor</span>
        <div className="flex flex-col gap-1 rounded-md border border-rule bg-ground p-3">
          {authorHref ? (
            <Link to={authorHref} className="font-bold text-amendment">
              {authorLabel}
            </Link>
          ) : (
            <span className="font-bold text-ink">{authorLabel}</span>
          )}
          <span className="text-caption">
            Total pago líquido: <Money value={flow.totalPositiveBrl} />
          </span>
        </div>
      </div>

      <div className="flex flex-col gap-2">
        <span className="text-label text-muted-foreground">2. Beneficiários (pagamentos líquidos)</span>
        {flow.mobileBeneficiaries.length === 0 ? (
          <p className="text-caption">Nenhum pagamento positivo registrado nesta emenda.</p>
        ) : (
          <ul className="flex flex-col gap-2">
            {flow.mobileBeneficiaries.map((b: MobileBeneficiaryItem) => {
              const isMuted = b.role === "intermediary" || b.role === "aggregate" || b.role === "unidentified";
              return (
                <li key={b.id} className="flex flex-col gap-1.5 rounded-md border border-rule bg-ground p-3">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    {b.href ? (
                      <Link to={b.href} className="min-w-0 font-bold text-amendment">
                        {b.name}
                      </Link>
                    ) : (
                      <span className="min-w-0 font-bold text-ink">{b.name}</span>
                    )}
                    <span className="font-mono text-sm font-semibold tabular-nums text-ink">
                      <Money value={b.totalBrl} />
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-2 text-caption">
                    {b.badge && <Badge variant="neutral">{b.badge}</Badge>}
                    <span>{Math.round(b.sharePct)}% dos pagamentos</span>
                    {b.cnpj && <Cnpj value={b.cnpj} />}
                  </div>
                  <div className="h-2 w-full overflow-hidden rounded-sm bg-surface">
                    <div
                      className={cn("h-full rounded-sm", isMuted ? "bg-chart-neutral" : "bg-chart-1")}
                      style={{ width: `${Math.max(4, Math.round(b.sharePct))}%` }}
                    />
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="flex flex-col gap-2">
        <div className="flex flex-col gap-0.5">
          <span className="text-label text-muted-foreground">3. Convênios (valor pactuado)</span>
          <span className="text-caption">Não soma aos pagamentos</span>
        </div>
        {flow.mobileConvenios.length === 0 ? (
          <p className="rounded-md border border-dashed border-rule p-3 text-caption">
            Emendas Pix e transferências fundo a fundo não geram convênio cadastrado.
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {flow.mobileConvenios.map((c) => (
              <li key={c.id} className="flex flex-col gap-1 rounded-md border border-dashed border-rule bg-ground p-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-mono text-sm font-bold text-ink">Convênio {c.convenioNumber}</span>
                  <span className="font-mono text-sm tabular-nums text-ink">
                    Pactuado: <Money value={c.valueBrl} />
                  </span>
                </div>
                <span className="text-caption">
                  {c.href ? (
                    <Link to={c.href} className="font-bold text-amendment">
                      {c.convenenteName}
                    </Link>
                  ) : (
                    c.convenenteName
                  )}
                  {!c.linkedBeneficiaryName && " (link por nome: n/d)"}
                </span>
                {c.objectDescription && (
                  <p className="text-caption line-clamp-2">{c.objectDescription}</p>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}

/**
 * 3-column Money Trail Sankey on `/emendas/:code` (Proposal #3, ADR-023):
 * Author -> Beneficiaries (flagging payment intermediaries) -> Linked Convênios (valor pactuado, dashed).
 */
export function AmendmentFlowChart({ amendment }: { amendment: AmendmentDetail }) {
  const flow = useMemo(() => buildAmendmentFlow(amendment), [amendment]);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  if (!flow.hasPayments && flow.mobileConvenios.length === 0) return null;

  const selectedNode = flow.nodes.find((n) => n.id === selectedId) ?? null;

  const summaryRows: TableSummaryRow[] = [
    ...flow.mobileBeneficiaries.map((b) => ({
      id: b.id,
      stage: "Beneficiário",
      name: b.name,
      detail: b.badge ?? "Beneficiário direto",
      valueBrl: b.totalBrl,
      kindLabel: "Pagamento líquido",
      href: b.href,
    })),
    ...flow.mobileConvenios.map((c) => ({
      id: c.id,
      stage: "Convênio",
      name: `Convênio ${c.convenioNumber} — ${c.convenenteName}`,
      detail: c.linkedBeneficiaryName ? `Vinculado a ${c.linkedBeneficiaryName}` : "Link por nome: n/d",
      valueBrl: c.valueBrl,
      kindLabel: "Valor pactuado (não é pagamento)",
      href: c.href,
    })),
  ];

  const isHighlightedNode = (nodeId: string) => {
    if (!selectedId) return true;
    if (nodeId === selectedId) return true;
    return flow.links.some(
      (l) =>
        (l.sourceId === selectedId && l.targetId === nodeId) ||
        (l.targetId === selectedId && l.sourceId === nodeId),
    );
  };

  const isHighlightedLink = (sourceId: string, targetId: string) => {
    if (!selectedId) return true;
    return sourceId === selectedId || targetId === selectedId;
  };

  return (
    <ChartCard
      title="Trilha do dinheiro: Autor → Beneficiários → Convênios"
      sources="Fonte: Portal da Transparência/CGU (emendas parlamentares e convênios). O valor dos convênios (coluna 3) é o valor pactuado do projeto e pode se repetir em outras emendas — não soma aos pagamentos (coluna 2)."
      table={
        <DataTable
          caption="Resumo da trilha do dinheiro da emenda"
          columns={summaryColumns}
          rows={summaryRows}
          rowKey={(r) => r.id}
        />
      }
    >
      <div className="flex flex-col gap-3" data-testid="amendment-flow-card">
        <p className="text-caption">
          O valor dos convênios (coluna 3) é o valor pactuado do projeto e pode se repetir em outras emendas — não soma aos pagamentos (coluna 2).
        </p>

        <MobileMoneyTrail amendment={amendment} flow={flow} />

        {flow.hasPayments && (
          <div className="hidden flex-col gap-3 sm:flex" data-testid="amendment-flow-desktop">
            <div className="grid grid-cols-3 gap-4 border-b border-rule pb-2">
              <span className="text-label text-muted-foreground">Autor</span>
              <span className="text-label text-muted-foreground">Beneficiários (pagamentos)</span>
              <div className="flex flex-col">
                <span className="text-label text-muted-foreground">Convênios (valor pactuado)</span>
                <span className="text-caption">≠ não soma aos pagamentos</span>
              </div>
            </div>

            <div className="w-full overflow-hidden">
              <svg
                viewBox={`0 0 ${flow.svgWidth} ${flow.svgHeight}`}
                className="h-auto w-full max-w-full"
                role="group"
                aria-label="Fluxo da emenda: autor, beneficiários e convênios vinculados"
              >
                {flow.links.map((link) => {
                  const active = isHighlightedLink(link.sourceId, link.targetId);
                  const stroke = linkStroke(link.kind);
                  if (link.kind === "convenio") {
                    return (
                      <path
                        key={link.id}
                        d={link.path}
                        fill="none"
                        stroke={stroke}
                        strokeWidth={Math.max(2, Math.min(link.width, 18))}
                        strokeDasharray="6 4"
                        strokeOpacity={active ? 0.72 : 0.16}
                        aria-hidden="true"
                      />
                    );
                  }
                  return (
                    <path
                      key={link.id}
                      d={link.path}
                      fill="none"
                      stroke={stroke}
                      strokeWidth={Math.max(2, link.width)}
                      strokeOpacity={active ? (link.kind === "intermediary" ? 0.45 : 0.35) : 0.1}
                      aria-hidden="true"
                    />
                  );
                })}

                {flow.nodes.map((node) => {
                  const nodeH = Math.max(4, node.y1 - node.y0);
                  const cy = (node.y0 + node.y1) / 2;
                  const active = isHighlightedNode(node.id);
                  const isSelected = selectedId === node.id;
                  const fill = nodeFill(node);
                  const textX = node.x1 + 8;
                  const titleText = truncateLabel(node.label, node.column === 2 ? 22 : 24);
                  const metricText = node.isAgreementValue
                    ? `Pactuado: ${formatCurrency(node.valueBrl)}`
                    : node.badge === "Intermediário de pagamento"
                      ? `${formatCurrency(node.valueBrl)} · Intermediário`
                      : node.badge === "Agregado (pessoas físicas)"
                        ? `${formatCurrency(node.valueBrl)} · Agregado`
                        : formatCurrency(node.valueBrl);

                  const ariaLabel = node.isAgreementValue
                    ? `${node.label}, ${node.convenenteName ?? ""}, valor pactuado ${formatCurrency(node.valueBrl)} (não é pagamento)`
                    : `${node.label}${node.badge ? ` (${node.badge})` : ""}, pago líquido ${formatCurrency(node.valueBrl)}`;

                  return (
                    <g
                      key={node.id}
                      role="button"
                      tabIndex={0}
                      aria-label={ariaLabel}
                      aria-pressed={isSelected}
                      onClick={() => setSelectedId((prev) => (prev === node.id ? null : node.id))}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedId((prev) => (prev === node.id ? null : node.id));
                        }
                      }}
                      className="cursor-pointer outline-none"
                      opacity={active ? 1 : 0.35}
                    >
                      <rect
                        x={node.x0}
                        y={node.y0}
                        width={Math.max(8, node.x1 - node.x0)}
                        height={nodeH}
                        rx={2}
                        fill={node.isAgreementValue ? "var(--surface)" : fill}
                        stroke={isSelected ? "var(--ink)" : fill}
                        strokeWidth={isSelected ? 2.5 : node.isAgreementValue || node.role === "intermediary" ? 1.5 : 0}
                        strokeDasharray={node.isAgreementValue ? "4 2" : undefined}
                      />
                      <text
                        x={textX}
                        y={cy - 2}
                        fontSize={11}
                        fontWeight={600}
                        fill="var(--ink)"
                      >
                        {titleText}
                      </text>
                      <text
                        x={textX}
                        y={cy + 12}
                        fontSize={11}
                        fill="var(--muted-foreground)"
                      >
                        {metricText}
                      </text>
                    </g>
                  );
                })}
              </svg>
            </div>

            {amendment.convenios.length === 0 && (
              <p className="rounded-md border border-dashed border-rule px-3 py-2 text-caption">
                Coluna 3 (Convênios): emendas Pix e transferências fundo a fundo não geram convênio cadastrado.
              </p>
            )}

            {flow.unlinkedConvenios.length > 0 && (
              <div className="rounded-md border border-dashed border-rule bg-ground p-3">
                <p className="text-label text-muted-foreground">
                  Convênios sem vínculo direto por nome com os beneficiários (link por nome: n/d)
                </p>
                <ul className="mt-2 grid grid-cols-1 gap-2 md:grid-cols-2">
                  {flow.unlinkedConvenios.map((c) => {
                    const href = convenenteHref(c.convenente_entity_id);
                    return (
                      <li key={`${c.convenio_number}-${c.type}`} className="flex items-baseline justify-between gap-2 text-caption">
                        <span className="min-w-0">
                          <span className="font-mono font-semibold text-ink">#{c.convenio_number}</span>{" "}
                          {href ? (
                            <Link to={href} className="text-amendment underline">
                              {c.convenente_name}
                            </Link>
                          ) : (
                            <span>{c.convenente_name}</span>
                          )}
                        </span>
                        <span className="shrink-0 font-mono tabular-nums text-ink">
                          Pactuado: <Money value={c.value_brl} />
                        </span>
                      </li>
                    );
                  })}
                </ul>
              </div>
            )}

            <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-rule pt-3 text-caption">
              <span className="inline-flex items-center gap-2">
                <span aria-hidden className="inline-block h-2.5 w-5 rounded-sm bg-chart-1" />
                Pagamento líquido
              </span>
              <span className="inline-flex items-center gap-2">
                <span aria-hidden className="inline-block h-2.5 w-5 rounded-sm bg-chart-neutral" />
                Intermediário / agregado (ex.: Banco do Brasil)
              </span>
              <span className="inline-flex items-center gap-2">
                <span aria-hidden className="inline-block h-0.5 w-5 border-t-2 border-dashed border-chart-6" />
                Convênio vinculado (valor pactuado, não é pagamento)
              </span>
            </div>

            {selectedNode && (
              <div
                data-testid="amendment-flow-selection"
                className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-rule bg-ground p-3"
              >
                <div className="flex min-w-0 flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-bold text-ink">{selectedNode.label}</span>
                    {selectedNode.badge && <Badge variant="neutral">{selectedNode.badge}</Badge>}
                    {selectedNode.isAgreementValue && <Badge variant="neutral">Valor pactuado</Badge>}
                  </div>
                  <p className="text-caption">
                    {selectedNode.isAgreementValue ? (
                      <>
                        Convenente: {selectedNode.convenenteName} · Valor pactuado: <Money value={selectedNode.valueBrl} mode="full" /> (não é pagamento)
                        {selectedNode.objectDescription ? ` · ${selectedNode.objectDescription}` : ""}
                      </>
                    ) : (
                      <>
                        Pago líquido: <Money value={selectedNode.valueBrl} mode="full" />
                        {selectedNode.paymentCount != null ? ` (${formatNumber(selectedNode.paymentCount)} pagamentos)` : ""}
                        {selectedNode.cnpj ? ` · CNPJ ${formatCnpj(selectedNode.cnpj)}` : ""}
                      </>
                    )}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  {selectedNode.href && (
                    <Link to={selectedNode.href} className="min-h-11 inline-flex items-center font-bold text-amendment underline">
                      Ver perfil
                    </Link>
                  )}
                  <button
                    type="button"
                    onClick={() => setSelectedId(null)}
                    className="min-h-11 rounded-md border border-rule bg-surface px-3 text-caption font-semibold text-ink"
                  >
                    Fechar detalhe
                  </button>
                </div>
              </div>
            )}
          </div>
        )}

        {(flow.hiddenBeneficiaryCount > 0 || flow.hiddenConvenioCount > 0 || flow.nonPositiveCount > 0) && (
          <p className="text-caption">
            {flow.hiddenBeneficiaryCount > 0 && `Exibindo os principais beneficiários (${flow.hiddenBeneficiaryCount} agrupados em "Outros"). `}
            {flow.hiddenConvenioCount > 0 && `Exibindo até 8 convênios no gráfico (${flow.hiddenConvenioCount} adicionais na tabela abaixo). `}
            {flow.nonPositiveCount > 0 && `${flow.nonPositiveCount} beneficiário(s) com saldo líquido ≤ R$ 0 (estorno/ajuste) constam apenas na tabela abaixo.`}
          </p>
        )}
      </div>
    </ChartCard>
  );
}
