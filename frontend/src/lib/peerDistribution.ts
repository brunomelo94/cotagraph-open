import { scaleLinear } from "d3-scale";
import type { PeerDistribution, PeerMetric, PeerPeriod, PeerPoint } from "@/api/types";
import { houseLabel } from "@/lib/labels";
import { formatCurrency, formatCurrencyFull, formatNumber } from "@/utils/format";

export const PEER_METRIC_LABELS: Record<PeerMetric, string> = {
  amendments: "Emendas",
  quota: "Cota parlamentar",
  total: "Total unificado",
};

export const PEER_PERIOD_LABELS: Record<PeerPeriod, string> = {
  active: "Em exercício",
  all: "Todos na Casa",
};

export interface BeeswarmDot {
  personId: number;
  name: string;
  party: string | null;
  uf: string | null;
  brl: number;
  cx: number;
  cy: number;
  r: number;
  isSelected: boolean;
}

export interface BeeswarmTick {
  value: number;
  x: number;
  label: string;
}

export interface BeeswarmLayout {
  width: number;
  height: number;
  plotLeft: number;
  plotRight: number;
  plotTop: number;
  plotBottom: number;
  dotRadius: number;
  xP25: number;
  xMedian: number;
  xP75: number;
  xP90: number;
  ticks: BeeswarmTick[];
  dots: BeeswarmDot[];
}

export function buildBeeswarmLayout(
  dist: PeerDistribution,
  opts: { width: number; height: number },
): BeeswarmLayout {
  const width = opts.width;
  const height = opts.height;
  const margin = {
    top: 26,
    right: width < 440 ? 16 : 24,
    bottom: 32,
    left: width < 440 ? 16 : 24,
  };
  const plotLeft = margin.left;
  const plotRight = Math.max(plotLeft + 40, width - margin.right);
  const plotTop = margin.top;
  const plotBottom = Math.max(plotTop + 40, height - margin.bottom);
  const midY = (plotTop + plotBottom) / 2;

  const minVal = Math.min(0, dist.min_brl, dist.person_brl);
  const maxVal = Math.max(dist.max_brl, dist.person_brl, 1);
  const xScale = scaleLinear().domain([minVal, maxVal]).range([plotLeft, plotRight]).nice();

  const dotRadius = dist.scope_count > 400 ? 2.6 : dist.scope_count > 120 ? 3.3 : 4.2;
  const selectedRadius = width < 440 ? 5.5 : 6;
  const step = dotRadius * 2 + 1;
  const maxDy = Math.max(4, (plotBottom - plotTop) / 2 - selectedRadius - 2);

  // Deterministic dodgeY: peers are already ordered by (brl ASC, person_id ASC).
  const sortedPeers: PeerPoint[] = [...dist.peers].sort((a, b) =>
    a.brl !== b.brl ? a.brl - b.brl : a.person_id - b.person_id,
  );

  const placed: { cx: number; cy: number }[] = [];
  const stepDistSq = step * step;
  const maxLanes = Math.max(1, Math.floor((2 * maxDy) / step));

  const pickY = (cx: number, personId: number): number => {
    // Check collision against recently placed dots within horizontal reach `step`.
    const nearby: { cx: number; cy: number }[] = [];
    for (let i = placed.length - 1; i >= 0; i -= 1) {
      if (cx - placed[i].cx >= step) break;
      nearby.push(placed[i]);
    }

    const candidates: number[] = [0];
    for (let k = 1; k <= maxLanes; k += 1) {
      const offset = Math.ceil(k / 2) * step;
      candidates.push(k % 2 === 1 ? -offset : offset);
    }

    for (const dy of candidates) {
      if (Math.abs(dy) > maxDy) continue;
      const cy = midY + dy;
      let collides = false;
      for (const n of nearby) {
        const dx = cx - n.cx;
        const ddy = cy - n.cy;
        if (dx * dx + ddy * ddy < stepDistSq) {
          collides = true;
          break;
        }
      }
      if (!collides) return cy;
    }

    // Overflow fallback for extreme ties (e.g. hundreds of peers at R$ 0): deterministic
    // golden-ratio distribution within [-maxDy, +maxDy] so dots never escape the SVG bounds.
    const frac = ((personId * 0.6180339887498949) % 1) * 2 - 1;
    return midY + frac * maxDy;
  };

  const dots: BeeswarmDot[] = [];
  let selectedDot: BeeswarmDot | null = null;

  for (const peer of sortedPeers) {
    const cx = xScale(peer.brl);
    const isSelected = peer.person_id === dist.person_id;
    const cy = pickY(cx, peer.person_id);
    placed.push({ cx, cy });
    const dot: BeeswarmDot = {
      personId: peer.person_id,
      name: peer.name,
      party: peer.party,
      uf: peer.uf,
      brl: peer.brl,
      cx,
      cy,
      r: isSelected ? selectedRadius : dotRadius,
      isSelected,
    };
    if (isSelected) {
      selectedDot = dot;
    } else {
      dots.push(dot);
    }
  }

  // Always render the highlighted parliamentarian last (on top).
  if (selectedDot) {
    dots.push(selectedDot);
  } else {
    dots.push({
      personId: dist.person_id,
      name: dist.name,
      party: null,
      uf: null,
      brl: dist.person_brl,
      cx: xScale(dist.person_brl),
      cy: midY,
      r: selectedRadius,
      isSelected: true,
    });
  }

  // Select well-spaced X-axis ticks so SVG <text> labels never collide on 360px/390px screens.
  const minPixelGap = width < 440 ? 96 : 112;
  const rawTicks = xScale.ticks(width < 440 ? 4 : 5);
  const ticks: BeeswarmTick[] = [];
  let lastTickX = -Infinity;
  for (const t of rawTicks) {
    const x = xScale(t);
    if (x < plotLeft - 4 || x > plotRight + 4) continue;
    if (x - lastTickX >= minPixelGap) {
      ticks.push({ value: t, x, label: t === 0 ? "R$ 0" : formatCurrency(t) });
      lastTickX = x;
    }
  }

  return {
    width,
    height,
    plotLeft,
    plotRight,
    plotTop,
    plotBottom,
    dotRadius,
    xP25: xScale(dist.p25_brl),
    xMedian: xScale(dist.median_brl),
    xP75: xScale(dist.p75_brl),
    xP90: xScale(dist.p90_brl),
    ticks,
    dots,
  };
}

export function formatPeerSummaryCopy(dist: PeerDistribution): string {
  const house = houseLabel(dist.house);
  const scopeLabel =
    dist.period === "active"
      ? `${formatNumber(dist.scope_count)} pares em exercício`
      : `${formatNumber(dist.scope_count)} parlamentares cadastrados`;
  const pct = Math.round(dist.percentile);
  const ratioText =
    dist.ratio_to_median != null && Number.isFinite(dist.ratio_to_median)
      ? `${formatNumber(dist.ratio_to_median)}× a mediana da Casa, de ${formatCurrency(dist.median_brl)}`
      : `mediana da Casa: ${formatCurrency(dist.median_brl)}`;

  return `${dist.name}: ${formatCurrency(dist.person_brl)} · ${pct}º percentil entre ${scopeLabel} no grupo ${house} (${ratioText}).`;
}

export interface PeerBenchmarkRow {
  id: string;
  label: string;
  valueBrl: number;
  note: string;
}

export function buildPeerBenchmarkRows(dist: PeerDistribution): PeerBenchmarkRow[] {
  return [
    { id: "min", label: "Mínimo", valueBrl: dist.min_brl, note: "Menor valor do grupo" },
    { id: "p25", label: "1º quartil (P25)", valueBrl: dist.p25_brl, note: "25% do grupo até este valor" },
    { id: "median", label: "Mediana (P50)", valueBrl: dist.median_brl, note: "Valor central do grupo" },
    { id: "p75", label: "3º quartil (P75)", valueBrl: dist.p75_brl, note: "75% do grupo até este valor" },
    { id: "p90", label: "90º percentil (P90)", valueBrl: dist.p90_brl, note: "90% do grupo até este valor" },
    { id: "max", label: "Máximo", valueBrl: dist.max_brl, note: "Maior valor do grupo" },
    {
      id: "selected",
      label: dist.name,
      valueBrl: dist.person_brl,
      note: `${Math.round(dist.percentile)}º percentil · ${formatCurrencyFull(dist.person_brl)}`,
    },
  ];
}
