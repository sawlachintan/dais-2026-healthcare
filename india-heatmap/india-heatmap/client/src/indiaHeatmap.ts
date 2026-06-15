export type HeatMetric = 'gap' | 'accur';

export interface HeatmapPoint {
  id: number;
  lat: number;
  lng: number;
  gap: number;
  accur: number;
}

export interface HeatmapSummary {
  totalPoints: number;
  avgGap: number;
  avgAccuracy: number;
  hotspotCount: number;
  minLat: number;
  maxLat: number;
  minLng: number;
  maxLng: number;
}

export interface HeatmapResponse {
  sourceTable: string;
  generatedAt: string;
  summary: HeatmapSummary;
  points: HeatmapPoint[];
}

export const HEAT_METRICS: Record<HeatMetric, { label: string; description: string }> = {
  gap: {
    label: 'Gap intensity',
    description: 'Shows the distribution of gap values across India.',
  },
  accur: {
    label: 'Accuracy intensity',
    description: 'Shows the distribution of accuracy values across India.',
  },
};

export function getMetricValue(point: HeatmapPoint, metric: HeatMetric) {
  return metric === 'gap' ? point.gap : point.accur;
}

export function topPoints(points: HeatmapPoint[], metric: HeatMetric, limit = 5) {
  return [...points]
    .sort((left, right) => getMetricValue(right, metric) - getMetricValue(left, metric))
    .slice(0, limit);
}

export function filterPointsByAccuracy(points: HeatmapPoint[], minimumAccuracy: number) {
  return points.filter((point) => point.accur >= minimumAccuracy);
}

export function summarizePoints(points: HeatmapPoint[]) {
  const totalPoints = points.length;

  if (totalPoints === 0) {
    return {
      totalPoints: 0,
      avgGap: 0,
      avgAccuracy: 0,
    };
  }

  const totals = points.reduce(
    (accumulator, point) => {
      accumulator.gap += point.gap;
      accumulator.accuracy += point.accur;
      return accumulator;
    },
    { gap: 0, accuracy: 0 },
  );

  return {
    totalPoints,
    avgGap: totals.gap / totalPoints,
    avgAccuracy: totals.accuracy / totalPoints,
  };
}

export function formatPercent(value: number) {
  return `${Math.round(value)}%`;
}
