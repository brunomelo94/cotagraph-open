import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

const toneClass = { amendment: "text-amendment", ceap: "text-ceap", neutral: "text-ink" } as const;

export function StatTile({ label, value, note, tone = "neutral" }: {
  label: string; value: ReactNode; note?: ReactNode; tone?: keyof typeof toneClass;
}) {
  return (
    <div className="flex flex-col gap-1.5 rounded-md border border-rule bg-surface p-4">
      <span className="text-label text-muted-foreground">{label}</span>
      <span className={cn("font-mono text-2xl font-bold tabular-nums sm:text-3xl", toneClass[tone])}>{value}</span>
      {note && <span className="text-caption" data-slot="stat-note">{note}</span>}
    </div>
  );
}
