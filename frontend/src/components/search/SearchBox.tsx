import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { api } from "@/api/client";
import type { SearchItem } from "@/api/types";
import { Avatar } from "@/components/ds/Avatar";
import { searchItemHref } from "@/lib/labels";
import { formatCurrency as fmtCurrency } from "@/utils/format";

const MIN_CHARS = 2;
const DEBOUNCE_MS = 250;

// Stable id for a result's `role="option"` element, referenced by the
// input's `aria-activedescendant` so keyboard highlighting is announced to
// screen readers even though DOM focus never leaves the input.
function optionId(item: SearchItem): string {
  return `search-option-${item.type}-${item.id}`;
}

/**
 * Universal search box mounted in the app shell top bar and mobile search dialog.
 * Debounces input, queries the
 * `/api/v1/search` endpoint, and renders results grouped by entity type: Parlamentares (people),
 * Autores de emendas (collective, unresolved and unclassified authors, v2 only) and Empresas
 * (suppliers).
 * Keyboard support: `/` focuses from anywhere, arrows move the highlight,
 * `Enter` opens the highlighted result, `Escape` clears and blurs.
 */
export function SearchBox({
  autoFocus = false,
  onNavigate,
}: { autoFocus?: boolean; onNavigate?: () => void } = {}) {
  const [term, setTerm] = useState("");
  const [debouncedTerm, setDebouncedTerm] = useState("");
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const navigate = useNavigate();

  useEffect(() => {
    const t = setTimeout(() => setDebouncedTerm(term.trim()), DEBOUNCE_MS);
    return () => clearTimeout(t);
  }, [term]);

  useEffect(() => {
    setHighlight(0);
  }, [debouncedTerm]);

  const enabled = debouncedTerm.length >= MIN_CHARS;

  const { data, isFetching, error } = useQuery({
    queryKey: ["search", debouncedTerm],
    queryFn: () => api.search(debouncedTerm),
    enabled,
    staleTime: 30_000,
  });

  const items = enabled ? (data?.items ?? []) : [];
  const people = useMemo(() => items.filter((i) => i.type === "person" || i.type === "deputy"), [items]);
  const authors = useMemo(() => items.filter((i) => i.type === "author"), [items]);
  const companies = useMemo(() => items.filter((i) => i.type === "company" || i.type === "supplier"), [items]);
  const flatItems = useMemo(() => [...people, ...authors, ...companies], [people, authors, companies]);

  const showDropdown = open && term.trim().length >= MIN_CHARS;
  const activeDescendantId =
    showDropdown && flatItems[highlight] ? optionId(flatItems[highlight]) : undefined;

  const goTo = useCallback(
    (item: SearchItem) => {
      setTerm("");
      setDebouncedTerm("");
      setOpen(false);
      inputRef.current?.blur();
      navigate(searchItemHref(item));
      onNavigate?.();
    },
    [navigate, onNavigate]
  );

  // "/" focuses the search box from anywhere, unless already typing elsewhere.
  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      if (e.key !== "/" || document.activeElement === inputRef.current) return;
      // Hidden (display:none) instance, e.g. the desktop box below 1024px: leave the key alone.
      if (inputRef.current?.offsetParent === null) return;
      const tag = (document.activeElement?.tagName ?? "").toLowerCase();
      if (tag === "input" || tag === "textarea") return;
      e.preventDefault();
      inputRef.current?.focus();
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  useEffect(() => {
    function onClickOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onClickOutside);
    return () => document.removeEventListener("mousedown", onClickOutside);
  }, []);

  function onKeyDownInput(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Escape") {
      setTerm("");
      setDebouncedTerm("");
      setOpen(false);
      inputRef.current?.blur();
      return;
    }
    if (!showDropdown || flatItems.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setHighlight((h) => Math.min(h + 1, flatItems.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setHighlight((h) => Math.max(h - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      const item = flatItems[highlight];
      if (item) goTo(item);
    }
  }

  return (
    <div ref={containerRef} className="relative w-full">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden />
        <input
          ref={inputRef}
          autoFocus={autoFocus}
          aria-label="Buscar parlamentar, empresa ou CNPJ"
          type="text"
          value={term}
          onChange={(e) => {
            setTerm(e.target.value);
            setOpen(true);
          }}
          onFocus={() => setOpen(true)}
          onKeyDown={onKeyDownInput}
          placeholder="Buscar parlamentar, empresa ou CNPJ"
          role="combobox"
          aria-expanded={showDropdown}
          aria-controls="search-listbox"
          aria-autocomplete="list"
          aria-activedescendant={activeDescendantId}
          className="min-h-11 w-full rounded-md border border-rule bg-surface py-2 pl-9 pr-3 text-body text-ink placeholder:text-muted-foreground focus:outline-none focus:ring-2 focus:ring-ink"
        />
      </div>

      {showDropdown && !isFetching && !error && items.length === 0 && (
        <div className="absolute right-0 z-50 mt-1 w-[min(32rem,calc(100vw-2rem))] rounded-md border border-rule bg-surface px-3 py-3 text-body text-muted-foreground shadow-lg">
          Nenhum resultado para &quot;{term.trim()}&quot;
        </div>
      )}

      {showDropdown && (isFetching || error || items.length > 0) && (
        <div
          id="search-listbox"
          role="listbox"
          aria-label="Resultados da busca"
          className="absolute right-0 z-50 mt-1 max-h-96 w-[min(32rem,calc(100vw-2rem))] overflow-y-auto rounded-md border border-rule bg-surface text-left shadow-lg"
        >
          {isFetching && !data && (
            <div className="px-3 py-3 text-body text-muted-foreground">Buscando…</div>
          )}

          {!isFetching && error && (
            <div className="px-3 py-3 text-body text-danger">
              Não foi possível buscar agora. Tente novamente.
            </div>
          )}

          {people.length > 0 && (
            <div role="group" aria-label="Parlamentares">
              <div className="px-3 pt-2 pb-1 text-label text-muted-foreground">
                Parlamentares
              </div>
              {people.map((item) => (
                <SearchResultOption
                  key={item.entity_id}
                  id={optionId(item)}
                  item={item}
                  active={flatItems.indexOf(item) === highlight}
                  onSelect={() => goTo(item)}
                />
              ))}
            </div>
          )}

          {authors.length > 0 && (
            <div role="group" aria-label="Autores de emendas">
              <div className="px-3 pt-2 pb-1 text-label text-muted-foreground">
                Autores de emendas
              </div>
              {authors.map((item) => (
                <SearchResultOption
                  key={item.entity_id}
                  id={optionId(item)}
                  item={item}
                  active={flatItems.indexOf(item) === highlight}
                  onSelect={() => goTo(item)}
                />
              ))}
            </div>
          )}

          {companies.length > 0 && (
            <div role="group" aria-label="Empresas">
              <div className="px-3 pt-2 pb-1 text-label text-muted-foreground">
                Empresas
              </div>
              {companies.map((item) => (
                <SearchResultOption
                  key={item.entity_id}
                  id={optionId(item)}
                  item={item}
                  active={flatItems.indexOf(item) === highlight}
                  onSelect={() => goTo(item)}
                />
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function SearchResultOption({
  id,
  item,
  active,
  onSelect,
}: {
  id: string;
  item: SearchItem;
  active: boolean;
  onSelect: () => void;
}) {
  return (
    <div
      id={id}
      role="option"
      aria-selected={active}
      // onMouseDown (not onClick) fires before the input's blur/outside-click
      // handlers, so the click reliably registers before the dropdown closes.
      onMouseDown={(e) => {
        e.preventDefault();
        onSelect();
      }}
      className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 text-body transition-colors ${
        active ? "bg-amendment-soft" : "hover:bg-ground"
      }`}
    >
      <div className="flex min-w-0 items-center gap-3">
        {(item.type === "person" || item.type === "deputy") && (
          <Avatar name={item.name} src={item.photo_url} size="sm" decorative />
        )}
        <div className="min-w-0">
          <div className="truncate font-medium text-ink">{item.name}</div>
          <div className="truncate text-caption">{item.subtitle}</div>
        </div>
      </div>
      <div className="shrink-0 text-right font-mono text-caption tabular-nums text-muted-foreground">
        {fmtCurrency(item.total_brl)}
      </div>
    </div>
  );
}
