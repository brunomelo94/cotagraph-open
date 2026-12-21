// The allow-list of external hosts a link may point to (ADR-023 §6, journalism plan A4).
// The backend builds every URL (backend/app/queries/external_links.py; its `ALLOWED_HOSTS` is this
// list's twin); the frontend renders a link only when its target is on the list, so a wrong or
// tampered URL in an API answer shows no link at all instead of sending a reader somewhere unofficial.
// These links are for humans: the pages answer 405 to non-browser clients, so nothing here fetches them.

export const ALLOWED_EXTERNAL_HOSTS: readonly string[] = [
  "portaldatransparencia.gov.br",
  "discricionarias.transferegov.sistema.gov.br",
];

/** True for an `https` URL on an allow-listed host, exactly (no sub-domain, no credentials). */
export function isAllowedExternalUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return false;
  }
  return (
    parsed.protocol === "https:" &&
    parsed.username === "" &&
    parsed.password === "" &&
    ALLOWED_EXTERNAL_HOSTS.includes(parsed.hostname)
  );
}
