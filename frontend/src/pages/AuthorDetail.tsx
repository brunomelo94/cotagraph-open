import { Link, Navigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/api/client";
import type { AuthorDetail as IAuthorDetail } from "@/api/types";
import { useAmendmentSummary } from "@/hooks/useAmendmentSummary";
import { useDataSource } from "@/hooks/useDataSource";
import { isValidId } from "@/lib/ids";
import { authorKindLabel } from "@/lib/labels";
import { formatNumber } from "@/utils/format";
import { AmendmentsChart } from "@/components/people/AmendmentsChart";
import { AmendmentsSection } from "@/components/people/AmendmentsSection";
import { Badge } from "@/components/ds/Badge";
import { DataProfileNote } from "@/components/ds/DataProfileNote";
import { Money } from "@/components/ds/Money";
import { NotFoundState } from "@/components/ds/NotFoundState";
import { QueryState } from "@/components/ds/QueryState";
import { PageHeader } from "@/components/ds/PageHeader";
import { StatTile } from "@/components/ds/StatTile";

const PENDING_TITLE = "Autor pendente de identificação";

/**
 * `/authors/:authorId` — an amendment author that is not a person page: a bancada, comissão, relator,
 * an unclassified author, or (CC-5) a SIOP author code not yet matched to a parliamentarian. A person
 * author redirects to its person's page. An unresolved author is explicitly *not* a person: no role,
 * party or UF, and a banner saying so.
 */
export function AuthorDetail() {
  const { authorId } = useParams<{ authorId: string }>();
  const id = Number(authorId);
  const valid = isValidId(id);
  const { profile } = useDataSource();

  const authorQuery = useQuery<IAuthorDetail>({
    queryKey: ["author", id],
    queryFn: () => api.authors.get(id),
    enabled: valid,
  });
  const author = authorQuery.data;
  const summary = useAmendmentSummary({ kind: "author", authorId: id }, !!author && author.person_id == null);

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
        <NotFoundState title="Autor não encontrado" links={notFoundLinks} />
      </div>
    );
  }
  if (author?.person_id != null) return <Navigate to={`/people/${author.person_id}`} replace />;

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <QueryState query={authorQuery} notFoundTitle="Autor não encontrado" notFoundLinks={notFoundLinks}>
        {(a: IAuthorDetail) => (
          <>
            <PageHeader
              label={`Ficha · ${a.pending_identification ? "Autor de emendas" : authorKindLabel(a.kind)}${a.uf ? ` · ${a.uf}` : ""}`}
              title={a.pending_identification ? PENDING_TITLE : a.name}
              meta={a.siop_code ? `Código SIOP ${a.siop_code}` : undefined}
              actions={
                <Link
                  to={`/graph/${a.entity_id}`}
                  className="inline-flex min-h-11 items-center rounded-md bg-ink px-4 font-bold text-surface no-underline"
                >
                  Ver no grafo
                </Link>
              }
            />

            {a.pending_identification && (
              <div role="note" className="flex flex-col items-start gap-2 rounded-md border border-warning bg-surface p-4">
                <Badge variant="warning">Não é uma pessoa</Badge>
                <p className="text-body">
                  Este código de autor do SIOP ainda não foi associado a um parlamentar. Os valores abaixo
                  pertencem ao código, não a uma pessoa, e não entram nos totais de nenhum parlamentar.
                </p>
                <p className="text-caption">Nome registrado na fonte: {a.name}</p>
              </div>
            )}

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              <StatTile
                label="Emendas"
                tone="amendment"
                value={<Money value={a.stats.total_amendments_brl} />}
                note={`${formatNumber(a.stats.amendment_count)} emendas`}
              />
              <StatTile
                label="Pagamentos"
                value={formatNumber(a.stats.amendment_payment_count)}
                note="lançamentos de pagamento"
              />
              <StatTile
                label="Ano mais recente"
                value={summary.data?.latestYear ?? "—"}
                note="ano mais recente com emendas"
              />
            </div>
            <DataProfileNote profile={profile} scope="data" />

            <AmendmentsChart chartData={summary.data?.chartData ?? []} />

            <AmendmentsSection owner={{ kind: "author", authorId: a.author_id }} caption="Emendas do autor" />
          </>
        )}
      </QueryState>
    </div>
  );
}
