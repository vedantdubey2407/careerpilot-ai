"use client";

/**
 * Small SVG chart kit for the analytics page. Thin marks, rounded data ends, hairline grid, one axis,
 * a hover tooltip on every mark, a legend whenever there are two series, and a table view for each chart.
 * Colours come from the validated --chart-1 / --chart-2 tokens.
 */
import * as React from "react";

import { cn } from "@/lib/utils";

export interface Series {
  key: string;
  label: string;
  color: "chart-1" | "chart-2";
}

const FILL = { "chart-1": "var(--chart-1)", "chart-2": "var(--chart-2)" } as const;

function niceMax(v: number): number {
  if (v <= 4) return Math.max(1, Math.ceil(v));
  const p = 10 ** Math.floor(Math.log10(v));
  const n = v / p;
  return (n <= 2 ? 2 : n <= 5 ? 5 : 10) * p;
}

function ticks(max: number): number[] {
  const step = max <= 4 ? 1 : max / 4;
  const out = [];
  for (let t = 0; t <= max + 1e-9; t += step) out.push(Math.round(t * 10) / 10);
  return out;
}

export function Legend({ series }: { series: Series[] }) {
  if (series.length < 2) return null;
  return (
    <ul className="flex flex-wrap gap-4 text-xs text-muted-foreground" aria-label="Legend">
      {series.map((s) => (
        <li key={s.key} className="flex items-center gap-1.5">
          <span className="inline-block size-2.5 rounded-sm" style={{ background: FILL[s.color] }} aria-hidden />
          {s.label}
        </li>
      ))}
    </ul>
  );
}

function Tip({ x, y, children }: { x: number; y: number; children: React.ReactNode }) {
  return (
    <div
      role="tooltip"
      className="pointer-events-none absolute z-10 -translate-x-1/2 -translate-y-full rounded-md border bg-popover px-2.5 py-1.5 text-xs shadow-md"
      style={{ left: x, top: y - 8 }}
    >
      {children}
    </div>
  );
}

export function TableView({ caption, head, rows }: { caption: string; head: string[]; rows: (string | number)[][] }) {
  return (
    <details className="mt-2 text-xs">
      <summary className="cursor-pointer text-muted-foreground hover:text-foreground">Show as table</summary>
      <table className="mt-2 w-full">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="text-left text-muted-foreground">
            {head.map((h, i) => (
              <th key={h} scope="col" className={cn("py-1 font-medium", i > 0 && "text-right")}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="border-t">
              {r.map((c, j) => (
                <td key={j} className={cn("tabular py-1", j > 0 && "text-right")}>
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}

/** Vertical columns over an ordered x axis (weeks). One or two series, grouped. */
export function ColumnChart({
  data,
  x,
  xLabel,
  series,
  height = 160,
  ariaLabel,
}: {
  data: Record<string, string | number>[];
  x: string;
  xLabel: (v: string) => string;
  series: Series[];
  height?: number;
  ariaLabel: string;
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [w, setW] = React.useState(600);
  const [hover, setHover] = React.useState<number | null>(null);
  React.useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const left = 28;
  const bottom = 22;
  const plotW = Math.max(100, w - left);
  const plotH = height - bottom;
  const max = niceMax(Math.max(0, ...data.flatMap((d) => series.map((s) => Number(d[s.key]) || 0))));
  const band = plotW / Math.max(1, data.length);
  const barW = Math.min(24, (band - 6) / series.length - 2);
  const y = (v: number) => plotH - (v / max) * plotH;
  const labelEvery = Math.ceil(data.length / Math.max(1, Math.floor(plotW / 56)));

  return (
    <div ref={ref} className="relative" onMouseLeave={() => setHover(null)}>
      <svg width={w} height={height} role="img" aria-label={ariaLabel} className="overflow-visible">
        {ticks(max).map((t) => (
          <g key={t}>
            <line x1={left} x2={w} y1={y(t)} y2={y(t)} stroke="var(--border)" strokeWidth={1} />
            <text x={left - 6} y={y(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[10px]">
              {t}
            </text>
          </g>
        ))}
        {data.map((d, i) => {
          const cx = left + band * i + band / 2;
          const groupW = series.length * (barW + 2) - 2;
          return (
            <g key={i} onMouseEnter={() => setHover(i)}>
              <rect x={left + band * i} y={0} width={band} height={plotH} fill="transparent" />
              {hover === i && <rect x={left + band * i} y={0} width={band} height={plotH} className="fill-muted/60" />}
              {series.map((s, j) => {
                const v = Number(d[s.key]) || 0;
                const h = plotH - y(v);
                const bx = cx - groupW / 2 + j * (barW + 2);
                if (h <= 0) return null;
                const r = Math.min(4, h, barW / 2);
                return (
                  <path
                    key={s.key}
                    d={`M${bx},${plotH} V${plotH - h + r} Q${bx},${plotH - h} ${bx + r},${plotH - h} H${bx + barW - r} Q${bx + barW},${plotH - h} ${bx + barW},${plotH - h + r} V${plotH} Z`}
                    fill={FILL[s.color]}
                  />
                );
              })}
              {i % labelEvery === 0 && (
                <text x={cx} y={height - 6} textAnchor="middle" className="fill-muted-foreground text-[10px]">
                  {xLabel(String(d[x]))}
                </text>
              )}
            </g>
          );
        })}
        <line x1={left} x2={w} y1={plotH} y2={plotH} stroke="var(--border)" strokeWidth={1} />
      </svg>
      {hover != null && (
        <Tip x={left + band * hover + band / 2} y={0}>
          <p className="font-medium">{xLabel(String(data[hover][x]))}</p>
          {series.map((s) => (
            <p key={s.key} className="flex items-center gap-1.5">
              <span className="inline-block size-2 rounded-sm" style={{ background: FILL[s.color] }} aria-hidden />
              {s.label}: <span className="tabular font-medium">{data[hover][s.key]}</span>
            </p>
          ))}
        </Tip>
      )}
    </div>
  );
}

/** Horizontal bars with a label column and the value at the bar end. */
export function BarList({
  items,
  max,
  format = (v) => String(v),
  ariaLabel,
}: {
  items: { label: string; value: number; color?: Series["color"]; note?: string }[];
  max?: number;
  format?: (v: number) => string;
  ariaLabel: string;
}) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="space-y-1.5" aria-label={ariaLabel}>
      {items.map((it) => (
        <li
          key={it.label}
          className="group grid grid-cols-[minmax(0,9rem)_minmax(0,1fr)] items-center gap-3 text-sm"
          title={`${it.label}: ${format(it.value)}${it.note ? ` (${it.note})` : ""}`}
        >
          <span className="truncate">{it.label}</span>
          <span className="flex items-center gap-2">
            <span
              className="block h-3 rounded-r-[4px] group-hover:opacity-80"
              style={{
                width: `${Math.max(it.value > 0 ? 1.5 : 0, (it.value / top) * 85)}%`,
                background: FILL[it.color ?? "chart-1"],
              }}
              aria-hidden
            />
            <span className="tabular text-xs text-muted-foreground">{format(it.value)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

/** One series over time: 2px line, ≥8px points with a surface ring, crosshair tooltip. */
export function LineChart({
  points,
  yMax,
  yLabel,
  height = 160,
  ariaLabel,
  format = (v) => String(v),
}: {
  points: { x: string; y: number; label: string }[];
  yMax?: number;
  yLabel?: string;
  height?: number;
  ariaLabel: string;
  format?: (v: number) => string;
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [w, setW] = React.useState(600);
  const [hover, setHover] = React.useState<number | null>(null);
  React.useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setW(e.contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const left = 28;
  const bottom = 22;
  const pad = 10;
  const plotH = height - bottom;
  const max = yMax ?? niceMax(Math.max(1, ...points.map((p) => p.y)));
  const px = (i: number) =>
    points.length === 1 ? left + (w - left) / 2 : left + pad + (i * (w - left - 2 * pad)) / (points.length - 1);
  const py = (v: number) => plotH - (v / max) * (plotH - 6);
  const d = points.map((p, i) => `${i ? "L" : "M"}${px(i)},${py(p.y)}`).join(" ");

  return (
    <div ref={ref} className="relative" onMouseLeave={() => setHover(null)}>
      <svg
        width={w}
        height={height}
        role="img"
        aria-label={ariaLabel}
        className="overflow-visible"
        onMouseMove={(e) => {
          const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const mx = e.clientX - r.left;
          let best = 0;
          points.forEach((_, i) => {
            if (Math.abs(px(i) - mx) < Math.abs(px(best) - mx)) best = i;
          });
          setHover(best);
        }}
      >
        {ticks(max).map((t) => (
          <g key={t}>
            <line x1={left} x2={w} y1={py(t)} y2={py(t)} stroke="var(--border)" strokeWidth={1} />
            <text x={left - 6} y={py(t)} dy="0.32em" textAnchor="end" className="fill-muted-foreground text-[10px]">
              {t}
            </text>
          </g>
        ))}
        {yLabel && (
          <text x={left} y={-6} className="fill-muted-foreground text-[10px]">
            {yLabel}
          </text>
        )}
        {hover != null && (
          <line x1={px(hover)} x2={px(hover)} y1={0} y2={plotH} stroke="var(--border)" strokeWidth={1} />
        )}
        <path d={d} fill="none" stroke="var(--chart-1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {points.map((p, i) => (
          <circle
            key={i}
            cx={px(i)}
            cy={py(p.y)}
            r={hover === i ? 5 : 4}
            fill="var(--chart-1)"
            stroke="var(--card)"
            strokeWidth={2}
          />
        ))}
        {points.length > 0 && (
          <>
            <text x={px(0)} y={height - 6} textAnchor="start" className="fill-muted-foreground text-[10px]">
              {points[0].x}
            </text>
            {points.length > 1 && (
              <text
                x={px(points.length - 1)}
                y={height - 6}
                textAnchor="end"
                className="fill-muted-foreground text-[10px]"
              >
                {points[points.length - 1].x}
              </text>
            )}
          </>
        )}
      </svg>
      {hover != null && (
        <Tip x={px(hover)} y={py(points[hover].y)}>
          <p className="font-medium">{points[hover].label}</p>
          <p className="tabular">{format(points[hover].y)}</p>
        </Tip>
      )}
    </div>
  );
}
