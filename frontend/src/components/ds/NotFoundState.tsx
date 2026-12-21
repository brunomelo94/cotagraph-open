import type { ReactNode } from "react";

/** The "not found" state of a page or section: a heading (h1 / h2) plus recovery links. */
export function NotFoundState({ title, links, level = "page" }: {
  title: string; links?: ReactNode; level?: "page" | "section";
}) {
  return (
    <div className="flex flex-col gap-3 py-8">
      {level === "page" ? <h1 className="text-page-title">{title}</h1> : <h2 className="text-section-title">{title}</h2>}
      {links && <div className="flex flex-wrap gap-4 text-body">{links}</div>}
    </div>
  );
}
