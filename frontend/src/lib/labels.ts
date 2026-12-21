// pt-BR labels and canonical links for the domain terms of docs/architecture/domain_model.md.
// One home for every "what do we call it / where does it live" decision, so a deputy is never
// labelled a senator (or the reverse) by a page that copy-pasted a string.
import { formatSnapshot } from "../utils/format";
import type { AmendmentType, House, IndicatorAuthorKind, IndicatorPaymentPath, LegalNatureGroup, Role } from "@/api/types";

/** "Deputado(a) federal" / "Senador(a)"; "Parlamentar" when the role is unknown (legacy read source). */
export function roleLabel(role: Role | null | undefined): string {
  if (role === "deputy") return "Deputado(a) federal";
  if (role === "senator") return "Senador(a)";
  return "Parlamentar";
}

export function houseLabel(house: House): string {
  return house === "camara" ? "Câmara dos Deputados" : "Senado Federal";
}

export function houseShortLabel(house: House): string {
  return house === "camara" ? "Câmara" : "Senado";
}

/** "Câmara e Senado" for a person who held mandates in both houses; "" for zero or one house. */
export function crossHouseLabel(houses: House[] | undefined): string {
  if (!houses || houses.length < 2) return "";
  return houses.map(houseShortLabel).join(" e ");
}

export const AMENDMENT_TYPE_LABELS: Record<AmendmentType, string> = {
  finalidade_definida: "Individual · Finalidade definida",
  transferencia_especial: "Individual · Transferência especial",
  bancada: "Bancada",
  comissao: "Comissão",
  relator: "Relator",
};

export function amendmentTypeLabel(type: string | null | undefined): string {
  if (!type) return "—";
  return AMENDMENT_TYPE_LABELS[type as AmendmentType] ?? type;
}

const AUTHOR_KIND_LABELS: Record<string, string> = {
  deputy: "Deputado(a) federal",
  senator: "Senador(a)",
  person_unresolved: "Autor pendente de identificação",
  bancada: "Bancada estadual",
  comissao: "Comissão",
  relator: "Relator-geral",
  unknown: "Autor não classificado",
};

export function authorKindLabel(kind: string | null | undefined): string {
  if (!kind) return "Autor de emendas";
  return AUTHOR_KIND_LABELS[kind] ?? "Autor de emendas";
}

const SUPPLIER_KIND_LABELS: Record<string, string> = {
  company: "Empresa",
  public_entity: "Ente público",
  airline_no_cnpj: "Empresa aérea (sem CNPJ)",
};

export function supplierKindLabel(kind: string | null | undefined): string {
  if (!kind) return "Empresa";
  return SUPPLIER_KIND_LABELS[kind] ?? "Fornecedor";
}

// --- Receita Federal registry and QSA (ADR-028) --------------------------------------------------------

const PARTNER_KIND_LABELS: Record<string, string> = {
  natural_person: "Pessoa física",
  legal_entity: "Pessoa jurídica",
  foreign: "Sócio estrangeiro",
};

export function partnerKindLabel(kind: string | null | undefined): string {
  return (kind && PARTNER_KIND_LABELS[kind]) || "Sócio";
}

/**
 * The note shown with a natural person's document (Q1 option A): the Receita's own masked form, not Cotagraph's.
 * `snapshot` is the release month ("2026-10").
 */
export function PARTNER_DOCUMENT_NOTE(snapshot: string | null | undefined): string {
  const base =
    "CPF parcialmente ocultado pela Receita Federal; dados do cadastro público, na forma publicada pelo próprio cadastro.";
  return snapshot ? `${base} Snapshot ${formatSnapshot(snapshot)}.` : base;
}

export const PARTNER_EMPTY_STATE =
  "Nenhum sócio consta nos dados carregados do cadastro (órgãos públicos não têm quadro societário).";

/** Section titles and field labels of the registry card; one list so the wording test covers all of them. */
export const REGISTRY_COPY = {
  title: "Cadastro na Receita Federal",
  partnersTitle: "Quadro societário (QSA)",
  partnersCaption: "Sócios e administradores desta empresa",
  openingDate: "Início de atividade",
  shareCapital: "Capital social",
  size: "Porte",
  status: "Situação cadastral",
  legalNature: "Natureza jurídica",
  mainActivity: "Atividade principal (CNAE)",
  legalName: "Razão social",
  location: "Município-UF",
  establishment: "Estabelecimento",
  headquarters: "Matriz",
  branchNote: "O CNPJ desta empresa é de uma filial; a data de início de atividade é a da matriz.",
  source: "Fonte: Receita Federal do Brasil, Dados Abertos do CNPJ.",
  partnersIntro:
    "Quadro de Sócios e Administradores (QSA) como publicado pela Receita Federal; a qualificação indica se a pessoa é sócia, administradora ou ambas.",
  colName: "Nome",
  colKind: "Tipo",
  colQualification: "Qualificação",
  colEntry: "Entrada na sociedade",
  colDocument: "Documento (como publicado)",
} as const;

/** Badge tone of a registration status: only "Ativa" is positive; any other situation is flagged neutrally. */
export function registrationStatusTone(status: string | null | undefined): "success" | "warning" | "neutral" {
  if (!status) return "neutral";
  return status === "Ativa" ? "success" : "warning";
}

// --- links ---------------------------------------------------------------------------------------------

/** A person's page: the canonical `/people/{id}` under v2, the legacy `/deputies/{camara_id}` otherwise. */
export function personHref(p: { person_id?: number | null; camara_id?: number | null }): string {
  if (p.person_id != null) return `/people/${p.person_id}`;
  return p.camara_id != null ? `/deputies/${p.camara_id}` : "";
}

export function authorHref(authorId: number): string {
  return `/authors/${authorId}`;
}

/**
 * A supplier's page: by CNPJ when it has one (stable public URL), else by supplier id. The aggregate of
 * individuals and unidentified suppliers are not entities to profile (CC-2), so they get no link.
 */
export function supplierHref(s: { cnpj?: string | null; supplier_id?: number | null; kind?: string }): string {
  if (s.cnpj) return `/companies/${s.cnpj}`;
  if (s.kind === "individual_aggregate" || s.kind === "unidentified") return "";
  return s.supplier_id != null ? `/suppliers/${s.supplier_id}` : "";
}

/** Where a payer row of a supplier leads: a person, a non-person author, or nowhere (quota holder label). */
export function payerHref(p: {
  payer_type?: string;
  person_id?: number | null;
  author_id?: number | null;
  camara_id?: number | null;
}): string {
  if (p.payer_type === "holder") return "";
  if (p.person_id != null) return `/people/${p.person_id}`;
  if (p.author_id != null) return authorHref(p.author_id);
  return p.camara_id != null ? `/deputies/${p.camara_id}` : "";
}

/** The profile page of an amendment beneficiary: named suppliers only (masked individuals have none). */
export function beneficiaryHref(a: {
  beneficiary_cnpj?: string | null;
  supplier_id?: number;
  beneficiary_kind?: string;
}): string {
  if (a.beneficiary_cnpj) return `/companies/${a.beneficiary_cnpj}`;
  if (a.beneficiary_kind === "airline_no_cnpj" && a.supplier_id != null) return `/suppliers/${a.supplier_id}`;
  return "";
}

/** The API's amendment code: 12-digit SIOP code or a synthetic `SI-` + 8 lower-case hex (backend `AmendmentCodePath`). */
const AMENDMENT_CODE = /^(\d{12}|SI-[0-9a-f]{8})$/;

export function isAmendmentCode(code: string | null | undefined): boolean {
  return !!code && AMENDMENT_CODE.test(code);
}

/** An amendment's page (`/emendas/:code`); "" for a code the API would refuse. */
export function amendmentHref(code: string | null | undefined): string {
  return isAmendmentCode(code) ? `/emendas/${code}` : "";
}

/**
 * A supplier's page from its API entity id (`beneficiary_{cnpj}` or `supplier_{id}`), or nowhere for any
 * other shape. Used by every list that names a supplier through an entity id (convênios, indicators).
 */
export function supplierEntityHref(entityId: string | null | undefined): string {
  if (!entityId) return "";
  const cnpj = /^beneficiary_(\d{14})$/.exec(entityId);
  if (cnpj) return `/companies/${cnpj[1]}`;
  const id = /^supplier_(\d+)$/.exec(entityId);
  return id ? `/suppliers/${id[1]}` : "";
}

/** Where a convênio's convenente leads: the supplier page of the entity id the API matched, or nowhere. */
export function convenenteHref(entityId: string | null | undefined): string {
  return supplierEntityHref(entityId);
}

/** The pt-BR copy of the external deep links (CC-3 option B; ADR-023 §5-§6). */
export const EXTERNAL_LINK_LABELS = {
  portalConvenio: "Ver no Portal da Transparência",
  transferegovConvenio: "Ver no TransfereGov",
  portalAmendment: "Ver emenda no Portal da Transparência",
  portalLegalEntity: "Ver empresa no Portal da Transparência",
  newTab: "abre em nova aba",
} as const;

export function searchItemHref(item: { type: string; id: string }): string {
  switch (item.type) {
    case "person":
      return `/people/${item.id}`;
    case "deputy":
      return `/deputies/${item.id}`;
    case "author":
      return `/authors/${item.id}`;
    case "supplier":
      return `/suppliers/${item.id}`;
    default:
      return `/companies/${item.id}`;
  }
}

/** Where a graph node's "full profile" link leads. */
export function graphNodeHref(node: { id: unknown; type: unknown; [key: string]: unknown }): string {
  const id = String(node.id);
  switch (node.type) {
    case "person":
      return `/people/${String(node.person_id ?? id.replace(/^person_/, ""))}`;
    case "collective_author":
      return authorHref(Number(node.author_id ?? id.replace(/^author_/, "")));
    case "deputy":
      return `/deputies/${String(node.camara_id ?? id.replace(/^deputy_/, ""))}`;
    case "beneficiary": {
      const cnpj = node.cnpj_cpf ?? (id.startsWith("beneficiary_") ? id.replace(/^beneficiary_/, "") : null);
      if (cnpj) return `/companies/${String(cnpj)}`;
      return node.supplier_id != null ? `/suppliers/${String(node.supplier_id)}` : "";
    }
    default:
      return "";
  }
}

// --- indicators (journalism plan A7; docs/data/indicators_methodology.md) -----------------------------------

/**
 * The mandatory methodological disclaimer, verbatim from `docs/data/indicators_methodology.md` (the one home;
 * the backend registry carries the same text). Rendered on the page and on the detail of every indicator;
 * never dismissable.
 */
export const DISCLAIMER_PT =
  "Aviso legal e metodológico: os indicadores apresentados pelo Cotagraph são métricas estatísticas calculadas " +
  "automaticamente a partir de bases públicas oficiais (Portal da Transparência/CGU, Câmara dos Deputados e " +
  "Senado Federal). A presença de um parlamentar, órgão público ou empresa nestes indicadores reflete apenas " +
  "padrões matemáticos de concentração, sobreposição ou recorrência de pagamentos públicos e não constitui " +
  "acusação, indício ou prova de irregularidade, ilegalidade ou improbidade. Toda hipótese investigativa requer " +
  "verificação documental primária e contraditório.";

/** The one clause of the disclaimer that names what the indicators are not; the only place accusatory terms may appear. */
export const DISCLAIMER_CLAUSE = "não constitui acusação, indício ou prova de irregularidade, ilegalidade ou improbidade";

export const LEGAL_NATURE_GROUPS: LegalNatureGroup[] = ["for_profit", "nonprofit", "public", "unknown"];

const LEGAL_NATURE_GROUP_LABELS: Record<LegalNatureGroup, string> = {
  for_profit: "Empresas (fins lucrativos)",
  nonprofit: "Entidades sem fins lucrativos",
  public: "Entes públicos",
  // ADR-024 §6: `unknown` is "not classified as one of the three groups", not only "not informed".
  unknown: "Outras naturezas ou não informada",
};

export function legalNatureGroupLabel(group: LegalNatureGroup | string | null | undefined): string {
  return LEGAL_NATURE_GROUP_LABELS[group as LegalNatureGroup] ?? LEGAL_NATURE_GROUP_LABELS.unknown;
}

/** `dirigente_comum` (ADR-031): how the money reached an entity (the same strings as the backend `indicator_labels`). */
export const PAYMENT_PATH_LABELS: Record<IndicatorPaymentPath, string> = {
  convenio: "Convênio",
  direto: "Pagamento direto",
  misto: "Convênio e pagamento direto",
};

export function paymentPathLabel(path: string | null | undefined): string {
  return path ? (PAYMENT_PATH_LABELS[path as IndicatorPaymentPath] ?? path) : "";
}

/** The author-kind filter of the indicators (the kind of the author side of a row). */
export const AUTHOR_KIND_FILTER_LABELS: Record<IndicatorAuthorKind, string> = {
  person: "Parlamentar",
  bancada: "Bancada estadual",
  comissao: "Comissão",
  relator: "Relator-geral",
};
