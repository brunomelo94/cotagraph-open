import { ChevronLeft, ChevronRight } from "lucide-react";

const btn = "inline-flex size-11 items-center justify-center rounded-md border border-rule bg-surface text-ink disabled:opacity-40";

export function Pagination({ page, pageCount, onPageChange }: {
  page: number; pageCount: number; onPageChange: (p: number) => void;
}) {
  if (pageCount <= 1) return null;
  return (
    <nav aria-label="Paginação" className="flex items-center justify-end gap-3">
      <button type="button" className={btn} aria-label="Página anterior" disabled={page <= 0} onClick={() => onPageChange(page - 1)}>
        <ChevronLeft className="size-5" aria-hidden />
      </button>
      <span className="text-label text-muted-foreground" aria-live="polite">Página {page + 1} de {pageCount}</span>
      <button type="button" className={btn} aria-label="Próxima página" disabled={page >= pageCount - 1} onClick={() => onPageChange(page + 1)}>
        <ChevronRight className="size-5" aria-hidden />
      </button>
    </nav>
  );
}
