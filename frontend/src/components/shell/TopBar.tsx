import { Link, useLocation } from "react-router-dom";
import { cn } from "@/lib/utils";
import { Logo } from "@/components/ds/Logo";
import { ThemeToggle } from "@/components/ds/ThemeToggle";
import { SearchBox } from "@/components/search/SearchBox";
import { MobileNav } from "./MobileNav";

export type NavItem = { label: string; href: string; match: (p: string) => boolean };

/**
 * The main navigation. The people entry is "Parlamentares" (deputies and senators, CC-1) under v2 and
 * "Deputados" under legacy, which only holds deputies; it matches both URL families because the
 * deputy URLs stay valid as compatibility aliases. Authors and suppliers belong to their parents.
 */
export function navItems(lastGraphUrl: string, legacy = false): NavItem[] {
  return [
    { label: "Painel", href: "/", match: (p) => p === "/" },
    {
      label: legacy ? "Deputados" : "Parlamentares",
      href: legacy ? "/deputies" : "/people",
      match: (p) => p.startsWith("/deputies") || p.startsWith("/people") || p.startsWith("/authors"),
    },
    { label: "Empresas", href: "/companies", match: (p) => p.startsWith("/companies") || p.startsWith("/suppliers") },
    { label: "Indicadores", href: "/indicadores", match: (p) => p.startsWith("/indicadores") },
    { label: "Grafo", href: lastGraphUrl, match: (p) => p.startsWith("/graph") },
  ];
}

export function TopBar({ items }: { items: NavItem[] }) {
  const { pathname } = useLocation();
  return (
    <header className="border-b-2 border-ink bg-ground">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-6 px-4 sm:px-6">
        <Logo />
        <nav aria-label="Principal" className="hidden items-center gap-5 lg:flex">
          {items.map((item) => {
            const active = item.match(pathname);
            return (
              <Link
                key={item.label}
                to={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "text-label px-1.5 py-1 no-underline",
                  active ? "bg-indicator text-on-indicator" : "text-muted-foreground hover:text-ink"
                )}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
        <div className="ml-auto hidden w-80 lg:block">
          <SearchBox />
        </div>
        <div className="hidden lg:block">
          <ThemeToggle />
        </div>
        <MobileNav items={items} />
      </div>
    </header>
  );
}
