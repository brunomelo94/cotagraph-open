import { useQuery } from "@tanstack/react-query";
import { api, ApiError } from "@/api/client";
import type { DataProfile } from "@/api/types";

export type ReadSource = "legacy" | "v2";

export interface DataSource {
  /** false until the first answer; pages that pick an endpoint by source wait for it. */
  ready: boolean;
  source: ReadSource;
  /** The data profile; null under legacy (the route is 404 there) or when the lookup failed. */
  profile: DataProfile | null;
}

/**
 * Which read source the API serves, discovered from `GET /meta/data-profile`: 200 = v2 (with the
 * data profile), 404 = legacy. Any other failure degrades to "legacy": the legacy-shaped routes
 * answer under both sources, so the pages stay usable with fewer v2 niceties.
 */
export function useDataSource(): DataSource {
  const query = useQuery<DataProfile | null>({
    queryKey: ["dataProfile"],
    queryFn: async () => {
      try {
        return await api.meta.dataProfile();
      } catch (err) {
        if (err instanceof ApiError && err.status === 404) return null;
        throw err;
      }
    },
    staleTime: 5 * 60_000,
    retry: 1,
  });
  const profile = query.data ?? null;
  return {
    ready: !query.isPending,
    source: profile ? "v2" : "legacy",
    profile,
  };
}
