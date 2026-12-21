import type { ReactNode } from "react";
import { cssVar } from "@/theme/theme";
import { formatCurrencyFull } from "@/utils/format";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "./Tabs";

/** Token colors for Recharts props; call during render (re-renders on theme change via useTheme in the page). */
export function chartColors() {
  return {
    amendment: cssVar("amendment"),
    ceap: cssVar("ceap"),
    ink: cssVar("ink"),
    muted: cssVar("muted-foreground"),
    rule: cssVar("rule"),
    chart1: cssVar("chart-1"),
    chart2: cssVar("chart-2"),
    chart3: cssVar("chart-3"),
    chart4: cssVar("chart-4"),
    chart5: cssVar("chart-5"),
    chart6: cssVar("chart-6"),
    chartNeutral: cssVar("chart-neutral"),
  };
}

export function chartTooltipProps() {
  return {
    contentStyle: {
      backgroundColor: cssVar("surface"),
      border: `1px solid ${cssVar("rule")}`,
      color: cssVar("ink"),
      borderRadius: "0.375rem",
    },
    labelStyle: { color: cssVar("ink"), fontWeight: 500, marginBottom: "0.25rem" },
    itemStyle: { color: cssVar("ink") },
    cursor: { fill: cssVar("rule") },
    formatter: (val: unknown) => formatCurrencyFull(Number(val)),
  };
}

export function ChartCard({ title, sources, table, children }: {
  title: string; sources: ReactNode; table: ReactNode; children: ReactNode;
}) {
  return (
    <section className="flex flex-col gap-2 rounded-md border border-rule bg-surface p-4">
      <h2 className="text-section-title">{title}</h2>
      <Tabs defaultValue="chart">
        <TabsList aria-label={`${title} — visualização`}>
          <TabsTrigger value="chart">Gráfico</TabsTrigger>
          <TabsTrigger value="table">Tabela</TabsTrigger>
          <TabsTrigger value="sources">Fontes</TabsTrigger>
        </TabsList>
        <TabsContent value="chart">{children}</TabsContent>
        <TabsContent value="table">{table}</TabsContent>
        <TabsContent value="sources"><div className="text-body text-muted-foreground">{sources}</div></TabsContent>
      </Tabs>
    </section>
  );
}
