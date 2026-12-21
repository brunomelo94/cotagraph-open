import type { ReactNode } from "react";

export function Section({ title, actions, id, children }: {
  title: string; actions?: ReactNode; id?: string; children: ReactNode;
}) {
  return (
    <section id={id} aria-labelledby={id ? `${id}-title` : undefined} className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 id={id ? `${id}-title` : undefined} className="text-section-title">{title}</h2>
        {actions && <div className="flex flex-wrap items-center gap-3 sm:ml-auto">{actions}</div>}
      </div>
      {children}
    </section>
  );
}
