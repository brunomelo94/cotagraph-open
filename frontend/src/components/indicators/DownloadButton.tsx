import { Download, LoaderCircle } from "lucide-react";
import { useFileDownload } from "@/hooks/useFileDownload";
import { cn } from "@/lib/utils";

/**
 * A file download with feedback (CSV fix plan, item H): a real button that fetches `path`, shows
 * "Gerando arquivo…" and stays inactive while the file is produced, then confirms ("Arquivo baixado: N linhas.")
 * or says in Portuguese why it failed. The message sits in an `aria-live` region that is always present, so
 * every change is announced; an error is also an alert. `hidden` is for screen readers only (what the file is
 * about, e.g. the supplier of a table row); the button is `relative` so that text cannot widen the page.
 */
export function DownloadButton({ path, label, fallbackName, hidden, variant = "primary", disabled, testId }: {
  path: string;
  label: string;
  fallbackName: string;
  hidden?: string;
  variant?: "primary" | "link";
  disabled?: boolean;
  testId?: string;
}) {
  const { state, start } = useFileDownload(path, fallbackName);
  const loading = state.status === "loading";
  const inactive = loading || disabled;
  return (
    <span className="inline-flex flex-col items-start gap-1">
      <button
        type="button"
        data-testid={testId}
        aria-disabled={inactive ? true : undefined}
        onClick={() => {
          if (!inactive) void start();
        }}
        className={cn(
          "relative inline-flex min-h-11 items-center gap-2 font-bold aria-disabled:cursor-not-allowed aria-disabled:opacity-60",
          variant === "primary" ? "rounded-md border border-ink px-4 text-ink" : "text-amendment",
        )}
      >
        {loading ? (
          <LoaderCircle aria-hidden className="size-4 shrink-0 animate-spin" />
        ) : (
          <Download aria-hidden className="size-4 shrink-0" />
        )}
        <span>{loading ? "Gerando arquivo…" : label}</span>
        {hidden && <span className="sr-only"> {hidden}</span>}
      </button>
      <span role="status" aria-live="polite" data-testid={testId ? `${testId}-status` : undefined} className="text-caption">
        {state.status === "error" ? "" : state.message}
      </span>
      {state.status === "error" && (
        <span role="alert" className="max-w-xs text-caption text-danger">{state.message}</span>
      )}
    </span>
  );
}
