import type { RegistryCard } from "@/api/types";
import { Badge } from "@/components/ds/Badge";
import { Section } from "@/components/ds/Section";
import { REGISTRY_COPY, registrationStatusTone } from "@/lib/labels";
import { formatCapital, formatIsoDate, formatSnapshot } from "@/utils/format";

type Item = { label: string; value: React.ReactNode };

function items(card: RegistryCard): Item[] {
  const C = REGISTRY_COPY;
  const status = card.registration_status;
  const location = [card.municipality, card.uf].filter(Boolean).join("-");
  const all: (Item | null)[] = [
    { label: C.legalName, value: card.legal_name },
    { label: C.openingDate, value: card.opening_date ? formatIsoDate(card.opening_date) : null },
    {
      label: C.status,
      value: status ? (
        <span className="flex flex-wrap items-center gap-2">
          <Badge variant={registrationStatusTone(status)}>{status}</Badge>
          {card.registration_status_date && <span className="text-caption">desde {formatIsoDate(card.registration_status_date)}</span>}
        </span>
      ) : null,
    },
    { label: C.shareCapital, value: card.share_capital_brl != null ? <span className="font-mono tabular-nums">{formatCapital(card.share_capital_brl)}</span> : null },
    { label: C.size, value: card.company_size },
    { label: C.legalNature, value: card.legal_nature ? `${card.legal_nature_code ? `${card.legal_nature_code} · ` : ""}${card.legal_nature}` : null },
    {
      label: C.mainActivity,
      value: card.cnae_main ? `${card.cnae_main_code ? `${card.cnae_main_code} · ` : ""}${card.cnae_main}` : null,
    },
    { label: C.location, value: location || null },
    { label: C.establishment, value: card.is_headquarters == null ? null : card.is_headquarters ? C.headquarters : "Filial" },
  ];
  return all.filter((i): i is Item => i !== null && i.value !== null && i.value !== "");
}

/**
 * "Cadastro na Receita Federal" (journalism plan B2, ADR-028): the registry card of a supplier with a CNPJ.
 * Enrichment read beside the supplier, shown as published; the release month is always visible.
 */
export function RegistrySection({ card }: { card: RegistryCard }) {
  return (
    <Section id="cadastro-receita" title={REGISTRY_COPY.title}>
      <dl className="grid grid-cols-1 gap-x-6 gap-y-3 rounded-md border border-rule bg-surface p-4 sm:grid-cols-2 lg:grid-cols-3">
        {items(card).map(({ label, value }) => (
          <div key={label} className="flex min-w-0 flex-col gap-0.5">
            <dt className="text-label text-muted-foreground">{label}</dt>
            <dd className="text-body break-words">{value}</dd>
          </div>
        ))}
      </dl>
      {card.is_headquarters === false && <p className="text-caption">{REGISTRY_COPY.branchNote}</p>}
      <p className="text-caption">
        {REGISTRY_COPY.source} Snapshot {formatSnapshot(card.snapshot)}.
      </p>
    </Section>
  );
}
