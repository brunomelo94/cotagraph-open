import type { ReactNode } from "react";
import { ExternalLink as ExternalLinkIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { isAllowedExternalUrl } from "@/lib/external";
import { EXTERNAL_LINK_LABELS } from "@/lib/labels";

/**
 * A link to an official government page, always in a new tab (ADR-023 §6): `rel="noopener noreferrer"`,
 * an icon, and a visually hidden "abre em nova aba" so a screen reader announces it. It renders nothing
 * for a URL that is not on the host allow-list (`lib/external.ts`) — the one place an external `href`
 * is written. `variant="button"` is the header action look (like "Ver no grafo").
 */
export function ExternalLink({ href, children, variant = "inline" }: {
  href: string | null | undefined;
  children: ReactNode;
  variant?: "inline" | "button";
}) {
  if (!href || !isAllowedExternalUrl(href)) return null;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      className={cn(
        // `relative`: the hidden hint is absolutely positioned; without its own containing block it would
        // escape a scrolling table region and widen the whole page at phone width.
        "relative inline-flex items-center gap-1.5",
        variant === "button"
          ? "min-h-11 rounded-md border border-ink px-4 font-bold text-ink no-underline"
          : "font-bold text-amendment",
      )}
    >
      <span>{children}</span>
      <ExternalLinkIcon aria-hidden className="size-4 shrink-0" />
      <span className="sr-only"> ({EXTERNAL_LINK_LABELS.newTab})</span>
    </a>
  );
}
