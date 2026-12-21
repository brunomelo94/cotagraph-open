// Official parliamentarian photos (ADR-025): hotlinked from the houses' own servers, never stored.

/** Initials of a person's parliamentary name: first and last significant word ("Zé do Carmo" -> "ZC"). */
export function initialsOf(name: string): string {
  const particles = new Set(["da", "das", "de", "do", "dos", "e"]);
  const words = name
    .normalize("NFC")
    .split(/[\s\-.]+/)
    .filter((w) => w.length > 0 && !particles.has(w.toLowerCase()));
  const first = words[0];
  if (!first) return "?";
  const last = words.length > 1 ? words[words.length - 1] : "";
  return `${[...first][0]}${last ? [...last][0] : ""}`.toLocaleUpperCase("pt-BR");
}

/**
 * Only an https URL on the official `.leg.br` hosts is ever put in an `<img src>`: the backend already
 * stores nothing else, this keeps the component safe against any other value the API might carry.
 */
export function officialPhotoSrc(url: unknown): string | null {
  if (typeof url !== "string" || url.length === 0 || url.length > 500) return null;
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:" || !parsed.hostname.toLowerCase().endsWith(".leg.br")) return null;
    return parsed.toString();
  } catch {
    return null;
  }
}
