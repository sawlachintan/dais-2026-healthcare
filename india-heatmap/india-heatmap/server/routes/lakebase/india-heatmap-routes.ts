import { Application } from 'express';

interface AppKitWithLakebase {
  lakebase: {
    query(text: string, params?: unknown[]): Promise<{ rows: Record<string, unknown>[] }>;
  };
  server: {
    extend(fn: (app: Application) => void): void;
  };
}

interface HeatmapPointRow {
  id: number;
  lat: number;
  lng: number;
  gap: number;
  accur: number;
}

interface HeatmapSummaryRow {
  total_points: number | string | null;
  avg_gap: number | string | null;
  avg_accur: number | string | null;
  hotspot_count: number | string | null;
  min_lat: number | string | null;
  max_lat: number | string | null;
  min_lng: number | string | null;
  max_lng: number | string | null;
}

const POINTS_SQL = `
  SELECT
    id,
    lat::double precision AS lat,
    lng::double precision AS lng,
    COALESCE(gap::double precision, 0) AS gap,
    COALESCE(accur::double precision, 0) AS accur
  FROM public.data
  WHERE lat IS NOT NULL
    AND lng IS NOT NULL
  ORDER BY id
`;

const SUMMARY_SQL = `
  SELECT
    COUNT(*)::int AS total_points,
    ROUND(AVG(gap)::numeric, 1) AS avg_gap,
    ROUND(AVG(accur)::numeric, 1) AS avg_accur,
    COUNT(*) FILTER (WHERE gap >= 75)::int AS hotspot_count,
    MIN(lat)::double precision AS min_lat,
    MAX(lat)::double precision AS max_lat,
    MIN(lng)::double precision AS min_lng,
    MAX(lng)::double precision AS max_lng
  FROM public.data
  WHERE lat IS NOT NULL
    AND lng IS NOT NULL
`;

const toNumber = (value: number | string | null | undefined) => Number(value ?? 0);

export function setupIndiaHeatmapRoutes(appkit: AppKitWithLakebase) {
  appkit.server.extend((app) => {
    app.get('/api/india-heatmap', async (_req, res) => {
      try {
        const [pointsResult, summaryResult] = await Promise.all([
          appkit.lakebase.query(POINTS_SQL),
          appkit.lakebase.query(SUMMARY_SQL),
        ]);

        const points = pointsResult.rows.map((row) => {
          const typedRow = row as Partial<HeatmapPointRow>;
          return {
            id: toNumber(typedRow.id),
            lat: toNumber(typedRow.lat),
            lng: toNumber(typedRow.lng),
            gap: toNumber(typedRow.gap),
            accur: toNumber(typedRow.accur),
          };
        });

        const summaryRow = (summaryResult.rows[0] ?? {}) as Partial<HeatmapSummaryRow>;

        res.json({
          sourceTable: 'public.data',
          generatedAt: new Date().toISOString(),
          summary: {
            totalPoints: toNumber(summaryRow.total_points),
            avgGap: toNumber(summaryRow.avg_gap),
            avgAccuracy: toNumber(summaryRow.avg_accur),
            hotspotCount: toNumber(summaryRow.hotspot_count),
            minLat: toNumber(summaryRow.min_lat),
            maxLat: toNumber(summaryRow.max_lat),
            minLng: toNumber(summaryRow.min_lng),
            maxLng: toNumber(summaryRow.max_lng),
          },
          points,
        });
      } catch (error) {
        console.error('[india-heatmap] Failed to load Lakebase data:', error);
        res.status(500).json({ error: 'Failed to load India heatmap data' });
      }
    });
  });
}
