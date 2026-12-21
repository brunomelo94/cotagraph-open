import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { api } from "@/api/client";
import type { Deputy, House, PaginatedDeputies } from "@/api/types";
import { useDataSource } from "@/hooks/useDataSource";
import { crossHouseLabel, houseLabel, personHref, roleLabel } from "@/lib/labels";
import { formatNumber } from "@/utils/format";
import { PARTIES, STATES } from "@/constants/parliament";
import { PageHeader } from "@/components/ds/PageHeader";
import { QueryState } from "@/components/ds/QueryState";
import { Avatar } from "@/components/ds/Avatar";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { Pagination } from "@/components/ds/Pagination";

const HOUSES: House[] = ["camara", "senado"];

const PAGE_SIZE = 50;

function parseHouse(raw: string | null): House | undefined {
  return raw === "camara" || raw === "senado" ? raw : undefined;
}

function rowKey(r: Deputy): string {
  return String(r.person_id ?? r.camara_id);
}

/**
 * `/people` and `/deputies`: the Parlamentares list (CC-1). Under v2 it lists every person with a
 * mandate (deputies and senators, once each) with house/party/UF filters; under legacy it is the
 * deputies list it always was. Filters live in the URL (`house`, `party`, `state`).
 */
export function People() {
  const { ready, source } = useDataSource();
  const v2 = source === "v2";
  const [searchParams, setSearchParams] = useSearchParams();
  const party = searchParams.get("party") ?? "";
  const state = searchParams.get("state") ?? "";
  const house = v2 ? parseHouse(searchParams.get("house")) : undefined;
  const [page, setPage] = useState(0);

  const query = useQuery<PaginatedDeputies>({
    queryKey: ["people", source, house, party, state, page],
    queryFn: () => {
      const paging = { limit: PAGE_SIZE, offset: page * PAGE_SIZE };
      return v2
        ? api.people.list({ house, party: party || undefined, uf: state || undefined, ...paging })
        : api.deputies.list({ party: party || undefined, state: state || undefined, ...paging });
    },
    enabled: ready,
    staleTime: 60_000,
  });

  function setFilter(key: string, value: string) {
    setPage(0);
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value) next.set(key, value);
      else next.delete(key);
      return next;
    });
  }

  const columns: Column<Deputy>[] = [
    {
      id: "name",
      header: "Nome",
      kind: "link",
      value: (r) => r.name,
      href: (r) => personHref(r),
      leading: (r) => <Avatar name={r.name} src={r.photo_url} size="sm" decorative />,
    },
    ...(v2
      ? ([
          {
            id: "role",
            header: "Cargo",
            kind: "text",
            value: (r) => {
              const cross = crossHouseLabel(r.houses);
              return `${roleLabel(r.role)}${cross ? ` · ${cross}` : ""}`;
            },
          },
        ] as Column<Deputy>[])
      : []),
    { id: "party", header: "Partido", kind: "text", value: (r) => r.party ?? "" },
    { id: "state", header: "UF", kind: "text", value: (r) => r.uf ?? r.state ?? "" },
    { id: "amendments", header: "Emendas", kind: "money", value: (r) => r.total_amendments_brl },
    ...(v2
      ? ([{ id: "quota", header: "Cota parlamentar", kind: "money", value: (r) => r.total_quota_brl ?? 0 }] as Column<Deputy>[])
      : []),
  ];

  // Neutral until the read source is known, so a v2 deployment never flashes "Deputados".
  const title = ready && !v2 ? "Deputados" : "Parlamentares";
  const filtered = !!(party || state || house);

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <PageHeader
        label="Lista"
        title={title}
        meta={query.data ? `${formatNumber(query.data.total)} registros` : undefined}
      />

      <div className="flex flex-wrap items-center gap-3">
        {v2 && (
          <Select value={house ?? "todas"} onValueChange={(v) => setFilter("house", v === "todas" ? "" : v)}>
            <SelectTrigger className="min-h-11 min-w-48" aria-label="Casa">
              <SelectValue placeholder="Casa" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="todas">Todas as casas</SelectItem>
              {HOUSES.map((h) => (
                <SelectItem key={h} value={h}>{houseLabel(h)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}

        <Select value={party || "todos"} onValueChange={(v) => setFilter("party", v === "todos" ? "" : v)}>
          <SelectTrigger className="min-h-11 min-w-48" aria-label="Partido">
            <SelectValue placeholder="Partido" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="todos">Todos os partidos</SelectItem>
            {PARTIES.map((p) => (
              <SelectItem key={p} value={p}>{p}</SelectItem>
            ))}
          </SelectContent>
        </Select>

        <Select value={state || "todos"} onValueChange={(v) => setFilter("state", v === "todos" ? "" : v)}>
          <SelectTrigger className="min-h-11 min-w-48" aria-label="Estado">
            <SelectValue placeholder="Estado" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="todos">Todos os estados</SelectItem>
            {STATES.map((s) => (
              <SelectItem key={s} value={s}>{s}</SelectItem>
            ))}
          </SelectContent>
        </Select>

        {filtered && (
          <button
            type="button"
            className="text-label ml-2 min-h-11 font-bold text-ink underline"
            onClick={() => {
              setPage(0);
              setSearchParams((prev) => {
                const next = new URLSearchParams(prev);
                next.delete("house");
                next.delete("party");
                next.delete("state");
                return next;
              });
            }}
          >
            Limpar filtros
          </button>
        )}
      </div>

      <QueryState
        query={query}
        notFoundTitle={v2 ? "Nenhum parlamentar encontrado" : "Nenhum deputado encontrado"}
        isEmpty={(d) => d.items.length === 0}
        emptyMessage={filtered ? "Nenhum resultado para os filtros escolhidos." : undefined}
      >
        {(data) => (
          <div className="flex flex-col gap-6">
            <DataTable
              caption={v2 ? "Lista de parlamentares" : "Lista de deputados"}
              columns={columns}
              rows={data.items}
              rowKey={rowKey}
            />
            <Pagination
              page={page}
              pageCount={Math.ceil(data.total / PAGE_SIZE)}
              onPageChange={setPage}
            />
          </div>
        )}
      </QueryState>
    </div>
  );
}
