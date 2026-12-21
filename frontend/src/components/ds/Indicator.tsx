import type { ReactNode } from "react";
import { Link } from "react-router-dom";

/** The only consumer of the highlighter token. A statistical fact, never an accusation. */
export function Indicator({ label, highlight, methodHref, children }: {
  label: string; highlight: ReactNode; methodHref: string; children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-1.5 rounded-md border border-rule border-t-4 border-t-indicator bg-surface px-4 py-3">
      <span className="text-label text-muted-foreground">Indicador · {label}</span>
      <p className="text-body">
        <mark className="bg-indicator px-1 text-on-indicator">{highlight}</mark> {children}{" "}
        <Link to={methodHref} className="font-bold text-amendment">Método</Link>
      </p>
    </div>
  );
}
