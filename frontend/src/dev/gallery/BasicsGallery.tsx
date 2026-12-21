import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ApiError } from "@/api/client";
import { Avatar } from "@/components/ds/Avatar";
import { Badge } from "@/components/ds/Badge";
import { Cnpj } from "@/components/ds/Cnpj";
import { Indicator } from "@/components/ds/Indicator";
import { Money } from "@/components/ds/Money";
import { PageHeader } from "@/components/ds/PageHeader";
import { Pagination } from "@/components/ds/Pagination";
import { QueryState } from "@/components/ds/QueryState";
import { Section } from "@/components/ds/Section";
import { StatTile } from "@/components/ds/StatTile";

// Rendered at /__ds in development only.
export function BasicsGallery() {
  const [page, setPage] = useState(0);
  const attempts = useRef(0); // first fetch fails, the retry triggered by the button succeeds
  const notFound = useQuery({ queryKey: ["gallery", "404"], queryFn: () => Promise.reject(new ApiError(404, "x")), retry: false });
  const failing = useQuery({
    queryKey: ["gallery", "500"],
    queryFn: () => (attempts.current++ === 0 ? Promise.reject(new ApiError(500, "x")) : Promise.resolve("ok")),
    retry: false,
  });
  return (
    <section aria-label="Componentes básicos" data-gallery="basics" className="flex flex-col gap-8">
      <PageHeader label="Ficha · Deputado federal · PV-BA" title="Bacelar" meta="Atualizado em 05/10/2026" />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <StatTile label="Emendas" value={<Money value={50805178} />} note="67 emendas" tone="amendment" />
        <StatTile label="Cota parlamentar" value={<Money value={2342051.87} />} note="despesas de 2022–2026" tone="ceap" />
        <StatTile label="Destinos" value="145" note="no grafo de conexões" />
      </div>
      <p className="text-body">Valor completo: <Money value={50805178} mode="full" /> · CNPJ <Cnpj value="07319323000191" /></p>
      <div className="flex flex-wrap gap-2">
        {(["neutral", "amendment", "ceap", "success", "warning", "danger"] as const).map((v) => (
          <Badge key={v} variant={v}>{v}</Badge>
        ))}
      </div>
      <Indicator label="concentração" highlight="24% do valor das emendas" methodHref="/metodo#concentracao">
        foi para um único destino: Estado da Bahia, R$ 12,1 mi de R$ 50,8 mi.
      </Indicator>
      <Section title="Foto oficial (Avatar)">
        <div data-gallery-avatars className="flex flex-wrap items-end gap-4">
          <Avatar name="Acácio Favacho" src="https://www.camara.leg.br/internet/deputado/bandep/204379.jpg" size="lg" />
          <Avatar name="Acácio Favacho" src="https://www.camara.leg.br/internet/deputado/bandep/204379.jpg" size="md" decorative />
          <Avatar name="Acácio Favacho" src="https://www.camara.leg.br/internet/deputado/bandep/204379.jpg" size="sm" decorative />
          <Avatar name="Maria do Rosário" size="lg" />
          <Avatar name="Maria do Rosário" size="md" decorative />
          <Avatar name="Foto Removida" src="https://www.camara.leg.br/internet/deputado/bandep/0.jpg" size="sm" />
          <Avatar name="Host Estranho" src="https://example.com/foto.jpg" size="sm" />
        </div>
      </Section>
      <Section title="Estados de consulta">
        <QueryState query={notFound} notFoundTitle="Deputado não encontrado">{() => null}</QueryState>
        <QueryState query={failing} notFoundTitle="—">{() => <p className="text-body">Dados carregados após nova tentativa</p>}</QueryState>
      </Section>
      <Pagination page={page} pageCount={3} onPageChange={setPage} />
    </section>
  );
}
