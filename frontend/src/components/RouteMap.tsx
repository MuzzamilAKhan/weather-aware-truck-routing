import { memo, useEffect, useMemo, useRef, useState } from "react";
import L from "leaflet";
import {
  CircleMarker,
  MapContainer,
  Polyline,
  Popup,
  TileLayer,
  useMap,
} from "react-leaflet";
import type { Route, TripResult, TimelinePoint } from "../types/trip";
import {
  RISK_COLORS,
  RISK_LABELS,
  RISK_LEVELS,
  ROUTE_COLORS,
  metricRisk,
  number,
  routeLabel,
  routeSegments,
  utcDate,
} from "../utils/trip";
import type { HeatMetric } from "../utils/trip";

function FitRoutes({ routes }: { routes: Route[] }) {
  const map = useMap();
  useEffect(() => {
    if (!routes.length) return;
    const bounds = L.latLngBounds([]);
    routes.forEach((route) =>
      route.geometry.forEach((point) => bounds.extend(point)),
    );
    if (bounds.isValid())
      map.fitBounds(bounds, { padding: [38, 38], maxZoom: 13, animate: false });
  }, [map, routes]);
  return null;
}

// Single canvas, no network calls on timeline changes. Each color represents
// a sampled forecast risk, rather than accumulated point density.
function CorridorHeat({
  points,
  hour,
  visible,
  metric,
}: {
  points: TimelinePoint[];
  hour: number;
  visible: boolean;
  metric: HeatMetric;
}) {
  const map = useMap();
  const latest = useRef({ points, hour, visible, metric });
  const redraw = useRef<(() => void) | null>(null);
  useEffect(() => {
    const pane = map.getPane("corridorHeat") ?? map.createPane("corridorHeat");
    pane.style.zIndex = "350";
    pane.style.pointerEvents = "none";
    const canvas = document.createElement("canvas");
    canvas.className = "leaflet-layer leaflet-zoom-hide";
    pane.appendChild(canvas);
    canvas.style.position = "absolute";
    canvas.style.pointerEvents = "none";
    let animation = 0;
    const draw = () => {
      cancelAnimationFrame(animation);
      animation = requestAnimationFrame(() => {
        const size = map.getSize();
        const ratio = Math.min(window.devicePixelRatio || 1, 2);
        canvas.width = Math.max(1, Math.round(size.x * ratio));
        canvas.height = Math.max(1, Math.round(size.y * ratio));
        canvas.style.width = `${size.x}px`;
        canvas.style.height = `${size.y}px`;
        L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint([0, 0]));
        const ctx = canvas.getContext("2d");
        if (!ctx) return;
        ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
        const state = latest.current;
        if (!state.visible) return;
        // Draw known higher-risk colors after lower risks; missing data stays gray.
        const order = [
          "low",
          "moderate",
          "high",
          "severe",
          "no_travel",
          "unknown",
        ];
        const locations = state.points.map((point) => ({
          point,
          level: metricRisk(point, state.hour, state.metric),
        }));
        locations.sort(
          (a, b) => order.indexOf(a.level) - order.indexOf(b.level),
        );
        const radius = 27;
        locations.forEach(({ point, level }) => {
          const p = map.latLngToContainerPoint([
            point.latitude,
            point.longitude,
          ]);
          if (
            p.x < -radius ||
            p.y < -radius ||
            p.x > size.x + radius ||
            p.y > size.y + radius
          )
            return;
          const gradient = ctx.createRadialGradient(
            p.x,
            p.y,
            0,
            p.x,
            p.y,
            radius,
          );
          gradient.addColorStop(0, RISK_COLORS[level] + "a0");
          gradient.addColorStop(0.48, RISK_COLORS[level] + "50");
          gradient.addColorStop(1, RISK_COLORS[level] + "00");
          ctx.fillStyle = gradient;
          ctx.beginPath();
          ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
          ctx.fill();
        });
      });
    };
    redraw.current = draw;
    map.on("moveend zoomend resize", draw);
    draw();
    return () => {
      cancelAnimationFrame(animation);
      map.off("moveend zoomend resize", draw);
      redraw.current = null;
      canvas.remove();
    };
  }, [map]);
  useEffect(() => {
    latest.current = { points, hour, visible, metric };
    redraw.current?.();
  }, [points, hour, visible, metric]);
  return null;
}

const RouteLayers = memo(function RouteLayers({
  routes,
  selected,
  onSelect,
}: {
  routes: Route[];
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const rendered = useMemo(
    () =>
      routes.map((route, index) => ({
        route,
        color: ROUTE_COLORS[index % ROUTE_COLORS.length],
        segments: routeSegments(route),
      })),
    [routes],
  );
  return (
    <>
      {rendered.map(({ route, color, segments }) => {
        const active = route.id === selected;
        return (
          <RouteVectors
            key={route.id}
            route={route}
            color={color}
            segments={segments}
            active={active}
            onSelect={onSelect}
          />
        );
      })}
    </>
  );
});

function RouteVectors({
  route,
  color,
  segments,
  active,
  onSelect,
}: {
  route: Route;
  color: string;
  segments: ReturnType<typeof routeSegments>;
  active: boolean;
  onSelect: (id: string) => void;
}) {
  return (
    <>
      <Polyline
        positions={route.geometry}
        pathOptions={{
          color,
          weight: active ? 9 : 6,
          opacity: active ? 0.9 : 0.6,
        }}
        eventHandlers={{ click: () => onSelect(route.id) }}
      />
      {segments.map((segment, index) => (
        <Polyline
          key={index}
          positions={segment.positions}
          pathOptions={{
            color: RISK_COLORS[segment.level],
            weight: active ? 5 : 3,
            opacity: active ? 1 : 0.8,
          }}
          eventHandlers={{ click: () => onSelect(route.id) }}
        />
      ))}
      {route.checkpoints.map((cp) => (
        <CircleMarker
          key={cp.id}
          center={[cp.latitude, cp.longitude]}
          radius={cp.is_origin || cp.is_destination ? 7 : active ? 4.5 : 3}
          pathOptions={{
            color: "#fff",
            weight: 1.2,
            fillColor: RISK_COLORS[cp.risk.level],
            fillOpacity: 1,
          }}
          eventHandlers={{ click: () => onSelect(route.id) }}
        >
          <Popup>
            <div className="checkpoint-popup">
              <strong>
                {routeLabel(route.id)} ·{" "}
                {cp.is_origin
                  ? "Origin"
                  : cp.is_destination
                    ? "Destination"
                    : `${number(cp.distance_miles)} mi`}
              </strong>
              <span style={{ color: RISK_COLORS[cp.risk.level] }}>
                {RISK_LABELS[cp.risk.level]} risk
              </span>
              <span>ETA: {utcDate(cp.eta)}</span>
              <span>Wind: {number(cp.weather.wind_speed_mph)} mph</span>
              <span>Gusts: {number(cp.weather.wind_gust_mph)} mph</span>
              <span>Rain: {number(cp.weather.rain_in_per_hour, 3)} in/hr</span>
              <span>Snow: {number(cp.weather.snow_in_per_hour, 3)} in/hr</span>
              <span>Temperature: {number(cp.weather.temperature_f)} °F</span>
              {cp.risk.load_override && <span>{cp.risk.load_override}</span>}
              {cp.risk.missing_fields.length > 0 && (
                <span>
                  Missing forecast fields: {cp.risk.missing_fields.join(", ")}
                </span>
              )}
            </div>
          </Popup>
        </CircleMarker>
      ))}
    </>
  );
}

const EMPTY_ROUTES: Route[] = [];
const EMPTY_POINTS: TimelinePoint[] = [];
export default function RouteMap({
  result,
  selected,
  onSelect,
  hour,
  visible,
  metric,
}: {
  result: TripResult | null;
  selected: string | null;
  onSelect: (id: string) => void;
  hour: number;
  visible: boolean;
  metric: HeatMetric;
}) {
  const routes = result?.routes ?? EMPTY_ROUTES;
  const [tileError, setTileError] = useState(false);
  return (
    <div className="map-shell">
      <MapContainer
        center={[39.5, -98.35]}
        zoom={4}
        minZoom={2}
        preferCanvas
        className="route-map"
        scrollWheelZoom
      >
        <TileLayer
          url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
          attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
          maxZoom={19}
          referrerPolicy="strict-origin-when-cross-origin"
          eventHandlers={{
            tileerror: () => setTileError(true),
            tileload: () => setTileError(false),
          }}
        />
        <FitRoutes routes={routes} />
        <CorridorHeat
          points={result?.weather_timeline.points ?? EMPTY_POINTS}
          hour={hour}
          visible={visible}
          metric={metric}
        />
        <RouteLayers routes={routes} selected={selected} onSelect={onSelect} />
      </MapContainer>
      {tileError && (
        <div className="tile-warning" role="status">
          Some basemap tiles could not load. Route overlays remain available.
        </div>
      )}
      <div className="risk-legend" aria-label="Risk legend">
        {RISK_LEVELS.map((level) => (
          <span key={level}>
            <i style={{ background: RISK_COLORS[level] }} />
            {RISK_LABELS[level]}
          </span>
        ))}
      </div>
    </div>
  );
}
