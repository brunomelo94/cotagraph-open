import { sankey, sankeyLeft, sankeyLinkHorizontal } from "d3-sankey";
import type { AmendmentBeneficiary, AmendmentDetail, ConvenioItem } from "@/api/types";
import { authorHref, authorKindLabel, convenenteHref, supplierHref } from "@/lib/labels";

export const PAYMENT_INTERMEDIARY_CNPJ = "00000000000191";
export const MAX_FLOW_BENEFICIARIES = 8;
export const MAX_FLOW_CONVENIOS = 8;

export type BeneficiaryRole = "intermediary" | "aggregate" | "unidentified" | "recipient";

export interface FlowNode {
  id: string;
  column: 0 | 1 | 2;
  label: string;
  sublabel?: string;
  badge?: string | null;
  role: BeneficiaryRole | "author" | "convenio" | "others";
  /** For columns 0 & 1: payment BRL. For column 2: valor pactuado (agreement value, never summed into payments). */
  valueBrl: number;
  isAgreementValue: boolean;
  paymentCount?: number;
  cnpj?: string | null;
  href?: string;
  convenioNumber?: string;
  objectDescription?: string | null;
  convenenteName?: string;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
}

export interface FlowLink {
  id: string;
  sourceId: string;
  targetId: string;
  kind: "payment" | "intermediary" | "convenio";
  path: string;
  width: number;
  valueBrl: number;
  isAgreementValue: boolean;
}

export interface MobileBeneficiaryItem {
  id: string;
  name: string;
  cnpj: string | null;
  role: BeneficiaryRole | "others";
  badge: string | null;
  totalBrl: number;
  paymentCount: number;
  sharePct: number;
  href: string;
}

export interface MobileConvenioItem {
  id: string;
  convenioNumber: string;
  convenenteName: string;
  objectDescription: string | null;
  valueBrl: number;
  linkedBeneficiaryName: string | null;
  href: string;
}

export interface AmendmentFlowLayout {
  hasPayments: boolean;
  totalPositiveBrl: number;
  nonPositiveCount: number;
  hiddenBeneficiaryCount: number;
  hiddenConvenioCount: number;
  nodes: FlowNode[];
  links: FlowLink[];
  unlinkedConvenios: ConvenioItem[];
  mobileBeneficiaries: MobileBeneficiaryItem[];
  mobileConvenios: MobileConvenioItem[];
  svgWidth: number;
  svgHeight: number;
}

type SankeyNodeDatum = Omit<FlowNode, "x0" | "x1" | "y0" | "y1">;
type SankeyLinkDatum = {
  id: string;
  source: string | SankeyNodeDatum;
  target: string | SankeyNodeDatum;
  value: number;
  kind: FlowLink["kind"];
  valueBrl: number;
  isAgreementValue: boolean;
};

function resolvedNodeId(endpoint: string | number | SankeyNodeDatum): string {
  return typeof endpoint === "object" && endpoint !== null ? endpoint.id : String(endpoint);
}

export function classifyBeneficiaryRole(b: Pick<AmendmentBeneficiary, "cnpj" | "kind">): BeneficiaryRole {
  if (b.cnpj === PAYMENT_INTERMEDIARY_CNPJ) return "intermediary";
  if (b.kind === "individual_aggregate") return "aggregate";
  if (b.kind === "unidentified") return "unidentified";
  return "recipient";
}

export function beneficiaryRoleBadge(role: BeneficiaryRole): string | null {
  switch (role) {
    case "intermediary":
      return "Intermediário de pagamento";
    case "aggregate":
      return "Agregado (pessoas físicas)";
    case "unidentified":
      return "Não identificado";
    default:
      return null;
  }
}

function authorNodeInfo(amendment: AmendmentDetail): { label: string; sublabel: string; href: string } {
  const { author } = amendment;
  const href = author.person_id != null ? `/people/${author.person_id}` : authorHref(author.author_id);
  const label = author.pending_identification ? "Autor pendente de identificação" : author.name;
  const sublabel = authorKindLabel(author.kind);
  return { label, sublabel, href };
}

function convenioKey(c: ConvenioItem, idx: number): string {
  return `convenio:${c.convenio_number}:${c.type}:${idx}`;
}

export function buildAmendmentFlow(
  amendment: AmendmentDetail,
  options: { width?: number } = {},
): AmendmentFlowLayout {
  const svgWidth = options.width ?? 820;
  const positive = [...amendment.beneficiaries]
    .filter((b) => b.total_brl > 0)
    .sort((a, b) => b.total_brl - a.total_brl);
  const nonPositiveCount = amendment.beneficiaries.length - positive.length;
  const totalPositiveBrl = positive.reduce((acc, b) => acc + b.total_brl, 0);

  const hasGroupedBeneficiaries = positive.length > MAX_FLOW_BENEFICIARIES;
  const keptBeneficiaries = hasGroupedBeneficiaries
    ? positive.slice(0, MAX_FLOW_BENEFICIARIES - 1)
    : positive;
  const tailBeneficiaries = hasGroupedBeneficiaries
    ? positive.slice(MAX_FLOW_BENEFICIARIES - 1)
    : [];
  const hiddenBeneficiaryCount = tailBeneficiaries.length;
  const tailEntityIds = new Set(tailBeneficiaries.map((b) => b.entity_id));
  const keptByEntityId = new Map(keptBeneficiaries.map((b) => [b.entity_id, b]));
  const tailTotalBrl = tailBeneficiaries.reduce((acc, b) => acc + b.total_brl, 0);
  const tailPaymentCount = tailBeneficiaries.reduce((acc, b) => acc + b.payment_count, 0);

  // Partition convênios into those matched to a positive beneficiary and those unlinked.
  const sortedConvenios = [...amendment.convenios].sort((a, b) => b.value_brl - a.value_brl);
  const linkedPairs: { item: ConvenioItem; sourceId: string; sourceBrl: number; linkedName: string }[] = [];
  const unlinkedAll: ConvenioItem[] = [];

  for (const c of sortedConvenios) {
    if (c.convenente_entity_id && keptByEntityId.has(c.convenente_entity_id)) {
      const targetBeneficiary = keptByEntityId.get(c.convenente_entity_id)!;
      linkedPairs.push({
        item: c,
        sourceId: `ben:${targetBeneficiary.entity_id}`,
        sourceBrl: targetBeneficiary.total_brl,
        linkedName: targetBeneficiary.name,
      });
    } else if (c.convenente_entity_id && tailEntityIds.has(c.convenente_entity_id)) {
      linkedPairs.push({
        item: c,
        sourceId: "ben:others",
        sourceBrl: tailTotalBrl,
        linkedName: `Outros ${hiddenBeneficiaryCount} beneficiários`,
      });
    } else {
      unlinkedAll.push(c);
    }
  }

  // Cap displayed convênios (prioritizing linked ones so the 3-column trail stays focused).
  const linkedShown = linkedPairs.slice(0, MAX_FLOW_CONVENIOS);
  const remainingSlots = Math.max(0, MAX_FLOW_CONVENIOS - linkedShown.length);
  const unlinkedShown = unlinkedAll.slice(0, remainingSlots);
  const hiddenConvenioCount = amendment.convenios.length - (linkedShown.length + unlinkedShown.length);

  const mobileBeneficiaries: MobileBeneficiaryItem[] = keptBeneficiaries.map((b) => {
    const role = classifyBeneficiaryRole(b);
    return {
      id: `ben:${b.entity_id}`,
      name: b.name,
      cnpj: b.cnpj,
      role,
      badge: beneficiaryRoleBadge(role),
      totalBrl: b.total_brl,
      paymentCount: b.payment_count,
      sharePct: totalPositiveBrl > 0 ? (b.total_brl / totalPositiveBrl) * 100 : 0,
      href: supplierHref({ cnpj: b.cnpj, supplier_id: b.supplier_id, kind: b.kind }),
    };
  });

  if (hiddenBeneficiaryCount > 0 && tailTotalBrl > 0) {
    mobileBeneficiaries.push({
      id: "ben:others",
      name: `Outros ${hiddenBeneficiaryCount} beneficiários`,
      cnpj: null,
      role: "others",
      badge: null,
      totalBrl: tailTotalBrl,
      paymentCount: tailPaymentCount,
      sharePct: totalPositiveBrl > 0 ? (tailTotalBrl / totalPositiveBrl) * 100 : 0,
      href: "",
    });
  }

  const mobileConvenios: MobileConvenioItem[] = [
    ...linkedShown.map((p, i) => ({
      id: convenioKey(p.item, i),
      convenioNumber: p.item.convenio_number,
      convenenteName: p.item.convenente_name,
      objectDescription: p.item.object_description,
      valueBrl: p.item.value_brl,
      linkedBeneficiaryName: p.linkedName,
      href: convenenteHref(p.item.convenente_entity_id),
    })),
    ...unlinkedShown.map((c, i) => ({
      id: convenioKey(c, linkedShown.length + i),
      convenioNumber: c.convenio_number,
      convenenteName: c.convenente_name,
      objectDescription: c.object_description,
      valueBrl: c.value_brl,
      linkedBeneficiaryName: null,
      href: convenenteHref(c.convenente_entity_id),
    })),
  ];

  if (positive.length === 0) {
    return {
      hasPayments: false,
      totalPositiveBrl: 0,
      nonPositiveCount,
      hiddenBeneficiaryCount: 0,
      hiddenConvenioCount,
      nodes: [],
      links: [],
      unlinkedConvenios: unlinkedShown,
      mobileBeneficiaries: [],
      mobileConvenios,
      svgWidth,
      svgHeight: 240,
    };
  }

  const author = authorNodeInfo(amendment);
  const rawNodes: SankeyNodeDatum[] = [
    {
      id: "author",
      column: 0,
      label: author.label,
      sublabel: author.sublabel,
      role: "author",
      valueBrl: totalPositiveBrl,
      isAgreementValue: false,
      paymentCount: amendment.totals.payment_count,
      href: author.href,
    },
    ...keptBeneficiaries.map((b) => {
      const role = classifyBeneficiaryRole(b);
      return {
        id: `ben:${b.entity_id}`,
        column: 1 as const,
        label: b.name,
        sublabel: b.cnpj ?? undefined,
        badge: beneficiaryRoleBadge(role),
        role,
        valueBrl: b.total_brl,
        isAgreementValue: false,
        paymentCount: b.payment_count,
        cnpj: b.cnpj,
        href: supplierHref({ cnpj: b.cnpj, supplier_id: b.supplier_id, kind: b.kind }),
      };
    }),
  ];

  if (hiddenBeneficiaryCount > 0 && tailTotalBrl > 0) {
    rawNodes.push({
      id: "ben:others",
      column: 1,
      label: `Outros ${hiddenBeneficiaryCount} beneficiários`,
      role: "others",
      valueBrl: tailTotalBrl,
      isAgreementValue: false,
      paymentCount: tailPaymentCount,
    });
  }

  const rawLinks: SankeyLinkDatum[] = keptBeneficiaries.map((b) => {
    const role = classifyBeneficiaryRole(b);
    return {
      id: `link:author->${b.entity_id}`,
      source: "author",
      target: `ben:${b.entity_id}`,
      value: b.total_brl,
      kind: role === "intermediary" || role === "aggregate" || role === "unidentified" ? "intermediary" : "payment",
      valueBrl: b.total_brl,
      isAgreementValue: false,
    };
  });

  if (hiddenBeneficiaryCount > 0 && tailTotalBrl > 0) {
    rawLinks.push({
      id: "link:author->others",
      source: "author",
      target: "ben:others",
      value: tailTotalBrl,
      kind: "payment",
      valueBrl: tailTotalBrl,
      isAgreementValue: false,
    });
  }

  // Count how many linked convênios leave each beneficiary so Col 1 -> Col 2 weights stay strictly <= Col 1 inflow.
  const outCountBySource = new Map<string, number>();
  for (const p of linkedShown) {
    outCountBySource.set(p.sourceId, (outCountBySource.get(p.sourceId) ?? 0) + 1);
  }

  linkedShown.forEach((p, idx) => {
    const convId = convenioKey(p.item, idx);
    rawNodes.push({
      id: convId,
      column: 2,
      label: `Convênio ${p.item.convenio_number}`,
      sublabel: p.item.convenente_name,
      role: "convenio",
      valueBrl: p.item.value_brl,
      isAgreementValue: true,
      convenioNumber: p.item.convenio_number,
      objectDescription: p.item.object_description,
      convenenteName: p.item.convenente_name,
      href: convenenteHref(p.item.convenente_entity_id),
    });

    const count = outCountBySource.get(p.sourceId) ?? 1;
    // Scale layout ribbon weight within the source beneficiary's payment flow so valor pactuado never inflates payment nodes.
    const layoutWeight = Math.max(1, (p.sourceBrl * 0.85) / count);
    rawLinks.push({
      id: `link:${p.sourceId}->${convId}`,
      source: p.sourceId,
      target: convId,
      value: layoutWeight,
      kind: "convenio",
      valueBrl: p.item.value_brl,
      isAgreementValue: true,
    });
  });

  const maxColCount = Math.max(1, keptBeneficiaries.length + (hiddenBeneficiaryCount > 0 ? 1 : 0), linkedShown.length);
  const svgHeight = Math.max(260, maxColCount * 72 + 44);
  const hasCol3 = linkedShown.length > 0;
  // Keep Column 1 in the center even when Column 3 has no linked convênios (e.g. Emendas Pix).
  const extentRight = hasCol3 ? svgWidth - 190 : Math.round(svgWidth * 0.54);

  const layout = sankey<SankeyNodeDatum, SankeyLinkDatum>()
    .nodeId((d) => d.id)
    .nodeAlign(sankeyLeft)
    .nodeWidth(14)
    .nodePadding(38)
    .extent([
      [16, 18],
      [extentRight, svgHeight - 18],
    ]);

  const graph = layout({
    nodes: rawNodes.map((n) => ({ ...n })),
    links: rawLinks.map((l) => ({ ...l })),
  });

  const linkPath = sankeyLinkHorizontal<SankeyNodeDatum, SankeyLinkDatum>();

  const nodes: FlowNode[] = graph.nodes.map((n) => ({
    id: n.id,
    column: n.column,
    label: n.label,
    sublabel: n.sublabel,
    badge: n.badge,
    role: n.role,
    valueBrl: n.valueBrl,
    isAgreementValue: n.isAgreementValue,
    paymentCount: n.paymentCount,
    cnpj: n.cnpj,
    href: n.href,
    convenioNumber: n.convenioNumber,
    objectDescription: n.objectDescription,
    convenenteName: n.convenenteName,
    x0: n.x0 ?? 0,
    x1: n.x1 ?? 0,
    y0: n.y0 ?? 0,
    y1: n.y1 ?? 0,
  }));

  const links: FlowLink[] = graph.links.map((l) => ({
    id: l.id,
    sourceId: resolvedNodeId(l.source),
    targetId: resolvedNodeId(l.target),
    kind: l.kind,
    path: linkPath(l) ?? "",
    width: Math.max(2, l.width ?? 2),
    valueBrl: l.valueBrl,
    isAgreementValue: l.isAgreementValue,
  }));

  return {
    hasPayments: true,
    totalPositiveBrl,
    nonPositiveCount,
    hiddenBeneficiaryCount,
    hiddenConvenioCount,
    nodes,
    links,
    unlinkedConvenios: unlinkedShown,
    mobileBeneficiaries,
    mobileConvenios,
    svgWidth,
    svgHeight,
  };
}
