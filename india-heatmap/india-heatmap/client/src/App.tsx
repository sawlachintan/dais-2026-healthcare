import { useEffect, useState } from 'react';
import {
  AlertCircle,
  Flame,
  MapPinned,
  RefreshCw,
  Sparkles,
  Activity,
} from 'lucide-react';
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Skeleton,
} from '@databricks/appkit-ui/react';
import type { ReactNode } from 'react';
import { IndiaHeatmapMap } from './components/IndiaHeatmapMap';
import { GenieWidget } from './components/GenieWidget';
import {
  formatPercent,
  HEAT_METRICS,
  topPoints,
  type HeatMetric,
  type HeatmapResponse,
} from './lib/indiaHeatmap';

function formatTimestamp(iso: string) {
  return new Intl.DateTimeFormat('en-US', {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(iso));
}

function MetricToggle({
  metric,
  onChange,
}: {
  metric: HeatMetric;
  onChange: (metric: HeatMetric) => void;
}) {
  return (
    <div className="inline-flex rounded-lg border bg-muted p-1">
      {(Object.keys(HEAT_METRICS) as HeatMetric[]).map((key) => {
        const active = key === metric;
        return (
          <Button
            key={key}
            type="button"
            size="sm"
            variant={active ? 'default' : 'outline'}
            onClick={() => onChange(key)}
            className="rounded-md"
          >
            {HEAT_METRICS[key].label}
          </Button>
        );
      })}
    </div>
  );
}

function StatCard({
  title,
  value,
  note,
  icon,
}: {
  title: string;
  value: string;
  note: string;
  icon: ReactNode;
}) {
  return (
    <Card>
      <CardContent className="p-5">
        <div className="flex items-start justify-between gap-3">
          <div className="space-y-1">
            <p className="text-sm text-muted-foreground">{title}</p>
            <p className="text-2xl font-semibold tracking-tight text-foreground">{value}</p>
            <p className="text-xs text-muted-foreground">{note}</p>
          </div>
          <div className="rounded-full border bg-muted p-2 text-muted-foreground">
            {icon}
          </div>
        </div>
      </CardContent>
    </Card>
  );
}

function LoadingState() {
  const statSkeletons = ['points', 'gap', 'accuracy', 'hotspots'];
  const hotspotSkeletons = ['row-1', 'row-2', 'row-3', 'row-4', 'row-5'];

  return (
    <div className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        {statSkeletons.map((key) => (
          <Card key={key}>
            <CardContent className="p-5">
              <Skeleton className="h-4 w-24 mb-3" />
              <Skeleton className="h-8 w-20 mb-2" />
              <Skeleton className="h-3 w-36" />
            </CardContent>
          </Card>
        ))}
      </div>

      <div className="grid gap-4 xl:grid-cols-[minmax(0,1.75fr)_minmax(320px,0.95fr)]">
        <Card className="min-h-[640px]">
          <CardContent className="p-5">
            <Skeleton className="h-[600px] w-full rounded-xl" />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Loading hotspot detail</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {hotspotSkeletons.map((key) => (
              <Skeleton key={key} className="h-12 w-full" />
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

function ErrorState({
  message,
  onRetry,
}: {
  message: string;
  onRetry: () => void;
}) {
  return (
    <Card className="border-destructive/30">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-destructive">
          <AlertCircle className="h-5 w-5" />
          Lakebase query failed
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-muted-foreground">{message}</p>
        <Button type="button" onClick={onRetry}>
          <RefreshCw className="mr-2 h-4 w-4" />
          Retry
        </Button>
      </CardContent>
    </Card>
  );
}

export default function App() {
  const [metric, setMetric] = useState<HeatMetric>('gap');
  const [data, setData] = useState<HeatmapResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadData = async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);

    try {
      const response = await fetch('/api/india-heatmap', { signal });
      if (!response.ok) {
        throw new Error(`Request failed with status ${response.status}`);
      }

      const json = (await response.json()) as HeatmapResponse;
      setData(json);
    } catch (fetchError) {
      if (signal?.aborted) {
        return;
      }

      setError(fetchError instanceof Error ? fetchError.message : 'Unknown error');
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  };

  useEffect(() => {
    const controller = new AbortController();
    void loadData(controller.signal);
    return () => controller.abort();
  }, []);

  if (loading) {
    return <LoadingState />;
  }

  if (error || !data) {
    return (
      <ErrorState
        message={error ?? 'No heatmap data was returned from Lakebase.'}
        onRetry={() => void loadData()}
      />
    );
  }

  const summary = data.summary;
  const selectedMetric = HEAT_METRICS[metric];
  const hotspots = topPoints(data.points, metric);

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border bg-card/80 p-6 shadow-sm backdrop-blur">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-end lg:justify-between">
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <Badge variant="secondary">Live Lakebase source</Badge>
              <Badge variant="outline">{data.sourceTable}</Badge>
              <Badge variant="outline">{summary.totalPoints} points</Badge>
            </div>
            <div className="space-y-2">
              <h1 className="text-3xl font-semibold tracking-tight text-foreground">
                India heatmap
              </h1>
              <p className="max-w-3xl text-sm text-muted-foreground md:text-base">
                {data.sourceTable} is plotted as a live heat layer across India. Use the
                toggle to switch between gap and accuracy intensity without leaving the map.
              </p>
            </div>
          </div>
          <div className="flex flex-col items-start gap-3">
            <MetricToggle metric={metric} onChange={setMetric} />
            <p className="text-xs text-muted-foreground">
              Refreshed {formatTimestamp(data.generatedAt)} from Lakebase.
            </p>
          </div>
        </div>
      </section>

      <section className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
        <StatCard
          title="Points"
          value={summary.totalPoints.toLocaleString()}
          note="Rows loaded from public.data"
          icon={<MapPinned className="h-4 w-4" />}
        />
        <StatCard
          title="Average gap"
          value={formatPercent(summary.avgGap)}
          note="Arithmetic mean of the gap column"
          icon={<Activity className="h-4 w-4" />}
        />
        <StatCard
          title="Average accuracy"
          value={formatPercent(summary.avgAccuracy)}
          note="Arithmetic mean of the accuracy column"
          icon={<Sparkles className="h-4 w-4" />}
        />
        <StatCard
          title="Hotspots"
          value={summary.hotspotCount.toLocaleString()}
          note="Points with gap values at or above 75"
          icon={<Flame className="h-4 w-4" />}
        />
      </section>

      <section className="grid gap-4 xl:grid-cols-[minmax(0,1.75fr)_minmax(320px,0.95fr)]">
        <Card className="overflow-hidden">
          <CardHeader className="space-y-3 border-b bg-muted/30">
            <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
              <div>
                <CardTitle className="text-xl">India point heat layer</CardTitle>
                <p className="text-sm text-muted-foreground">{selectedMetric.description}</p>
              </div>
              <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                <span className="rounded-full border bg-background px-2 py-1">
                  Bounds {summary.minLat.toFixed(2)} - {summary.maxLat.toFixed(2)} lat
                </span>
                <span className="rounded-full border bg-background px-2 py-1">
                  {summary.minLng.toFixed(2)} - {summary.maxLng.toFixed(2)} lng
                </span>
              </div>
            </div>
            <div>
              <div
                className="h-2 w-full rounded-full border"
                style={{
                  backgroundImage:
                    'linear-gradient(90deg, var(--muted-foreground), var(--chart-2), var(--chart-1), var(--chart-4))',
                }}
              />
              <div className="mt-1 flex justify-between text-xs text-muted-foreground">
                <span>Lower intensity</span>
                <span>Higher intensity</span>
              </div>
            </div>
          </CardHeader>
          <CardContent className="p-0">
            <div className="h-[70vh] min-h-[560px]">
              <IndiaHeatmapMap points={data.points} metric={metric} />
            </div>
          </CardContent>
        </Card>

        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Top hotspots</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              <p className="text-sm text-muted-foreground">
                The list is sorted by {selectedMetric.label.toLowerCase()} and mirrors what the
                map is emphasizing.
              </p>
              <div className="overflow-hidden rounded-lg border">
                <table className="w-full text-sm">
                  <thead className="bg-muted/60 text-left text-xs uppercase tracking-wide text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2 font-medium">ID</th>
                      <th className="px-3 py-2 font-medium">Lat</th>
                      <th className="px-3 py-2 font-medium">Lng</th>
                      <th className="px-3 py-2 font-medium text-right">{selectedMetric.label}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {hotspots.map((point) => (
                      <tr key={point.id} className="border-t">
                        <td className="px-3 py-2">{point.id}</td>
                        <td className="px-3 py-2">{point.lat.toFixed(4)}</td>
                        <td className="px-3 py-2">{point.lng.toFixed(4)}</td>
                        <td className="px-3 py-2 text-right font-medium">
                          {formatPercent(metric === 'gap' ? point.gap : point.accur)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-lg">Source details</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="flex items-center justify-between gap-3">
                <span className="text-muted-foreground">Lakebase table</span>
                <span className="font-medium">{data.sourceTable}</span>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span className="text-muted-foreground">Last refresh</span>
                <span className="font-medium">{formatTimestamp(data.generatedAt)}</span>
              </div>
              <div className="flex items-center justify-between gap-3">
                <span className="text-muted-foreground">Execution</span>
                <span className="font-medium">App service principal</span>
              </div>
            </CardContent>
          </Card>
        </div>
      </section>

      <GenieWidget />
    </div>
  );
}
