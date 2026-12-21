// File downloads with feedback (CSV fix, plan items H and G): the pure helpers of the download button — the
// Portuguese messages of each state, the file name the server chose, the row count it reported. No React.

export type DownloadStatus = "idle" | "loading" | "done" | "error";

export interface DownloadState {
  status: DownloadStatus;
  /** What is shown and announced (aria-live) for the status; "" while idle. */
  message: string;
}

export const IDLE: DownloadState = { status: "idle", message: "" };

export const GENERATING_MESSAGE = "Gerando arquivo…";

/** "Arquivo baixado: 12.426 linhas." for a CSV or an Excel file (the server reports its row count); "Arquivo baixado." for a text. */
export function doneMessage(rows: number | null): string {
  if (rows === null) return "Arquivo baixado.";
  return `Arquivo baixado: ${new Intl.NumberFormat("pt-BR").format(rows)} ${rows === 1 ? "linha" : "linhas"}.`;
}

/** The error shown when the file could not be produced; `status` is the HTTP status, or null for a network failure. */
export function errorMessage(status: number | null): string {
  if (status !== null && status >= 400 && status < 500) {
    return "Não foi possível gerar o arquivo com estes filtros. Revise os filtros e tente novamente.";
  }
  return "Não foi possível gerar o arquivo. Verifique sua conexão e tente novamente em instantes.";
}

/** The `filename` of a `Content-Disposition: attachment; filename="…"` header, or null when it has none. */
export function filenameFromDisposition(header: string | null | undefined): string | null {
  if (!header) return null;
  const quoted = /filename="([^"]+)"/i.exec(header);
  if (quoted) return quoted[1];
  const bare = /filename=([^;]+)/i.exec(header);
  return bare ? bare[1].trim() : null;
}

/** The row count of an `X-Row-Count` header; null when absent or not a plain number. */
export function rowsFromHeader(header: string | null | undefined): number | null {
  return header && /^\d+$/.test(header) ? Number(header) : null;
}

export const CSV_BLOB_TYPE = "text/csv;charset=utf-8";

/**
 * The blob as it is saved: a `.csv` is typed `text/csv;charset=utf-8` explicitly (the bytes, BOM included, are
 * untouched), so a phone's importer is told the encoding instead of guessing Windows-1252 and showing
 * `CÃ¢mara`. Any other file keeps the type the server sent.
 */
export function typedBlob(blob: Blob, filename: string): Blob {
  return /\.csv$/i.test(filename) && blob.type !== CSV_BLOB_TYPE ? new Blob([blob], { type: CSV_BLOB_TYPE }) : blob;
}

/** Hands a blob to the browser as a file download (a temporary object URL on a hidden link). */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(typedBlob(blob, filename));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.hidden = true;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Revoke on the next tick: some browsers start reading the URL asynchronously.
  setTimeout(() => URL.revokeObjectURL(url), 0);
}
