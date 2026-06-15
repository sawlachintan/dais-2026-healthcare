import { useEffect } from 'react';
import L from 'leaflet';
import 'leaflet.heat';
import { MapContainer, TileLayer, useMap } from 'react-leaflet';
import type { HeatMetric, HeatmapPoint } from '../lib/indiaHeatmap';
import { getMetricValue } from '../lib/indiaHeatmap';

import 'leaflet/dist/leaflet.css';

type HeatLayerFactory = (
  points: Array<[number, number, number]>,
  options?: {
    radius?: number;
    blur?: number;
    maxZoom?: number;
    minOpacity?: number;
    gradient?: Record<number, string>;
  },
) => L.Layer;

declare module 'leaflet' {
  function heatLayer(
    points: Array<[number, number, number]>,
    options?: {
      radius?: number;
      blur?: number;
      maxZoom?: number;
      minOpacity?: number;
      gradient?: Record<number, string>;
    },
  ): L.Layer;
}

function readToken(tokenName: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(tokenName).trim();
}

function HeatOverlay({ points, metric }: { points: HeatmapPoint[]; metric: HeatMetric }) {
  const map = useMap();

  useEffect(() => {
    if (points.length === 0) {
      return;
    }

    const heatPoints = points.map((point) => [
      point.lat,
      point.lng,
      Math.max(0, Math.min(1, getMetricValue(point, metric) / 100)),
    ] as [number, number, number]);

    const heatLayerFactory = (L as typeof L & { heatLayer: HeatLayerFactory }).heatLayer;
    const layer = heatLayerFactory(heatPoints, {
      radius: 26,
      blur: 22,
      maxZoom: 7,
      minOpacity: 0.35,
      gradient: {
        0.15: readToken('--muted-foreground'),
        0.45: readToken('--chart-2'),
        0.75: readToken('--chart-1'),
        1: readToken('--chart-4'),
      },
    });

    layer.addTo(map);
    return () => {
      layer.remove();
    };
  }, [map, points, metric]);

  return null;
}

export function IndiaHeatmapMap({
  points,
  metric,
}: {
  points: HeatmapPoint[];
  metric: HeatMetric;
}) {
  return (
    <MapContainer
      center={[22.5, 79]}
      zoom={5}
      minZoom={4}
      maxZoom={8}
      scrollWheelZoom={false}
      className="h-full w-full rounded-xl"
    >
      <TileLayer
        attribution='&copy; OpenStreetMap contributors'
        url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
      />
      <HeatOverlay points={points} metric={metric} />
    </MapContainer>
  );
}
