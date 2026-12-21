import type { Page } from "@playwright/test";

// Official photos are hotlinked from the houses' servers (ADR-025). Browser tests never depend on those
// servers (offline CI, changing photos): every request to a `.leg.br` host is answered here instead.

// A 1x1 mid-grey PNG; `object-cover` stretches it to the avatar, so screenshots are deterministic.
const GREY_PNG = Buffer.from(
  "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGPo6p8CAANUAa4X5OZNAAAAAElFTkSuQmCC",
  "base64",
);

export const PHOTO_URL = "https://www.camara.leg.br/internet/deputado/bandep/204379.jpg";
export const BROKEN_PHOTO_URL = "https://www.camara.leg.br/internet/deputado/bandep/0.jpg";

/** Serves the grey PNG for every official photo URL except `BROKEN_PHOTO_URL` (404, like a removed photo). */
export async function stubOfficialPhotos(page: Page) {
  await page.route(/^https:\/\/[^/]*\.leg\.br\//, (route) =>
    route.request().url() === BROKEN_PHOTO_URL
      ? route.fulfill({ status: 404, contentType: "text/html", body: "not found" })
      : route.fulfill({ status: 200, contentType: "image/png", body: GREY_PNG }),
  );
}

/**
 * Rewrites the `photo_url` of a JSON API response: `pick(item, index)` returns the URL (or null) for each
 * item of the list at `listKey` (or for the object itself when `listKey` is null). Everything else is the
 * real response, so the page under test still shows the loaded data.
 */
export async function withPhotos(
  page: Page,
  urlPattern: RegExp,
  listKey: string | null,
  pick: (item: Record<string, unknown>, index: number) => string | null,
) {
  await page.route(urlPattern, async (route) => {
    const response = await route.fetch();
    if (!response.ok()) return route.fulfill({ response });
    const body = await response.json();
    if (listKey === null) body.photo_url = pick(body, 0);
    else (body[listKey] as Record<string, unknown>[]).forEach((item, i) => (item.photo_url = pick(item, i)));
    return route.fulfill({ response, json: body });
  });
}
