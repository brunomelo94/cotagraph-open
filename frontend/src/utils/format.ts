export function formatCurrency(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
    notation: "compact",
    maximumFractionDigits: 1,
  }).format(value);
}

export function formatCurrencyFull(value: number): string {
  return new Intl.NumberFormat("pt-BR", {
    style: "currency",
    currency: "BRL",
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  }).format(value);
}

export function formatNumber(value: number): string {
  return new Intl.NumberFormat("pt-BR").format(value);
}

export function formatDate(date: Date): string {
  return new Intl.DateTimeFormat("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

/** "MANUTENÇÃO DE ESCRITÓRIO DE APOIO À ATIVIDADE PARLAMENTAR." → "Manutenção de escritório de apoio à atividade parlamentar" */
export function sentenceCase(raw: string): string {
  const s = raw.trim().replace(/\.+$/, "").toLocaleLowerCase("pt-BR");
  return s.charAt(0).toLocaleUpperCase("pt-BR") + s.slice(1);
}

export function formatCnpj(raw: string): string {
  const d = String(raw).replace(/\D/g, "");
  if (d.length === 14) {
    return d.replace(/^(\d{2})(\d{3})(\d{3})(\d{4})(\d{2})$/, "$1.$2.$3/$4-$5");
  }
  return raw;
}

export function partyUf(party?: string | null, state?: string | null): string {
  const parts = [party, state].filter((p) => p && p.trim().length > 0);
  return parts.join("-");
}

/** "2026-02-01" → "01/02/2026" (date-only strings must not go through Date: timezone shifts the day). */
export function formatIsoDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : iso;
}

/**
 * A QSA partner's document exactly as the Receita Federal publishes it (ADR-028 §6, Q1 option A): the mask
 * `***123456**` of a natural person or foreign partner shows as `***.123.456-**`, a legal entity's CNPJ (14
 * digits) or CNPJ root (8 digits) is formatted. Anything else, notably a complete CPF, returns null so it can
 * never reach the screen even if an API ever sent it.
 */
export function formatPartnerDocument(kind: string, raw: string | null | undefined): string | null {
  if (!raw) return null;
  if (kind === "legal_entity") {
    if (/^\d{14}$/.test(raw)) return formatCnpj(raw);
    return /^\d{8}$/.test(raw) ? raw.replace(/^(\d{2})(\d{3})(\d{3})$/, "$1.$2.$3") : null;
  }
  const mask = /^\*\*\*(\d{3})(\d{3})\*\*$/.exec(raw);
  return mask ? `***.${mask[1]}.${mask[2]}-**` : null;
}

/** A release month "2026-10" → "10/2026"; anything else is shown as is. */
export function formatSnapshot(snapshot: string): string {
  const m = /^(\d{4})-(\d{2})$/.exec(snapshot);
  return m ? `${m[2]}/${m[1]}` : snapshot;
}

/** Share capital with cents: "R$ 150.000,50" (the compact formats round away what a registry card states). */
export function formatCapital(value: number): string {
  return new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" }).format(value).replace(/\u00a0/g, " ");
}
