import type { DataProfile } from "@/api/types";
import { amendmentProfileNote, graphProfileNote, graphWindowNote, periodNote } from "@/lib/dataProfile";

/**
 * Data-profile aware caption (v2 only): which period is loaded and, for a limited profile, what is
 * left out — so a partial deployment never reads as a complete one. Renders nothing under legacy.
 */
export function DataProfileNote({ profile, scope }: { profile: DataProfile | null; scope: "data" | "graph" }) {
  const lines =
    scope === "graph"
      ? [graphWindowNote(profile?.graph_window_years), graphProfileNote(profile?.graph_profile)]
      : [periodNote(profile), amendmentProfileNote(profile)];
  const shown = lines.filter((l): l is string => !!l);
  if (shown.length === 0) return null;
  return (
    <div data-testid="data-profile-note" className="flex flex-col gap-1">
      {shown.map((line) => (
        <p key={line} className="text-caption">{line}</p>
      ))}
    </div>
  );
}
