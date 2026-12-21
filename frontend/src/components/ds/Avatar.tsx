import { useState } from "react";
import { cn } from "@/lib/utils";
import { initialsOf, officialPhotoSrc } from "@/lib/photo";

// Official photo of a parliamentarian, with an initials fallback (ADR-025).
//   sm 32 px square  — table rows, search results, rankings (recognition next to the name)
//   md 48 px square  — graph node card
//   lg 72→96 px wide, 3:4 portrait — the person page header
// The photo is hotlinked from the house's own server: lazy, async-decoded, no referrer sent. The initials
// sit underneath at the same fixed size, so a slow photo never shifts the layout and a missing or failed
// one (no URL, 404, blocked) simply leaves the initials. `decorative` is for a photo that always sits next
// to the person's name (lists, cards): the name is already announced, so the image is hidden from readers.
const sizes = {
  sm: { box: "size-8", px: [32, 32], text: "text-xs" },
  md: { box: "size-12", px: [48, 48], text: "text-sm" },
  lg: { box: "h-24 w-[4.5rem] sm:h-32 sm:w-24", px: [96, 128], text: "text-2xl" },
} as const;

export type AvatarSize = keyof typeof sizes;

export function Avatar({ name, src, size = "sm", decorative = false, className }: {
  name: string;
  src?: string | null;
  size?: AvatarSize;
  decorative?: boolean;
  className?: string;
}) {
  const url = officialPhotoSrc(src);
  const [failedUrl, setFailedUrl] = useState<string | null>(null);
  const showPhoto = url !== null && failedUrl !== url;
  const { box, px, text } = sizes[size];
  const label = showPhoto ? `Foto oficial de ${name}` : `Sem foto oficial de ${name}`;

  return (
    <span
      data-avatar
      data-avatar-state={showPhoto ? "photo" : "initials"}
      {...(decorative ? { "aria-hidden": true } : { role: "img", "aria-label": label })}
      className={cn(
        "relative inline-flex shrink-0 select-none items-center justify-center overflow-hidden rounded-sm border border-rule bg-ground font-mono font-medium tracking-wider text-muted-foreground",
        box,
        text,
        className,
      )}
    >
      {initialsOf(name)}
      {showPhoto && (
        <img
          src={url}
          alt=""
          width={px[0]}
          height={px[1]}
          loading="lazy"
          decoding="async"
          referrerPolicy="no-referrer"
          onError={() => setFailedUrl(url)}
          className="absolute inset-0 size-full object-cover object-top"
        />
      )}
    </span>
  );
}
