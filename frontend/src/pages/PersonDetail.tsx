import { Suspense, lazy } from "react";
import { Link, Navigate, useLocation, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { DeputyDetail } from "@/api/types";
import { useAmendmentSummary } from "@/hooks/useAmendmentSummary";
import { useDataSource } from "@/hooks/useDataSource";
import { quotaYears, formatYears } from "@/lib/dataProfile";
import { isValidId } from "@/lib/ids";
import { crossHouseLabel, houseLabel, houseShortLabel, roleLabel } from "@/lib/labels";
import { formatCurrencyFull, formatIsoDate, formatNumber, partyUf } from "@/utils/format";
import { AmendmentsChart } from "@/components/people/AmendmentsChart";
import { AmendmentsSection } from "@/components/people/AmendmentsSection";
import { QuotaSection } from "@/components/people/QuotaSection";
import { Avatar } from "@/components/ds/Avatar";
import { Badge } from "@/components/ds/Badge";
import { DataProfileNote } from "@/components/ds/DataProfileNote";
import { DataTable } from "@/components/ds/DataTable";
import { Money } from "@/components/ds/Money";
import { PageHeader } from "@/components/ds/PageHeader";
import { NotFoundState } from "@/components/ds/NotFoundState";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { StatTile } from "@/components/ds/StatTile";

const PeerBeeswarmChart = lazy(() =>
  import("@/components/people/PeerBeeswarmChart").then((m) => ({ default: m.PeerBeeswarmChart })),
);

const actionClass = "inline-flex min-h-11 items-center rounded-md px-4 font-bold no-underline";

/** `/people/:personId` — the canonical person page (v2). */
export function PersonRoute() {
  const { personId } = useParams<{ personId: string }>();
  return <PersonPage kind="person" id={Number(personId)} />;
}

/** `/deputies/:camaraId` — compatibility URL: a Câmara id resolves to its person (ADR-022 §5, CC-1). */
export function DeputyRoute() {
  const { camaraId } = useParams<{ camaraId: string }>();
  return <PersonPage kind="deputy" id={Number(camaraId)} />;
}

function PersonPage({ kind, id }: { kind: "person" | "deputy"; id: number }) {
  const navigate = useNavigate();
  const location = useLocation();
  const { profile } = useDataSource();
  const fromGraphUrl = (location.state as { graphUrl?: string } | null)?.graphUrl;

  const valid = isValidId(id);
  const personQuery = useQuery<DeputyDetail>({
    queryKey: ["person", kind, id],
    queryFn: () => (kind === "person" ? api.people.get(id) : api.deputies.get(id)),
    enabled: valid,
  });
  const person = personQuery.data;

  // Amendments and quota are keyed by the person once known; a legacy deputy keeps its Câmara id.
  const owner = {
    personId: person?.person_id ?? (kind === "person" ? id : null),
    camaraId: kind === "deputy" ? id : (person?.camara_id ?? null),
  };
  const summary = useAmendmentSummary({ kind: "person", ...owner }, !!person);

  const notFoundLinks = (
    <>
      <Link to="/people" className="font-bold text-ink underline">
        Ver todos os parlamentares
      </Link>
      <span>ou use a busca no topo da página.</span>
    </>
  );

  if (!valid) {
    return (
      <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
        <NotFoundState title="Parlamentar não encontrado" links={notFoundLinks} />
      </div>
    );
  }

  if (kind === "deputy" && person?.person_id != null) {
    // v2: the old URL redirects to the canonical person page (keeps the graph "back" state).
    return <Navigate to={`/people/${person.person_id}`} replace state={location.state} />;
  }

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <QueryState
        query={personQuery}
        notFoundTitle="Parlamentar não encontrado"
        notFoundLinks={notFoundLinks}
      >
        {(p: DeputyDetail) => {
          const stats = p.stats;
          const graphId = p.entity_id ?? (p.camara_id != null ? `deputy_${p.camara_id}` : undefined);
          const uf = p.uf ?? p.state;
          const cross = crossHouseLabel(p.houses);
          const quotaTotal = stats.total_ceap_brl;
          const camara = stats.quota_camara_brl ?? 0;
          const senado = stats.quota_senado_brl ?? 0;
          const quotaNote =
            camara !== 0 && senado !== 0
              ? `Câmara ${formatCurrencyFull(camara)} · Senado ${formatCurrencyFull(senado)} (líquido)`
              : profile
                ? `despesas de ${formatYears(quotaYears(profile))} (líquido)`
                : "despesas da cota parlamentar";
          return (
            <>
              <PageHeader
                label={`Ficha · ${roleLabel(p.role)} · ${partyUf(p.party, uf) || "—"}`}
                title={p.name}
                media={<Avatar name={p.name} src={p.photo_url} size="lg" />}
                actions={
                  <>
                    {graphId && (
                      <Link to={`/graph/${graphId}`} className={`${actionClass} bg-ink text-surface`}>
                        Ver no grafo
                      </Link>
                    )}
                    {fromGraphUrl && (
                      <button
                        type="button"
                        onClick={() => navigate(fromGraphUrl)}
                        className={`${actionClass} border border-ink text-ink`}
                      >
                        Voltar ao grafo
                      </button>
                    )}
                  </>
                }
              />

              {cross && (
                <div className="flex flex-wrap items-center gap-2">
                  <Badge variant="neutral">Mandatos na {cross}</Badge>
                  <span className="text-caption">
                    Uma só pessoa: emendas e cota somam os mandatos nas duas casas.
                  </span>
                </div>
              )}

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <StatTile
                  label="Emendas"
                  tone="amendment"
                  value={<Money value={stats.total_amendments_brl} />}
                  note={`${formatNumber(stats.amendment_count)} emendas`}
                />
                <StatTile
                  label="Cota parlamentar"
                  tone="ceap"
                  value={<Money value={quotaTotal} />}
                  note={quotaNote}
                />
                <StatTile
                  label="Ano mais recente"
                  value={summary.data?.latestYear ?? "—"}
                  note="ano mais recente com emendas"
                />
              </div>
              <DataProfileNote profile={profile} scope="data" />

              {p.person_id != null && (
                <Suspense fallback={<div className="h-64 animate-pulse rounded-md bg-rule" aria-hidden="true" />}>
                  <PeerBeeswarmChart
                    key={p.person_id}
                    personId={p.person_id}
                    photoUrl={p.photo_url}
                    defaultActive={
                      !p.mandates?.[0]?.end_date ||
                      p.mandates[0].end_date >= new Date().toISOString().slice(0, 10)
                    }
                  />
                </Suspense>
              )}

              <AmendmentsChart chartData={summary.data?.chartData ?? []} />

              <QuotaSection owner={owner} />

              <AmendmentsSection owner={{ kind: "person", ...owner }} caption="Emendas do parlamentar" />

              {p.mandates && p.mandates.length > 0 && (
                <Section title="Mandatos">
                  <DataTable
                    caption="Mandatos do parlamentar"
                    rowKey={(m) => `${m.house}-${m.legislature}-${m.start_date}`}
                    rows={p.mandates}
                    columns={[
                      { id: "house", header: "Casa", kind: "text", value: (m) => houseLabel(m.house) },
                      { id: "role", header: "Cargo", kind: "text", value: (m) => roleLabel(m.role) },
                      { id: "leg", header: "Legislatura", kind: "text", value: (m) => String(m.legislature) },
                      { id: "party", header: "Partido-UF", kind: "text", value: (m) => partyUf(m.party, m.uf) || null },
                      { id: "start", header: "Início", kind: "text", value: (m) => formatIsoDate(m.start_date) },
                      { id: "end", header: "Fim", kind: "text", value: (m) => (m.end_date ? formatIsoDate(m.end_date) : "em exercício") },
                    ]}
                  />
                  <p className="text-caption">
                    Partido e UF da ficha vêm do mandato mais recente ({houseShortLabel(p.mandates[0].house)}), nunca do beneficiário de uma emenda.
                  </p>
                </Section>
              )}
            </>
          );
        }}
      </QueryState>
    </div>
  );
}
