import { useState } from "react";
import { Link, useLocation } from "react-router-dom";
import * as Dialog from "@radix-ui/react-dialog";
import { Menu, Search, X } from "lucide-react";
import { ThemeToggle } from "@/components/ds/ThemeToggle";
import { SearchBox } from "@/components/search/SearchBox";
import type { NavItem } from "./TopBar";

const iconButton =
  "inline-flex size-11 items-center justify-center rounded-md border border-rule bg-surface text-ink";

export function MobileNav({ items }: { items: NavItem[] }) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const { pathname } = useLocation();
  return (
    <div className="ml-auto flex items-center gap-2 lg:hidden">
      <Dialog.Root open={searchOpen} onOpenChange={setSearchOpen}>
        <Dialog.Trigger className={iconButton} aria-label="Buscar">
          <Search className="size-5" aria-hidden />
        </Dialog.Trigger>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 bg-ink/40" />
          <Dialog.Content
            aria-describedby={undefined}
            className="fixed inset-x-0 top-0 border-b border-rule bg-surface p-4"
          >
            <Dialog.Title className="sr-only">Buscar</Dialog.Title>
            <SearchBox autoFocus onNavigate={() => setSearchOpen(false)} />
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
      <Dialog.Root open={menuOpen} onOpenChange={setMenuOpen}>
        <Dialog.Trigger className={iconButton} aria-label="Abrir menu">
          <Menu className="size-5" aria-hidden />
        </Dialog.Trigger>
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 bg-ink/40" />
          <Dialog.Content
            aria-describedby={undefined}
            className="fixed inset-y-0 right-0 flex w-72 max-w-[85vw] flex-col gap-4 border-l border-rule bg-surface p-4"
          >
            <div className="flex items-center justify-between">
              <Dialog.Title className="text-label text-muted-foreground">Menu</Dialog.Title>
              <Dialog.Close className={iconButton} aria-label="Fechar menu">
                <X className="size-5" aria-hidden />
              </Dialog.Close>
            </div>
            <nav aria-label="Principal (menu)" className="flex flex-col">
              {items.map((item) => {
                const active = item.match(pathname);
                return (
                  <Link
                    key={item.label}
                    to={item.href}
                    onClick={() => setMenuOpen(false)}
                    aria-current={active ? "page" : undefined}
                    className={`border-b border-rule py-3 text-body no-underline ${active ? "font-bold text-ink" : "text-ink"}`}
                  >
                    {item.label}
                  </Link>
                );
              })}
            </nav>
            <ThemeToggle />
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
