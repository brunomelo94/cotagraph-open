import type { ReactNode } from "react";

export function PageHeader({ label, title, meta, actions, media }: {
  label: string; title: ReactNode; meta?: ReactNode; actions?: ReactNode;
  /** A leading image (a person's Avatar, size lg) beside the label and title, bottom-aligned on the rule. */
  media?: ReactNode;
}) {
  const label_ = <span className="text-label text-muted-foreground">{label}</span>;
  const row = (
    <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
      <h1 className="text-page-title">{title}</h1>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
      {meta && <span className="text-label text-muted-foreground sm:ml-auto">{meta}</span>}
    </div>
  );
  if (!media) {
    return (
      <div className="flex flex-col gap-2 border-b-[1.5px] border-ink pb-4">
        {label_}
        {row}
      </div>
    );
  }
  return (
    <div className="flex items-end gap-4 border-b-[1.5px] border-ink pb-4 sm:gap-6">
      {media}
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        {label_}
        {row}
      </div>
    </div>
  );
}
