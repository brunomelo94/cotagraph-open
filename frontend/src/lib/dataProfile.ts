// Copy and filter values derived from the data profile (GET /meta/data-profile, v2 only), never from
// hard-coded years or types (ADR-019, ADR-022 §2).
import type { AmendmentType, DataProfile } from "@/api/types";
import { CEAP_YEARS } from "@/constants/years";
import { amendmentTypeLabel } from "@/lib/labels";

/** Distinct, ascending quota years across houses; the legacy fallback when there is no profile. */
export function quotaYears(profile: DataProfile | null): number[] {
  if (!profile) return CEAP_YEARS;
  const years = new Set<number>();
  for (const period of profile.quota_periods) for (const y of period.years) years.add(y);
  return [...years].sort((a, b) => a - b);
}

/** "2025", "2022–2025" for contiguous years, "2020, 2022" otherwise. */
export function formatYears(years: number[]): string {
  const sorted = [...new Set(years)].sort((a, b) => a - b);
  if (sorted.length === 0) return "";
  if (sorted.length === 1) return String(sorted[0]);
  const contiguous = sorted.every((y, i) => i === 0 || y === sorted[i - 1] + 1);
  return contiguous ? `${sorted[0]}–${sorted[sorted.length - 1]}` : sorted.join(", ");
}

const FULL_TYPES: AmendmentType[] = [
  "finalidade_definida",
  "transferencia_especial",
  "bancada",
  "comissao",
  "relator",
];

/** Types the deployment does not load. Empty for a full load. */
export function missingAmendmentTypes(profile: DataProfile | null): AmendmentType[] {
  if (!profile) return [];
  return FULL_TYPES.filter((t) => !profile.amendment_types.includes(t));
}

/** One sentence on which period of data this deployment holds, or null when unknown (legacy). */
export function periodNote(profile: DataProfile | null): string | null {
  if (!profile) return null;
  const parts: string[] = [];
  const amendmentYears = formatYears(profile.amendment_years);
  if (amendmentYears) parts.push(`emendas de ${amendmentYears}`);
  const quota = formatYears(quotaYears(profile));
  if (quota) parts.push(`cota parlamentar de ${quota}`);
  return parts.length ? `Dados carregados: ${parts.join("; ")}.` : null;
}

/** A partial-data warning for amendment lists, or null when every type is loaded. */
export function amendmentProfileNote(profile: DataProfile | null): string | null {
  const missing = missingAmendmentTypes(profile);
  if (missing.length === 0) return null;
  const loaded = profile!.amendment_types.map(amendmentTypeLabel).join(", ");
  return `Este ambiente carrega apenas emendas do tipo: ${loaded || "nenhum"}. Os totais de emendas podem ser menores que os da fonte.`;
}

/** Which year(s) the graph shows when it is windowed, or null for a graph with every year / unknown. */
export function graphWindowNote(years: number[] | null | undefined): string | null {
  if (!years || years.length === 0) return null;
  const label = years.length === 1 ? `o ano de ${years[0]}` : `os anos de ${formatYears(years)}`;
  return `O grafo mostra apenas ${label}. Busca, totais e as demais páginas incluem todos os anos carregados.`;
}

/** What the active graph projection leaves out, or null for the full projection / unknown. */
export function graphProfileNote(graphProfile: string | null | undefined): string | null {
  switch (graphProfile) {
    case "pix":
      return "Perfil do grafo «pix»: só ligações de emendas do tipo Transferência especial.";
    case "free_tier":
      return "Perfil do grafo «free_tier»: as emendas aparecem só quando o par (autor → beneficiário) soma R$ 1 milhão ou mais, ou é do tipo Transferência especial. Totais do grafo podem ser menores que os das fichas.";
    default:
      return null;
  }
}
