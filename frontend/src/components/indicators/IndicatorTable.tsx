import { Link } from "react-router-dom";
import type { IndicatorRow } from "@/api/types";
import {
  CSV_EVIDENCE_LABEL,
  XLSX_EVIDENCE_LABEL,
  evidenceCsvUrl,
  evidenceReadmeUrl,
  evidenceXlsxUrl,
  formatShare,
  payerRefHref,
} from "@/lib/indicators";
import { formatYears } from "@/lib/dataProfile";
import { houseShortLabel, legalNatureGroupLabel, paymentPathLabel, supplierEntityHref } from "@/lib/labels";
import { formatIsoDate, partyUf } from "@/utils/format";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { DownloadButton } from "@/components/indicators/DownloadButton";

type Col = Column<IndicatorRow>;

const rank: Col = { id: "rank", header: "#", kind: "number", value: (r) => r.rank };
const year: Col = { id: "year", header: "Ano", kind: "text", value: (r) => (r.year === null ? null : String(r.year)) };
const years: Col = { id: "years", header: "Anos com pagamento", kind: "text", value: (r) => (r.years?.length ? formatYears(r.years) : null) };
const money = (id: string, header: string, pick: (r: IndicatorRow) => number | null): Col => ({ id, header, kind: "money", value: pick });
const count = (id: string, header: string, pick: (r: IndicatorRow) => number | null): Col => ({ id, header, kind: "number", value: pick });
const share: Col = { id: "share", header: "Parcela", kind: "text", value: (r) => formatShare(r.share_pct) || null };

const supplier = (header: string): Col => ({
  id: "supplier",
  header,
  kind: "link",
  value: (r) => r.supplier.name,
  href: (r) => supplierEntityHref(r.supplier.entity_id),
});
const cnpj: Col = { id: "cnpj", header: "CNPJ", kind: "cnpj", value: (r) => r.supplier.cnpj };
const nature: Col = { id: "nature", header: "Natureza jurídica", kind: "text", value: (r) => legalNatureGroupLabel(r.legal_nature_group) };
const supplierUf: Col = { id: "supplier_uf", header: "UF do fornecedor", kind: "text", value: (r) => r.supplier_uf };
const payer = (header: string): Col => ({
  id: "payer",
  header,
  kind: "link",
  value: (r) => r.payer?.name ?? null,
  href: (r) => payerRefHref(r.payer?.entity_id),
});
const authorParty: Col = { id: "party", header: "Partido-UF", kind: "text", value: (r) => partyUf(r.party, r.author_uf) || null };

/** The parliamentarians of a shared quota supplier: several links in one cell. */
const payers: Col = {
  id: "payers",
  header: "Parlamentares",
  kind: "text",
  value: (r) => (r.payers.length ? r.payers.map((p) => p.name).join("; ") : null),
  render: (r) => (
    <ul className="flex flex-col gap-1">
      {r.payers.map((p) => (
        <li key={p.entity_id}>
          <Link to={payerRefHref(p.entity_id)} className="font-bold text-amendment">{p.name}</Link>
        </li>
      ))}
    </ul>
  ),
};

/** `inicio_recente`: the registry's opening date and the month of the first payment (`mm/aaaa`). */
const openingDate: Col = {
  id: "opening",
  header: "Início de atividade",
  kind: "text",
  value: (r) => (r.opening_date ? formatIsoDate(r.opening_date) : null),
};
const firstPaymentMonth: Col = {
  id: "first_payment",
  header: "Mês do primeiro pagamento",
  kind: "text",
  value: (r) => (r.first_payment_month ? formatIsoDate(r.first_payment_month).slice(3) : null),
};

/** `dirigente_comum`: every entity of the set, each with the parliamentarian's share of what it received and how it was paid. */
const entities: Col = {
  id: "entities",
  header: "Entidades (parcela do parlamentar · caminho)",
  kind: "text",
  value: (r) => (r.entities.length ? r.entities.map((e) => e.supplier.name).join("; ") : null),
  render: (r) => (
    <ul className="flex flex-col gap-1">
      {r.entities.map((e) => (
        <li key={e.supplier.entity_id}>
          <Link to={supplierEntityHref(e.supplier.entity_id)} className="font-bold text-amendment">{e.supplier.name}</Link>
          <span className="text-muted-foreground">
            {" · "}<span className="whitespace-nowrap">{formatShare(e.share_pct) || "—"}</span>{" · "}{paymentPathLabel(e.payment_path)}
          </span>
        </li>
      ))}
    </ul>
  ),
};
const paymentPath: Col = { id: "payment_path", header: "Caminho do pagamento", kind: "text", value: (r) => paymentPathLabel(r.payment_path) || null };

const houses: Col = {
  id: "houses",
  header: "Casas",
  kind: "text",
  value: (r) => (r.houses?.length ? r.houses.map(houseShortLabel).join(" e ") : null),
};

/** Per-indicator columns (docs/data/indicators_methodology.md): who, how much, and the measure the list is ranked by. */
function columnsFor(code: string, hasYear: boolean): Col[] {
  const period = hasYear ? year : years;
  switch (code) {
    case "sobreposicao":
      return [rank, supplier("Fornecedor"), cnpj, nature, supplierUf, money("amendment", "Emendas", (r) => r.amendment_brl),
        money("quota", "Cota parlamentar", (r) => r.quota_brl), count("payers", "Pagadores da cota", (r) => r.payer_count),
        money("total", "Total", (r) => r.total_brl)];
    case "autor_unico":
      return [rank, period, supplier("Fornecedor"), cnpj, nature, supplierUf, payer("Principal autor"), authorParty, share,
        money("top", "Valor do principal autor", (r) => r.top_brl), count("payers", "Autores distintos", (r) => r.payer_count),
        money("total", "Total de emendas no ano", (r) => r.total_brl)];
    case "concentracao_autor":
      return [rank, period, payer("Parlamentar"), authorParty, supplier("Principal beneficiário"), cnpj, share,
        money("top", "Valor do principal beneficiário", (r) => r.top_brl),
        count("beneficiaries", "Beneficiários no ano", (r) => r.beneficiary_count), money("total", "Total de emendas no ano", (r) => r.total_brl)];
    case "concentracao_coletiva":
      return [rank, period, supplier("Ente público"), cnpj, supplierUf, payer("Principal autor coletivo"), share,
        money("top", "Valor do principal autor", (r) => r.top_brl), count("payers", "Autores distintos", (r) => r.payer_count),
        money("total", "Total de emendas no ano", (r) => r.total_brl)];
    case "cota_compartilhada":
      return [rank, period, supplier("Fornecedor"), cnpj, supplierUf, payers, { ...authorParty, header: "UF dos parlamentares", value: (r) => r.author_uf },
        houses, money("total", "Total da cota no ano", (r) => r.total_brl)];
    case "fora_da_uf":
      return [rank, period, payer("Parlamentar"), authorParty, supplier("Fornecedor"), cnpj, nature, supplierUf,
        money("total", "Valor pago fora da UF no ano", (r) => r.total_brl)];
    case "recorrencia":
      return [rank, payer("Autor"), authorParty, supplier("Beneficiário"), cnpj, nature, years,
        count("year_count", "Anos distintos", (r) => r.year_count), money("total", "Total pago no período", (r) => r.total_brl)];
    case "inicio_recente":
      return [rank, supplier("Fornecedor"), cnpj, nature, supplierUf, openingDate, firstPaymentMonth,
        count("days", "Dias até o primeiro pagamento", (r) => r.days_to_first_payment),
        money("amendment", "Emendas nos primeiros 12 meses", (r) => r.amendment_brl),
        money("quota", "Cota parlamentar nos primeiros 12 meses", (r) => r.quota_brl),
        count("payers", "Pagadores", (r) => r.payer_count), money("total", "Total nos primeiros 12 meses", (r) => r.total_brl)];
    case "dirigente_comum":
      return [rank, payer("Parlamentar"), authorParty, entities,
        count("partners", "Pessoas do QSA em comum", (r) => r.partner_count),
        { ...share, header: "Menor parcela do parlamentar" }, paymentPath, years,
        money("total", "Total pago pelo parlamentar às entidades", (r) => r.total_brl)];
    default:
      return [rank, period, supplier("Fornecedor"), cnpj, nature, money("total", "Total", (r) => r.total_brl)];
  }
}

/** Who the evidence of a row is about, for the screen-reader text of its buttons. */
function evidenceSubject(r: IndicatorRow): string {
  return r.entities.length > 1 && r.payer ? `${r.payer.name} e ${r.entities.length} entidades` : r.supplier.name;
}

/** One row's evidence as an Excel or CSV download (the payments the indicator summed, with their source lines) and its LEIA-ME. */
function evidenceColumn(code: string): Col {
  return {
    id: "evidence",
    header: "Evidências",
    kind: "text",
    value: (r) => r.row_key,
    render: (r) => (
      <div className="flex flex-col items-start">
        <DownloadButton
          variant="link"
          path={evidenceXlsxUrl(code, r.row_key)}
          label={XLSX_EVIDENCE_LABEL}
          hidden={`de ${evidenceSubject(r)}`}
          fallbackName={`cotagraph_evidencias_${code}.xlsx`}
        />
        <DownloadButton
          variant="link"
          path={evidenceCsvUrl(code, r.row_key)}
          label={CSV_EVIDENCE_LABEL}
          hidden={`de ${evidenceSubject(r)}`}
          fallbackName={`cotagraph_evidencias_${code}.csv`}
        />
        <DownloadButton
          variant="link"
          path={evidenceReadmeUrl(code, r.row_key)}
          label="Baixar LEIA-ME (.txt)"
          hidden={`das evidências de ${evidenceSubject(r)}`}
          fallbackName={`cotagraph_evidencias_${code}_LEIA-ME.txt`}
        />
      </div>
    ),
  };
}

export function IndicatorTable({ code, title, hasYear, rows }: {
  code: string; title: string; hasYear: boolean; rows: IndicatorRow[];
}) {
  return (
    <DataTable
      caption={`Indicador: ${title}`}
      columns={[...columnsFor(code, hasYear), evidenceColumn(code)]}
      rows={rows}
      rowKey={(r) => r.row_key}
    />
  );
}
