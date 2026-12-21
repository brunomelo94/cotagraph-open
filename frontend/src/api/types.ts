// API types. The compatibility routes answer with the pre-v2 keys plus v2 fields
// (docs/architecture/api_contracts.md). One type per concept was built for both read sources (P3-4):
// pre-v2 keys are required, v2 fields optional and the UI degrades when they are absent. Since P3-7
// the API serves only v2, so the v2 fields are always present.

export type House = "camara" | "senado";
export type Role = "deputy" | "senator";

export type AmendmentType =
  | "finalidade_definida"
  | "transferencia_especial"
  | "bancada"
  | "comissao"
  | "relator";

// --- stats -------------------------------------------------------------------------------------------

export interface StatsSummary {
  total_deputies: number;
  total_beneficiaries: number;
  total_amendments_brl: number;
  total_ceap_brl: number;
  latest_amendment_year: number | null;
  last_sync_at: string | null;
  // v2 only
  total_people?: number;
  total_senators?: number;
  total_suppliers?: number;
  total_quota_brl?: number;
  quota_camara_brl?: number;
  quota_senado_brl?: number;
}

export interface TimelineAmendmentYear {
  year: number;
  by_type: Record<AmendmentType, number>;
  total_brl: number;
  last_month: string | null;
  partial: boolean;
}

export interface TimelineQuotaYear {
  year: number;
  camara_brl: number;
  senado_brl: number;
  total_brl: number;
  last_month: number | null;
  partial: boolean;
}

export interface StatsTimeline {
  amendment_years: TimelineAmendmentYear[];
  quota_years: TimelineQuotaYear[];
}

export type PeerMetric = "amendments" | "quota" | "total";
export type PeerPeriod = "all" | "active";

export interface PeerPoint {
  person_id: number;
  name: string;
  party: string | null;
  uf: string | null;
  brl: number;
}

export interface PeerDistribution {
  person_id: number;
  name: string;
  house: House;
  metric: PeerMetric;
  period: PeerPeriod;
  person_is_active: boolean;
  scope_count: number;
  min_brl: number;
  p25_brl: number;
  median_brl: number;
  p75_brl: number;
  p90_brl: number;
  max_brl: number;
  person_brl: number;
  percentile: number;
  ratio_to_median: number | null;
  peers: PeerPoint[];
}

// --- people (Parlamentares) --------------------------------------------------------------------------

/** A row of the Parlamentares list. Legacy: `GET /deputies`; v2: `GET /people`. */
export interface Deputy {
  camara_id: number | null;
  name: string;
  party: string | null;
  state: string | null;
  photo_url: string | null;
  total_amendments_brl: number;
  // v2 only
  person_id?: number;
  entity_id?: string;
  role?: Role;
  house?: House;
  houses?: House[];
  uf?: string | null;
  total_quota_brl?: number;
}

export interface PaginatedDeputies {
  total: number;
  items: Deputy[];
}

export interface Mandate {
  house: House;
  role: Role;
  legislature: number;
  party: string | null;
  uf: string | null;
  start_date: string | null;
  end_date: string | null;
  display_name: string | null;
}

export interface AuthorRef {
  author_id: number;
  entity_id: string;
  kind: string;
  house: House | null;
  siop_code: string | null;
}

/** A person profile. Legacy: `GET /deputies/{camara_id}`; v2: `GET /people/{id}` (and the same URL). */
export interface DeputyDetail {
  camara_id: number | null;
  name: string;
  party: string | null;
  state: string | null;
  photo_url: string | null;
  stats: {
    total_amendments_brl: number;
    total_ceap_brl: number;
    amendment_count: number;
    // v2 only
    amendment_payment_count?: number;
    total_quota_brl?: number;
    quota_camara_brl?: number;
    quota_senado_brl?: number;
    total_brl?: number;
  };
  // v2 only
  person_id?: number;
  entity_id?: string;
  role?: Role;
  house?: House;
  houses?: House[];
  uf?: string | null;
  mandates?: Mandate[];
  authors?: AuthorRef[];
}

// --- amendments --------------------------------------------------------------------------------------

export interface Amendment {
  amendment_code: string;
  beneficiary_name: string;
  beneficiary_cnpj: string | null;
  amount_brl: number;
  year: number;
  amendment_type: string | null;
  // v2 only
  amendment_year?: number;
  type?: AmendmentType;
  author_id?: number;
  author_kind?: string;
  house?: House | null;
  supplier_id?: number;
  beneficiary_entity_id?: string;
  beneficiary_kind?: string;
  payment_count?: number;
  /** Convênios of the whole amendment (same on each of its rows). */
  convenio_count?: number;
}

export interface YearTotal {
  year: number;
  total_brl: number;
  payment_count: number;
}

export interface TypeTotal {
  type: AmendmentType;
  amendment_type: string;
  total_brl: number;
  payment_count: number;
}

/** `GET /api/v1/amendments/{code}` (ADR-023 §5): one amendment with its convênios and official-portal links. */
export interface AmendmentAuthorRef {
  author_id: number;
  entity_id: string;
  kind: string;
  name: string;
  person_id: number | null;
  person_entity_id: string | null;
  pending_identification: boolean;
}

export interface AmendmentBeneficiary {
  supplier_id: number;
  entity_id: string;
  name: string;
  cnpj: string | null;
  kind: string;
  total_brl: number;
  payment_count: number;
  links: { portal: string | null };
}

export interface ConvenioItem {
  convenio_number: string;
  convenente_name: string;
  /** Set only when the convenente name matched one of this amendment's beneficiaries. */
  convenente_entity_id: string | null;
  object_description: string | null;
  published_date: string | null;
  /** Valor pactuado (agreement value), not a payment. */
  value_brl: number;
  type: AmendmentType;
  links: { portal: string | null; transferegov: string | null };
}

export interface AmendmentDetail {
  code: string;
  synthetic_code: boolean;
  year: number;
  type: AmendmentType;
  amendment_type: string;
  number: string | null;
  function: string | null;
  subfunction: string | null;
  locality: string | null;
  author: AmendmentAuthorRef;
  totals: {
    total_brl: number;
    payment_count: number;
    first_month: string | null;
    last_month: string | null;
    by_year: YearTotal[];
  };
  beneficiaries: AmendmentBeneficiary[];
  convenios: ConvenioItem[];
  links: { portal_amendment: string | null };
}

export interface PaginatedAmendments {
  total: number;
  items: Amendment[];
  // v2 only: server-side summaries over the same filters
  total_brl?: number;
  by_year?: YearTotal[];
  by_type?: TypeTotal[];
}

// --- quota (Cota parlamentar) --------------------------------------------------------------------------

export interface CeapByCategory {
  category: string | null;
  total_brl: number;
  count: number;
  house?: House; // v2 only: the houses' own category labels differ
}

export interface CeapSupplier {
  name: string;
  cnpj: string | null;
  total_brl: number;
  count: number;
  // v2 only
  supplier_id?: number;
  entity_id?: string;
  kind?: string;
}

export interface HouseTotal {
  house: House;
  total_brl: number;
  count: number;
}

export interface DeputyCeapData {
  total_brl: number;
  by_category: CeapByCategory[];
  top_suppliers: CeapSupplier[];
  // v2 only
  quota_camara_brl?: number;
  quota_senado_brl?: number;
  by_house?: HouseTotal[];
}

// --- authors (v2 only) ---------------------------------------------------------------------------------

export interface AuthorDetail {
  author_id: number;
  entity_id: string;
  kind: string;
  name: string;
  siop_code: string | null;
  uf: string | null;
  house: House | null;
  person_id: number | null;
  person_entity_id: string | null;
  pending_identification: boolean;
  stats: { total_amendments_brl: number; amendment_count: number; amendment_payment_count: number };
}

// --- companies / suppliers -----------------------------------------------------------------------------

export type CompanyProfile = {
  cnpj: string | null;
  name: string;
  entity_id: string;
  // true/false: a definite Neo4j lookup result. null: the lookup failed
  // (e.g. Neo4j was unavailable) and the answer is unknown -- distinct
  // from a confirmed `false`, do not treat it as "not in graph".
  in_graph: boolean | null;
  amendment_brl: number;
  ceap_brl: number;
  total_brl: number;
  payer_count: number;
  is_shared: boolean;
  by_year: { year: number; amendment_brl: number; ceap_brl: number }[];
  // v2 only
  supplier_id?: number;
  kind?: string;
  uf?: string | null;
  municipality?: string | null;
  graph_eligible?: boolean;
  quota_brl?: number;
  quota_camara_brl?: number;
  quota_senado_brl?: number;
  amendment_payer_count?: number;
  quota_payer_count?: number;
  amendment_types?: string[];
  registry?: RegistryCard | null; // the Receita Federal registry card (ADR-028); null: no registry row
};

/** The Receita Federal registry card of a supplier (`supplier_registry`); a mirror of the backend `RegistryCard`. */
export type RegistryCard = {
  legal_name: string;
  legal_nature_code: string | null;
  legal_nature: string | null;
  share_capital_brl: number | null;
  company_size: string | null;
  is_headquarters: boolean | null;
  registration_status: string | null;
  registration_status_date: string | null; // ISO date
  opening_date: string | null; // ISO date
  cnae_main_code: string | null;
  cnae_main: string | null;
  cnae_secondary_codes: string[];
  uf: string | null;
  municipality: string | null;
  snapshot: string; // release month, "YYYY-MM"
};

export type PartnerKind = "legal_entity" | "natural_person" | "foreign";

/** One QSA partner as the Receita publishes it: a natural person's `document` is the masked `***123456**`. */
export type Partner = {
  kind: PartnerKind;
  name: string;
  document: string | null;
  qualification: string | null;
  entry_date: string | null; // ISO date
};

export type PartnersResponse = { total: number; snapshot: string | null; items: Partner[] };

export type PayerType = "person" | "author" | "holder";

export type CompanyPayer = {
  camara_id: number | null;
  name: string;
  party: string | null;
  state: string | null;
  amendment_brl: number;
  ceap_brl: number;
  total_brl: number;
  // v2 only
  payer_type?: PayerType;
  entity_id?: string | null;
  person_id?: number | null;
  author_id?: number | null;
  role?: Role | null;
  author_kind?: string | null;
  house?: House | null;
  uf?: string | null;
  quota_brl?: number;
  photo_url?: string | null; // a person payer's official photo
};

export type CompanyPayersResponse = { total: number; items: CompanyPayer[] };

// --- search ------------------------------------------------------------------------------------------

export type SearchItem = {
  // legacy: deputy | company. v2: person | author (non-person authors) | company | supplier (no CNPJ)
  type: "deputy" | "person" | "author" | "company" | "supplier";
  entity_id: string;
  id: string;
  name: string;
  subtitle: string;
  total_brl: number;
  camara_id?: number | null;
  photo_url?: string | null; // a person's official photo
};

export type SearchResponse = { query: string; items: SearchItem[] };

// --- graph ---------------------------------------------------------------------------------------------

export interface GraphNode {
  data: {
    id: string;
    label: string;
    type: string;
    [key: string]: unknown;
  };
}

export interface GraphEdge {
  data: {
    id: string;
    source: string;
    target: string;
    type: string;
    [key: string]: unknown;
  };
}

// GET /api/v1/graph/expand/{entity_id} — bounded per-neighbour expansion.
// Edges are aggregated per (neighbour, edge type) rather than one per
// relationship, and the response reports how much was left out (`truncated`,
// `total_neighbours`) instead of silently capping.
export interface ExpandEdge {
  data: {
    id: string;
    source: string;
    target: string;
    type: string;
    value_brl: number;
    edge_count: number;
    [key: string]: unknown;
  };
}

export interface ExpandResponse {
  center: string;
  nodes: GraphNode[];
  edges: ExpandEdge[];
  truncated: boolean;
  total_neighbours: number;
}

export interface TopSpender {
  camara_id: number | null;
  name: string;
  party: string | null;
  state: string | null;
  total_brl: number;
  graph_id: string;
  // v2 only
  node_type?: "person" | "collective_author";
  person_id?: number | null;
  author_id?: number | null;
  role?: Role | null;
  kind?: string | null;
  uf?: string | null;
  photo_url?: string | null; // a person's official photo
}

export interface TopSpendersResponse {
  items: TopSpender[];
}

export interface SelectedNodeInfo {
  node: GraphNode["data"];
  allEdges: GraphEdge["data"][];
  allNodes: GraphNode[];
}

// --- data profile (v2 only; GET /meta/data-profile, 404 under legacy) -------------------------------------

export interface AmendmentPeriod {
  type: AmendmentType;
  first_month: string;
  last_month: string;
  years: number[];
}

export interface QuotaPeriod {
  house: House;
  first_year: number;
  last_year: number;
  years: number[];
}

export interface DataProfile {
  profile: string | null;
  profiles: string[];
  amendment_types: AmendmentType[];
  amendment_years: number[];
  amendment_periods: AmendmentPeriod[];
  quota_periods: QuotaPeriod[];
  sources: unknown[];
  graph_profile: string | null;
  /** Calendar years the graph is limited to (rolling window); null = every year. Other pages are never windowed. */
  graph_window_years: number[] | null;
}

// --- indicators (v2 only; GET /indicators…, journalism plan A6/A7, ADR-024) ----------------------------------

export type LegalNatureGroup = "for_profit" | "nonprofit" | "public" | "unknown";
export type IndicatorAuthorKind = "person" | "bancada" | "comissao" | "relator";

/** The filters of `GET /indicators/{code}`, in the API's names (an indicator lists the ones it supports). */
export interface IndicatorFilters {
  legal_nature_group?: LegalNatureGroup;
  author_kind?: IndicatorAuthorKind;
  house?: House;
  uf?: string;
  party?: string;
  year?: number;
  min_brl?: number;
}

export interface IndicatorThreshold {
  label: string;
  value: number;
  unit: "brl" | "pct" | "count";
}

export interface IndicatorSummary {
  code: string;
  title: string;
  grain: string;
  formula: string;
  ranked_by: string;
  thresholds: IndicatorThreshold[];
  /** Names (of `IndicatorFilters`) of the filters this indicator supports. */
  filters: string[];
  /** Rows carry one payment `year`; otherwise `years` spans the loaded period. */
  has_year: boolean;
  row_count: number;
  sources: string[];
  disclaimer: string;
}

export interface IndicatorCatalogue {
  disclaimer: string;
  indicators: IndicatorSummary[];
}

export interface IndicatorSupplierRef {
  entity_id: string;
  name: string;
  cnpj: string | null;
  kind: string;
}

export interface IndicatorPayerRef {
  entity_id: string;
  name: string;
  kind: string;
}

export interface IndicatorRow {
  row_key: string;
  rank: number;
  year: number | null;
  years: number[] | null;
  legal_nature_group: LegalNatureGroup;
  supplier: IndicatorSupplierRef;
  payer: IndicatorPayerRef | null;
  payers: IndicatorPayerRef[];
  supplier_uf: string | null;
  author_uf: string | null;
  party: string | null;
  house: House | null;
  houses: House[] | null;
  measure_brl: number;
  total_brl: number;
  top_brl: number | null;
  share_pct: number | null;
  payer_count: number | null;
  beneficiary_count: number | null;
  year_count: number | null;
  amendment_brl: number | null;
  quota_brl: number | null;
  /** `inicio_recente` only (ISO dates; null for the other indicators). */
  opening_date: string | null;
  /** `inicio_recente` and `dirigente_comum`: first day of the month of the first payment (ISO date). */
  first_payment_month: string | null;
  days_to_first_payment: number | null;
  /** `dirigente_comum` only (ADR-031): every entity of the set, the first is `supplier`; empty for the others. */
  entities: IndicatorGroupEntity[];
  entity_count: number | null;
  /** Shared QSA members that pass the timeline gate: a count, never a name or a document. */
  partner_count: number | null;
  payment_path: IndicatorPaymentPath | null;
}

/** How the money reached an entity of `dirigente_comum`: an amendment naming it (convênio) or a federal body's own supplier. */
export type IndicatorPaymentPath = "convenio" | "direto" | "misto";

export interface IndicatorGroupEntity {
  supplier: IndicatorSupplierRef;
  legal_nature_group: LegalNatureGroup;
  supplier_uf: string | null;
  /** The parliamentarian's signed payments to the entity, every loaded year. */
  paid_brl: number;
  /** That money over all the amendment money the entity received. */
  share_pct: number | null;
  payment_path: "convenio" | "direto";
}

export interface IndicatorPage {
  code: string;
  title: string;
  disclaimer: string;
  total: number;
  items: IndicatorRow[];
}
