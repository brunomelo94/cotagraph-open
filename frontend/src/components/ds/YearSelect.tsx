import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";

const ALL = "all";

export function YearSelect({ label, years, value, onChange, allLabel = "Todos os anos" }: {
  label: string; years: number[]; value: number | undefined; onChange: (y: number | undefined) => void; allLabel?: string;
}) {
  return (
    <Select value={value === undefined ? ALL : String(value)} onValueChange={(v) => onChange(v === ALL ? undefined : Number(v))}>
      <SelectTrigger aria-label={label} className="min-h-11 min-w-40">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        <SelectItem value={ALL}>{allLabel}</SelectItem>
        {years.map((y) => (
          <SelectItem key={y} value={String(y)}>{y}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
