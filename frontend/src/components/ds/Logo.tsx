import { Link } from "react-router-dom";

/** Bracket mark [ ● ] on a highlighter bar + wordmark (ADR-016). */
export function Logo() {
  return (
    <Link to="/" className="flex items-center gap-2 text-ink no-underline" aria-label="Cotagraph — início">
      <svg width="32" height="32" viewBox="0 0 38 38" aria-hidden="true">
        <path d="M11 6 H5 V32 H11" fill="none" stroke="currentColor" strokeWidth="3" />
        <path d="M27 6 H33 V32 H27" fill="none" stroke="currentColor" strokeWidth="3" />
        <rect x="11" y="16" width="16" height="7" fill="var(--indicator)" />
        <circle cx="19" cy="19.5" r="3.2" fill="currentColor" />
      </svg>
      <span className="font-display text-2xl font-bold">Cotagraph</span>
    </Link>
  );
}
