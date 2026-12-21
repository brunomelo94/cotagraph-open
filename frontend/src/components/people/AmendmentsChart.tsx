import { Bar, BarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useTheme } from "@/theme/theme";
import { formatCurrency } from "@/utils/format";
import { ChartCard, chartColors, chartTooltipProps } from "@/components/ds/ChartCard";
import { DataTable } from "@/components/ds/DataTable";

/** "Emendas por ano" for a person or an author: bars from the (server- or client-built) per-year totals. */
export function AmendmentsChart({ chartData }: { chartData: { year: number; total: number }[] }) {
  useTheme(); // re-render on theme change so chartColors() is fresh
  const colors = chartColors();
  if (!chartData.some((d) => d.total > 0)) return null;
  return (
    <ChartCard
      title="Emendas por ano"
      sources="Fonte: SIOP / Portal da Transparência."
      table={
        <DataTable
          caption="Emendas por ano"
          rowKey={(r) => String(r.year)}
          rows={chartData}
          columns={[
            { id: "year", header: "Ano", kind: "text", value: (r) => String(r.year) },
            { id: "total", header: "Total", kind: "money", value: (r) => r.total },
          ]}
        />
      }
    >
      <div role="img" aria-label="Gráfico de barras: valor das emendas por ano">
        <ResponsiveContainer width="100%" height={220}>
          <BarChart data={chartData} margin={{ top: 0, right: 8, bottom: 0, left: 8 }}>
            <XAxis dataKey="year" tick={{ fill: colors.muted, fontSize: 12 }} stroke={colors.rule} />
            <YAxis
              tickFormatter={(v) => formatCurrency(v as number)}
              tick={{ fill: colors.muted, fontSize: 12 }}
              stroke={colors.rule}
              width={80}
            />
            <Tooltip {...chartTooltipProps()} labelFormatter={(l) => `Ano: ${l}`} />
            <Bar dataKey="total" name="Total" fill={colors.amendment} radius={[2, 2, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </ChartCard>
  );
}
