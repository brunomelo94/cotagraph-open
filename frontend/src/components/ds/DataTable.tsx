import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cn } from "@/lib/utils";
import { ExternalLink } from "@/components/ds/ExternalLink";
import { isAllowedExternalUrl } from "@/lib/external";
import { formatCnpj, formatCurrencyFull, formatNumber } from "@/utils/format";

export type Column<T> = {
  id: string;
  header: string;
  kind: "text" | "number" | "money" | "cnpj" | "link" | "external";
  /** For `external` columns the value is the URL (null/"" shows a dash); it is rendered only on an allow-listed host. */
  value: (row: T) => string | number | null;
  href?: (row: T) => string;
  /** The visible text of an `external` link (e.g. "Ver no Portal da Transparência"). */
  linkLabel?: string;
  /** Rendered before the cell's value (e.g. an Avatar); the cell stays a single text value for readers. */
  leading?: (row: T) => ReactNode;
  /**
   * A custom cell (e.g. several links, a download). It replaces the rendering of `kind`; `value` still
   * decides whether the cell is empty (a dash) and is the text a reader gets for the column.
   */
  render?: (row: T) => ReactNode;
};

function cell<T>(col: Column<T>, row: T) {
  const content = cellContent(col, row);
  const leading = col.leading?.(row);
  return leading ? <span className="flex items-center gap-3">{leading}<span className="min-w-0">{content}</span></span> : content;
}

function cellContent<T>(col: Column<T>, row: T) {
  const v = col.value(row);
  if (v === null || v === "") return <span className="text-muted-foreground">—</span>;
  if (col.render) return col.render(row);
  switch (col.kind) {
    case "money": return <span className="font-mono tabular-nums">{formatCurrencyFull(Number(v))}</span>;
    case "number": return <span className="font-mono tabular-nums">{formatNumber(Number(v))}</span>;
    case "cnpj": return <span className="font-mono tabular-nums">{formatCnpj(String(v))}</span>;
    case "link": {
      const href = col.href?.(row);
      return href ? <Link to={href} className="font-bold text-amendment">{v}</Link> : <>{v}</>;
    }
    case "external":
      return isAllowedExternalUrl(String(v))
        ? <ExternalLink href={String(v)}>{col.linkLabel ?? "Abrir"}</ExternalLink>
        : <span className="text-muted-foreground">—</span>;
    default: return <>{v}</>;
  }
}

const numeric = (k: Column<unknown>["kind"]) => k === "money" || k === "number";

export function DataTable<T>({ caption, columns, rows, rowKey }: {
  caption: string; columns: Column<T>[]; rows: T[]; rowKey: (r: T) => string;
}) {
  return (
    <div role="region" tabIndex={0} aria-label={caption} className="overflow-x-auto rounded-md border border-rule bg-surface">
      <table className="w-full border-collapse text-body">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b border-ink">
            {columns.map((c) => (
              <th key={c.id} scope="col" className={cn("text-label px-3 py-2.5 text-muted-foreground", numeric(c.kind) ? "text-right" : "text-left")}>
                {c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={rowKey(r)} className="border-b border-rule last:border-b-0 hover:bg-ground">
              {columns.map((c) => (
                <td key={c.id} data-kind={c.kind} className={cn("px-3 py-2.5 align-top", numeric(c.kind) && "text-right")}>
                  {cell(c, r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
