import { test, expect } from "@playwright/test";
import type { PeerDistribution } from "../../src/api/types";
import { findForbiddenTerms } from "../../src/lib/indicators";
import {
  buildBeeswarmLayout,
  buildPeerBenchmarkRows,
  formatPeerSummaryCopy,
} from "../../src/lib/peerDistribution";

function sampleDistribution(overrides: Partial<PeerDistribution> = {}): PeerDistribution {
  return {
    person_id: 1052,
    name: "Davi Alcolumbre",
    house: "senado",
    metric: "amendments",
    period: "active",
    person_is_active: true,
    scope_count: 5,
    min_brl: 0,
    p25_brl: 50_000_000,
    median_brl: 108_000_000,
    p75_brl: 200_000_000,
    p90_brl: 300_000_000,
    max_brl: 335_500_000,
    person_brl: 335_500_000,
    percentile: 90.0,
    ratio_to_median: 3.11,
    peers: [
      { person_id: 1, name: "Peer A", party: "PT", uf: "BA", brl: 0 },
      { person_id: 2, name: "Peer B", party: "MDB", uf: "PA", brl: 50_000_000 },
      { person_id: 3, name: "Peer C", party: "PSD", uf: "MG", brl: 108_000_000 },
      { person_id: 4, name: "Peer D", party: "PL", uf: "RJ", brl: 200_000_000 },
      { person_id: 1052, name: "Davi Alcolumbre", party: "UNIÃO", uf: "AP", brl: 335_500_000 },
    ],
    ...overrides,
  };
}

test.describe("peer distribution beeswarm layout", () => {
  test("produces deterministic coordinates inside bounds with selected person painted last", () => {
    const dist = sampleDistribution();
    const layoutA = buildBeeswarmLayout(dist, { width: 640, height: 180 });
    const layoutB = buildBeeswarmLayout(dist, { width: 640, height: 180 });

    expect(layoutA.dots).toEqual(layoutB.dots);
    expect(layoutA.dots).toHaveLength(5);
    expect(layoutA.dots[layoutA.dots.length - 1].personId).toBe(1052);
    expect(layoutA.dots[layoutA.dots.length - 1].isSelected).toBe(true);

    for (const dot of layoutA.dots) {
      expect(Number.isFinite(dot.cx)).toBe(true);
      expect(Number.isFinite(dot.cy)).toBe(true);
      expect(dot.cy).toBeGreaterThanOrEqual(layoutA.plotTop);
      expect(dot.cy).toBeLessThanOrEqual(layoutA.plotBottom);
    }
    expect(layoutA.xMedian).toBeGreaterThan(layoutA.xP25);
    expect(layoutA.xP75).toBeGreaterThan(layoutA.xMedian);
  });

  test("handles dense identical values (e.g. 600 peers at zero) without escaping SVG bounds", () => {
    const densePeers = Array.from({ length: 650 }, (_, i) => ({
      person_id: i + 1,
      name: `Parlamentar ${i + 1}`,
      party: "PT",
      uf: "SP",
      brl: i < 400 ? 0 : (i - 399) * 500_000,
    }));
    const layout = buildBeeswarmLayout(
      sampleDistribution({
        person_id: 1,
        name: "Parlamentar 1",
        house: "camara",
        scope_count: densePeers.length,
        person_brl: 0,
        median_brl: 0,
        ratio_to_median: null,
        peers: densePeers,
      }),
      { width: 358, height: 170 },
    );

    expect(layout.dots).toHaveLength(650);
    for (const dot of layout.dots) {
      expect(dot.cy).toBeGreaterThanOrEqual(layout.plotTop);
      expect(dot.cy).toBeLessThanOrEqual(layout.plotBottom);
    }
  });

  test("produces strictly neutral Portuguese summary copy and benchmark table rows", () => {
    const dist = sampleDistribution();
    const copy = formatPeerSummaryCopy(dist);
    expect(copy).toContain("Senado Federal");
    expect(copy).toContain("90º percentil");
    expect(findForbiddenTerms(copy)).toEqual([]);

    const zeroMedianCopy = formatPeerSummaryCopy(sampleDistribution({ median_brl: 0, ratio_to_median: null }));
    expect(zeroMedianCopy).not.toContain("NaN");
    expect(zeroMedianCopy).not.toContain("Infinity");
    expect(findForbiddenTerms(zeroMedianCopy)).toEqual([]);

    const rows = buildPeerBenchmarkRows(dist);
    expect(rows).toHaveLength(7);
    expect(rows.map((r) => r.label)).toContain("Mediana (P50)");
  });
});
