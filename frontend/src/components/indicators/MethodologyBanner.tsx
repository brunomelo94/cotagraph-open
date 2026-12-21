import { DISCLAIMER_CLAUSE, DISCLAIMER_PT } from "@/lib/labels";

/**
 * The mandatory methodological disclaimer (ADR-024 §7). It is part of the page, not an overlay: no close
 * button, no "don't show again", no collapse — the indicators are never shown without it. The full text
 * is the methodology doc's, verbatim; the clause that says what the indicators are not is set in bold.
 */
export function MethodologyBanner() {
  const [before, after] = DISCLAIMER_PT.split(DISCLAIMER_CLAUSE);
  return (
    <aside
      role="note"
      aria-label="Aviso legal e metodológico"
      data-testid="methodology-banner"
      className="rounded-md border border-ink bg-surface p-4"
    >
      <p className="text-body">
        <strong className="font-bold">{before.slice(0, before.indexOf(":") + 1)}</strong>
        {before.slice(before.indexOf(":") + 1)}
        <strong className="font-bold">{DISCLAIMER_CLAUSE}</strong>
        {after}
      </p>
    </aside>
  );
}

/**
 * The short form that travels with one indicator's detail and table: it repeats the clause of the
 * disclaimer verbatim and points to the full text at the top of the page.
 */
export function MethodologyReminder() {
  return (
    <p data-testid="methodology-reminder" className="text-caption">
      Padrão estatístico: <strong className="font-bold">{DISCLAIMER_CLAUSE}</strong>. O aviso legal e metodológico
      completo está no topo desta página e no arquivo LEIA-ME que acompanha cada CSV.
    </p>
  );
}
