import { useState } from "react";
import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { BarList } from "@/components/ds/BarList";
import { ChartCard, chartColors, chartTooltipProps } from "@/components/ds/ChartCard";
import { DataTable, type Column } from "@/components/ds/DataTable";
import { YearSelect } from "@/components/ds/YearSelect";
import { useTheme } from "@/theme/theme";
import { formatCurrency } from "@/utils/format";

const categories = [
  { key: "div", label: "Divulgação da atividade parlamentar", value: 693043 },
  { key: "loc", label: "Locação ou fretamento de veículos automotores", value: 685838 },
  { key: "esc", label: "Manutenção de escritório de apoio à atividade parlamentar", value: 399930, href: "/deputies/69871" },
  { key: "pas", label: "Passagem aérea – SIGEPA", value: 317631 },
  { key: "com", label: "Combustíveis e lubrificantes", value: 122715 },
];
type Supplier = { name: string; cnpj: string; total: number };
const suppliers: Supplier[] = [
  { name: "CONSUPORTE TRANSPORTES E SERVIÇOS LTDA - EPP", cnpj: "00254564000150", total: 480425 },
  { name: "YELLOW MELON COMUNICAÇÃO LTDA-ME", cnpj: "17210918000168", total: 236686.59 },
];
const supplierCols: Column<Supplier>[] = [
  { id: "name", header: "Fornecedor", kind: "text", value: (r) => r.name },
  { id: "cnpj", header: "CNPJ", kind: "cnpj", value: (r) => r.cnpj },
  { id: "total", header: "Total", kind: "money", value: (r) => r.total },
];
const byYear = [
  { year: 2020, value: 9_100_000 }, { year: 2021, value: 11_400_000 }, { year: 2022, value: 8_700_000 },
  { year: 2023, value: 10_200_000 }, { year: 2024, value: 11_405_178 },
];

// Rendered at /__ds in development only. Values are illustrative except categories/suppliers (deputy 69871).
export function DataGallery() {
  useTheme(); // re-render on theme change so chartColors() is fresh
  const [year, setYear] = useState<number | undefined>(undefined);
  const c = chartColors();
  return (
    <section aria-label="Componentes de dados" data-gallery="data" className="flex flex-col gap-8">
      <YearSelect label="Ano" years={[2022, 2023, 2024, 2025, 2026]} value={year} onChange={setYear} />
      <BarList items={categories} tone="ceap" />
      <DataTable caption="Fornecedores de exemplo" columns={supplierCols} rows={suppliers} rowKey={(r) => r.cnpj} />
      <ChartCard
        title="Emendas por ano"
        sources="Fonte: SIOP / Portal da Transparência (exemplo ilustrativo)."
        table={
          <DataTable
            caption="Emendas por ano"
            columns={[
              { id: "y", header: "Ano", kind: "text", value: (r: { year: number }) => String(r.year) },
              { id: "v", header: "Valor", kind: "money", value: (r: { value: number }) => r.value },
            ]}
            rows={byYear}
            rowKey={(r) => String(r.year)}
          />
        }
      >
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={byYear}>
              <XAxis dataKey="year" stroke={c.muted} tick={{ fill: c.muted }} />
              <YAxis stroke={c.muted} tick={{ fill: c.muted }} tickFormatter={(v: number) => formatCurrency(v)} width={72} />
              <Tooltip {...chartTooltipProps()} />
              <Bar dataKey="value" fill={c.amendment} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </ChartCard>
    </section>
  );
}
