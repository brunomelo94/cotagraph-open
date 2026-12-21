import type { Page } from "@playwright/test";

export type LayoutIssue = { kind: "page-overflow" | "clipped" | "overlap"; detail: string };

/** DOM geometry checks. Exclusions: .sr-only, text-overflow:ellipsis, fixed/absolute layers. */
export async function layoutIssues(page: Page): Promise<LayoutIssue[]> {
  return page.evaluate(() => {
    const issues: { kind: "page-overflow" | "clipped" | "overlap"; detail: string }[] = [];
    const doc = document.documentElement;
    if (doc.scrollWidth > window.innerWidth + 1) {
      issues.push({ kind: "page-overflow", detail: `scrollWidth ${doc.scrollWidth} > viewport ${window.innerWidth}` });
    }
    const srOnly = (el: Element) => {
      for (let e: Element | null = el; e; e = e.parentElement) {
        if (e.classList.contains("sr-only")) return true;
        const r = e.getBoundingClientRect();
        if (getComputedStyle(e).clip === "rect(0px, 0px, 0px, 0px)" || (r.width <= 1 && r.height <= 1)) return true;
      }
      return false;
    };
    const layered = (el: Element) => {
      for (let e: Element | null = el; e && e !== document.body; e = e.parentElement) {
        const p = getComputedStyle(e).position;
        if (p === "fixed" || p === "absolute" || p === "sticky") return true;
      }
      return false;
    };
    const visible = (el: Element) => {
      const r = el.getBoundingClientRect();
      const s = getComputedStyle(el);
      return r.width > 0 && r.height > 0 && s.visibility !== "hidden" && s.display !== "none" && Number(s.opacity) > 0;
    };
    const label = (el: Element) => `${el.tagName.toLowerCase()} "${(el.textContent ?? "").trim().slice(0, 50)}"`;
    const hasOwnText = (el: Element) =>
      Array.from(el.childNodes).some((n) => n.nodeType === Node.TEXT_NODE && (n.textContent ?? "").trim() !== "");

    const textEls = Array.from(document.querySelectorAll("body *")).filter(
      (el) => hasOwnText(el) && visible(el) && !srOnly(el)
    );

    for (const el of textEls) {
      if (!(el instanceof HTMLElement)) continue;
      const s = getComputedStyle(el);
      if (s.textOverflow === "ellipsis") continue;
      if ((s.overflowX === "hidden" || s.overflowX === "clip") && el.scrollWidth > el.clientWidth + 1) {
        issues.push({ kind: "clipped", detail: `${label(el)} scrollWidth ${el.scrollWidth} > ${el.clientWidth}` });
      }
    }

    const boxes = textEls
      .filter((el) => !layered(el))
      .map((el) => ({ el, r: el.getBoundingClientRect() }));
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        const a = boxes[i], b = boxes[j];
        if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
        const w = Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left);
        const h = Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top);
        if (w <= 0 || h <= 0) continue;
        const area = w * h;
        const smaller = Math.min(a.r.width * a.r.height, b.r.width * b.r.height);
        if (area > 4 && area / smaller > 0.1) {
          issues.push({ kind: "overlap", detail: `${label(a.el)} ∩ ${label(b.el)} (${Math.round((area / smaller) * 100)}%)` });
        }
      }
    }
    return issues;
  });
}
