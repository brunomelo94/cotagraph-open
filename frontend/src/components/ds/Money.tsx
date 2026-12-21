import { formatCurrency, formatCurrencyFull } from "@/utils/format";

export function Money({ value, mode = "compact" }: { value: number; mode?: "compact" | "full" }) {
  return (
    <span className="font-mono tabular-nums">
      {mode === "compact" ? formatCurrency(value) : formatCurrencyFull(value)}
    </span>
  );
}
