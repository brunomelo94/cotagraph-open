import { useRef, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Plus, Minus, Maximize2 } from "lucide-react";
import { api } from "@/api/client";
import { GraphCanvas, type GraphCanvasHandle } from "@/components/graph/GraphCanvas";
import { Badge } from "@/components/ds/Badge";
import { BarList } from "@/components/ds/BarList";
import { PageHeader } from "@/components/ds/PageHeader";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { Slider } from "@/components/ui/slider";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { DataProfileNote } from "@/components/ds/DataProfileNote";
import { useDataSource } from "@/hooks/useDataSource";
import { authorHref, authorKindLabel, personHref, roleLabel, supplierKindLabel } from "@/lib/labels";
import { partyUf } from "@/utils/format";

type EdgeType = "all" | "amendment" | "quota";

const EDGE_TYPE_LABELS: Record<EdgeType, string> = {
  all: "Todos",
  amendment: "Emendas",
  quota: "Cota parlamentar",
};

/** What the page header and back link say about the graph centre, from its prefixed entity id (api_contracts.md "Entity ids"). */
type Subject = {
  name?: string;
  /** Header label ("Grafo · …"). */
  label: string;
  back?: { label: string; to: string };
};

const UNKNOWN_SUBJECT: Subject = { label: "Grafo" };

function entityParts(entityId: string | undefined): { prefix: string; key: string } | undefined {
  const m = entityId ? /^([a-z]+)_(.+)$/.exec(entityId) : null;
  return m ? { prefix: m[1], key: m[2] } : undefined;
}

/**
 * Resolves the centre's real name and kind independently of the graph query, so the header is right
 * even while the graph loads or fails. Names and roles come from the entity's own API, never from an
 * id prefix: a legacy "deputy_*" id can be a senator, an "author_*" can be unresolved.
 */
async function loadSubject(prefix: string, key: string): Promise<Subject> {
  switch (prefix) {
    case "person":
    case "deputy": {
      const p = prefix === "person" ? await api.people.get(Number(key)) : await api.deputies.get(Number(key));
      return {
        name: p.name,
        label: `Grafo · ${roleLabel(p.role)}`,
        back: { label: "← Parlamentar", to: personHref(p) || `/deputies/${key}` },
      };
    }
    case "author": {
      const a = await api.authors.get(Number(key));
      return {
        name: a.pending_identification ? "Autor pendente de identificação" : a.name,
        label: `Grafo · ${a.pending_identification ? "Autor de emendas" : authorKindLabel(a.kind)}`,
        back: { label: "← Autor", to: a.person_id != null ? `/people/${a.person_id}` : authorHref(a.author_id) },
      };
    }
    case "beneficiary":
    case "supplier": {
      const c = prefix === "beneficiary" ? await api.companies.get(key) : await api.suppliers.get(Number(key));
      return {
        name: c.name,
        label: `Grafo · ${supplierKindLabel(c.kind)}`,
        back: { label: "← Empresa", to: c.cnpj ? `/companies/${c.cnpj}` : `/suppliers/${key}` },
      };
    }
    default:
      return UNKNOWN_SUBJECT;
  }
}

const DEFAULT_LIMIT = 10;
const MAX_LIMIT = 50;
const MAX_PAYERS = 50;
/** Slider position one past MAX_PAYERS means "no limit" (the param is omitted). */
const NO_PAYER_LIMIT = MAX_PAYERS + 1;

/** Integer in [1, max] or undefined — hand-edited URLs must never reach the API as 422s. */
function intParam(raw: string | null, max: number): number | undefined {
  if (raw === null || !/^\d+$/.test(raw)) return undefined;
  const n = Number(raw);
  return n >= 1 && n <= max ? n : undefined;
}

/** `ceap` is the deprecated name of `quota`: old shared URLs keep working. */
function parseEdgeType(raw: string | null): EdgeType {
  if (raw === "ceap") return "quota";
  return raw === "amendment" || raw === "quota" ? raw : "all";
}

const controlLabel = "text-label text-muted-foreground";
const iconButton =
  "flex size-11 items-center justify-center rounded-md border border-ink bg-surface text-ink hover:bg-ground disabled:opacity-50";

export function GraphExplorer() {
  const { entityId } = useParams<{ entityId: string }>();
  const canvasRef = useRef<GraphCanvasHandle>(null);
  const { source, profile } = useDataSource();
  const v2 = source === "v2";

  // All graph state lives in URL search params for shareability + back-navigation.
  const [searchParams, setSearchParams] = useSearchParams();
  const limit = intParam(searchParams.get("limit"), MAX_LIMIT) ?? DEFAULT_LIMIT;
  const edgeType = parseEdgeType(searchParams.get("edge_type"));
  const maxPayers = intParam(searchParams.get("max_payers"), MAX_PAYERS);

  function setParam(key: string, value: string | undefined) {
    setSearchParams((prev) => {
      const next = new URLSearchParams(prev);
      if (value !== undefined) next.set(key, value);
      else next.delete(key);
      return next;
    });
  }

  // Persist the last-visited graph URL so the top-bar "Grafo" link can restore it
  useEffect(() => {
    if (entityId) {
      const qs = searchParams.toString();
      try {
        localStorage.setItem("lastGraphUrl", `/graph/${entityId}${qs ? `?${qs}` : ""}`);
      } catch (e) {
        // ignore
      }
    }
  }, [entityId, searchParams]);

  // v2 only: rank every graph payer (adds benches and committees) instead of people only.
  const scope = v2 && searchParams.get("scope") === "all" ? "all" : "people";

  const topSpenders = useQuery({
    queryKey: ["topSpenders", 15, scope],
    queryFn: () => api.graph.topSpenders({ limit: 15, scope }),
    enabled: !entityId,
    staleTime: 60_000,
  });

  const graph = useQuery({
    queryKey: ["graphExpand", entityId, limit, edgeType, maxPayers],
    queryFn: () => api.graph.expand(entityId!, { limit, edge_type: edgeType, max_payers: maxPayers }),
    enabled: !!entityId,
    staleTime: 60_000,
  });

  const parts = entityParts(entityId);
  const { data: subject = UNKNOWN_SUBJECT } = useQuery<Subject>({
    queryKey: ["graphEntitySubject", entityId],
    queryFn: () => loadSubject(parts!.prefix, parts!.key),
    enabled: !!parts,
    staleTime: 60_000,
  });
  const name = subject.name;

  if (!entityId) {
    return (
      <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
        <PageHeader label="Grafo" title={v2 ? "Escolha um parlamentar para explorar" : "Escolha um deputado para explorar"} />
        <Section title="Maiores volumes de emendas">
          <p className="text-body text-muted-foreground">
            {scope === "all"
              ? "Os 15 autores com mais emendas, incluindo bancadas e comissões"
              : v2
                ? "Os 15 parlamentares com mais emendas"
                : "Os 15 deputados com mais emendas"}{" "}
            — ou vá a{" "}
            <Link to={v2 ? "/people" : "/deputies"} className="font-bold text-amendment underline underline-offset-4">
              {v2 ? "Parlamentares" : "Deputados"}
            </Link>{" "}
            para buscar por nome, partido ou estado.
          </p>
          {v2 && (
            <p className="text-body">
              {scope === "all" ? (
                <Link to="/graph" className="font-bold text-amendment underline underline-offset-4">
                  Mostrar só parlamentares
                </Link>
              ) : (
                <Link to="/graph?scope=all" className="font-bold text-amendment underline underline-offset-4">
                  Incluir bancadas e comissões
                </Link>
              )}
            </p>
          )}
          <DataProfileNote profile={profile} scope="graph" />
          <QueryState query={topSpenders} notFoundTitle="Lista indisponível" notFoundLevel="section">
            {(d) => (
              <BarList
                tone="amendment"
                items={d.items.map((s) => {
                  const pu = partyUf(s.party, s.uf ?? s.state);
                  return {
                    key: s.graph_id,
                    label: pu ? `${s.name} (${pu})` : s.name,
                    value: s.total_brl,
                    href: `/graph/${s.graph_id}`,
                  };
                })}
              />
            )}
          </QueryState>
        </Section>
      </div>
    );
  }

  const disabled = graph.isError;
  const back = subject.back;

  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <div className="flex flex-col gap-3">
        {back && (
          <Link to={back.to} className="text-label self-start text-amendment">
            {back.label}
          </Link>
        )}
        <PageHeader
          label={subject.label}
          title={name ?? <span className="font-mono">{entityId}</span>}
        />
        <p className="text-caption">Clique em um nó para ver detalhes.</p>
      </div>

      <div className="flex flex-col gap-6 lg:flex-row">
        <aside aria-label="Controles do grafo" className="flex flex-col gap-5 lg:w-64 lg:shrink-0">
          <div className="flex flex-col gap-1">
            <span className={controlLabel}>
              Vizinhos: <span className="font-bold text-ink">{limit}</span>
            </span>
            <Slider
              aria-label="Vizinhos"
              value={[limit]}
              onValueChange={(v) => setParam("limit", v[0] === DEFAULT_LIMIT ? undefined : String(v[0]))}
              min={1}
              max={MAX_LIMIT}
              step={1}
              disabled={disabled}
            />
          </div>

          <div className="flex flex-col gap-2">
            <span className={controlLabel}>Tipo de ligação</span>
            <Select
              value={edgeType}
              onValueChange={(v) => setParam("edge_type", v === "all" ? undefined : v)}
              disabled={disabled}
            >
              <SelectTrigger aria-label="Tipo de ligação" className="min-h-11 w-full border-ink">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Object.entries(EDGE_TYPE_LABELS).map(([value, label]) => (
                  <SelectItem key={value} value={value}>
                    {label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {/* Hub suppression: a supplier paid by hundreds of deputies is noise, not a lead. */}
          <div className="flex flex-col gap-1">
            <span className={controlLabel}>
              Máx. pagadores: <span className="font-bold text-ink">{maxPayers ?? "Sem limite"}</span>
            </span>
            <Slider
              aria-label="Máximo de pagadores"
              aria-valuetext={maxPayers === undefined ? "Sem limite" : String(maxPayers)}
              value={[maxPayers ?? NO_PAYER_LIMIT]}
              onValueChange={(v) => setParam("max_payers", v[0] >= NO_PAYER_LIMIT ? undefined : String(v[0]))}
              min={1}
              max={NO_PAYER_LIMIT}
              step={1}
              disabled={disabled}
            />
            <p className="text-caption">Oculta fornecedores compartilhados por mais pagadores que o limite.</p>
          </div>

          <div className="flex flex-col gap-2">
            <span className={controlLabel}>Zoom</span>
            <div className="flex gap-2">
              <button type="button" className={iconButton} disabled={disabled} aria-label="Aproximar" onClick={() => canvasRef.current?.zoomIn()}>
                <Plus className="size-4" aria-hidden />
              </button>
              <button type="button" className={iconButton} disabled={disabled} aria-label="Afastar" onClick={() => canvasRef.current?.zoomOut()}>
                <Minus className="size-4" aria-hidden />
              </button>
              <button type="button" className={iconButton} disabled={disabled} aria-label="Ajustar à tela" onClick={() => canvasRef.current?.fit()}>
                <Maximize2 className="size-4" aria-hidden />
              </button>
            </div>
          </div>

          <div className="flex flex-col gap-2">
            <span className={controlLabel}>Legenda</span>
            <ul className="flex flex-col gap-1.5 text-body">
              <li className="flex items-center gap-2">
                <span aria-hidden className="size-3.5 shrink-0 rounded-full border-2 border-ink bg-surface" />
                {v2 ? "Parlamentar" : "Deputado"}
              </li>
              {v2 && (
                <li className="flex items-center gap-2">
                  <span aria-hidden className="size-3.5 shrink-0 rotate-45 border-2 border-ink bg-surface" />
                  Autor coletivo
                </li>
              )}
              <li className="flex items-center gap-2">
                <span aria-hidden className="size-3.5 shrink-0 rounded-sm border-2 border-ink bg-surface" />
                Empresa/Ente
              </li>
              <li className="flex items-center gap-2">
                <span aria-hidden className="h-1 w-5 shrink-0 bg-amendment" />
                Emendas
              </li>
              <li className="flex items-center gap-2">
                <span aria-hidden className="h-1 w-5 shrink-0 bg-ceap" />
                Cota parlamentar
              </li>
            </ul>
          </div>

          {v2 && (
            <p className="text-caption">
              O grafo mostra empresas, entes públicos e empresas aéreas identificadas. Não inclui o Banco
              do Brasil (intermediário de pagamento), beneficiários não identificados nem pessoas físicas.
            </p>
          )}
          <DataProfileNote profile={profile} scope="graph" />

          {/* Honest about truncation: the endpoint reports how many neighbours
              exist vs. how many are shown. */}
          {graph.data && (
            <div className="flex flex-col items-start gap-1.5 text-caption">
              <span>
                {graph.data.nodes.length - 1} vizinhos · {graph.data.edges.length} ligações
              </span>
              {graph.data.truncated && (
                <Badge variant="warning">
                  Mostrando {graph.data.nodes.length - 1} de {graph.data.total_neighbours} vizinhos
                </Badge>
              )}
            </div>
          )}
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <QueryState query={graph} notFoundTitle="Entidade não encontrada" notFoundLevel="section">
            {(d) => <GraphCanvas ref={canvasRef} nodes={d.nodes} edges={d.edges} centerId={d.center} />}
          </QueryState>
        </div>
      </div>
    </div>
  );
}
