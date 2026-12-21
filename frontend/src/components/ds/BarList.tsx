import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { formatCurrency } from "@/utils/format";

export type BarItem = { key: string; label: string; value: number; href?: string; leading?: ReactNode };

const tones = {
  amendment: { track: "bg-amendment-soft", bar: "bg-amendment" },
  ceap: { track: "bg-ceap-soft", bar: "bg-ceap" },
} as const;

export function BarList({ items, tone, format = (v) => formatCurrency(v) }: {
  items: BarItem[]; tone: keyof typeof tones; format?: (v: number) => ReactNode;
}) {
  const max = Math.max(...items.map((i) => i.value), 1);
  return (
    <ul className="flex flex-col">
      {items.map((item) => {
        const label = (
          <span data-barlist-label className="text-body">{item.label}</span>
        );
        const labelCell = item.href
          ? <Link to={item.href} className="text-ink underline decoration-rule underline-offset-4 hover:decoration-ink">{label}</Link>
          : label;
        return (
          <li key={item.key} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-4 gap-y-1.5 border-b border-rule py-2.5 sm:grid-cols-[minmax(0,16rem)_minmax(0,1fr)_7rem]">
            {item.leading ? <span className="flex min-w-0 items-center gap-3">{item.leading}{labelCell}</span> : labelCell}
            <div className={cn("col-span-2 h-3.5 sm:col-span-1 sm:col-start-2 sm:row-start-1", tones[tone].track)}>
              <div className={cn("h-3.5", tones[tone].bar)} style={{ width: `${(item.value / max) * 100}%` }} />
            </div>
            <span className="col-start-2 row-start-1 text-right font-mono text-sm tabular-nums sm:col-start-3">{format(item.value)}</span>
          </li>
        );
      })}
    </ul>
  );
}
