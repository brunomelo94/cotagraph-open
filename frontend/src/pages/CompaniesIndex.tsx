import { PageHeader } from "@/components/ds/PageHeader";

export function CompaniesIndex() {
  return (
    <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-6 sm:px-6">
      <PageHeader label="Empresas" title="Empresas" />
      <p className="max-w-prose text-body">
        Use a busca no topo para encontrar uma empresa pelo nome ou CNPJ. O ranking de empresas chega na próxima etapa.
      </p>
    </div>
  );
}
