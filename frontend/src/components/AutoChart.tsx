"use client";

import { useMemo } from "react";
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  PieChart,
  Pie,
  Cell,
  AreaChart,
  Area,
  Legend,
} from "recharts";

const PALETTE = [
  "#059669",
  "#0284c7",
  "#7c3aed",
  "#d97706",
  "#e11d48",
  "#0891b2",
  "#65a30d",
];

interface AutoChartProps {
  columns: string[];
  rows: Record<string, unknown>[];
}

function toNumber(v: unknown): number | null {
  if (typeof v === "number" && Number.isFinite(v)) return v;
  if (typeof v === "string" && v.trim() !== "") {
    const n = Number(v);
    if (Number.isFinite(n)) return n;
  }
  return null;
}

export function AutoChart({ columns, rows }: AutoChartProps) {
  const chartSpec = useMemo(() => {
    if (!rows.length || columns.length < 2) return null;

    const numerics: string[] = [];
    const categoricals: string[] = [];

    for (const col of columns) {
      let numCount = 0;
      let nonNull = 0;
      for (const r of rows) {
        const val = r[col];
        if (val === null || val === undefined || val === "") continue;
        nonNull++;
        if (toNumber(val) !== null) numCount++;
      }
      if (nonNull > 0 && numCount === nonNull) {
        numerics.push(col);
      } else {
        categoricals.push(col);
      }
    }

    if (numerics.length > 0 && categoricals.length > 0) {
      const xKey = categoricals[0];
      const yKey = numerics[0];
      const data = rows
        .map((r) => ({
          name: String(r[xKey] ?? "N/A"),
          value: toNumber(r[yKey]) ?? 0,
        }))
        .sort((a, b) => b.value - a.value)
        .slice(0, 15);

      const type = data.length <= 7 ? "pie" : "bar";
      return { type, xKey, yKey, data };
    }

    if (numerics.length >= 2) {
      const xKey = numerics[0];
      const yKey = numerics[1];
      const data = rows.slice(0, 40).map((r) => ({
        name: String(r[xKey] ?? ""),
        value: toNumber(r[yKey]) ?? 0,
      }));
      return { type: "area" as const, xKey, yKey, data };
    }

    return null;
  }, [columns, rows]);

  if (!rows.length) {
    return (
      <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/70 px-4 py-10 text-center">
        <p className="text-sm font-medium text-slate-700">No data to visualize</p>
        <p className="mt-1 text-xs text-slate-500">
          This query returned 0 rows.
        </p>
      </div>
    );
  }

  // Scalar KPI card (e.g., total_wins = 30)
  if (rows.length === 1 && columns.length === 1) {
    const col = columns[0];
    const val = rows[0][col];
    return (
      <div className="flex flex-col items-center justify-center rounded-xl border border-emerald-200 bg-gradient-to-b from-emerald-50/70 to-white px-6 py-10 text-center">
        <p className="text-xs font-semibold uppercase tracking-wider text-emerald-700">
          {col.replaceAll("_", " ")}
        </p>
        <p className="mt-2 font-mono text-5xl font-bold tabular-nums tracking-tight text-slate-900">
          {val === null || val === undefined ? "—" : String(val)}
        </p>
        <span className="mt-3 rounded-full border border-emerald-200 bg-white px-2.5 py-0.5 text-[10px] font-medium uppercase tracking-wider text-emerald-700">
          KPI Card
        </span>
      </div>
    );
  }

  if (!chartSpec) {
    return (
      <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-slate-200 bg-slate-50/70 px-4 py-10 text-center">
        <p className="text-sm font-medium text-slate-700">
          Chart needs a numeric metric column
        </p>
        <p className="mt-1 max-w-sm text-xs text-slate-500">
          This result only contains text or non-chartable columns ({" "}
          <span className="font-mono text-slate-700">{columns.join(", ")}</span>
          ). Try asking for counts or totals like{" "}
          <span className="italic text-slate-700">
            &ldquo;Top 10 players by total runs&rdquo;
          </span>
          .
        </p>
      </div>
    );
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/50 p-4">
      <div className="mb-3 flex items-center justify-between">
        <p className="text-xs font-semibold uppercase tracking-wider text-slate-600">
          {chartSpec.yKey.replaceAll("_", " ")} by{" "}
          {chartSpec.xKey.replaceAll("_", " ")}
        </p>
        <span className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[10px] font-medium uppercase tracking-wider text-slate-500">
          {chartSpec.type} chart
        </span>
      </div>

      <div className="h-[290px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          {chartSpec.type === "pie" ? (
            <PieChart>
              <Pie
                data={chartSpec.data}
                dataKey="value"
                nameKey="name"
                innerRadius={58}
                outerRadius={92}
                paddingAngle={3}
                stroke="#ffffff"
                strokeWidth={2}
              >
                {chartSpec.data.map((_, i) => (
                  <Cell key={i} fill={PALETTE[i % PALETTE.length]} />
                ))}
              </Pie>
              <Legend
                verticalAlign="bottom"
                height={42}
                iconType="circle"
                iconSize={8}
                formatter={(value) => (
                  <span className="text-xs text-slate-700">{value}</span>
                )}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#ffffff",
                  border: "1px solid #e2e8f0",
                  borderRadius: "10px",
                  color: "#0f172a",
                  fontSize: "12px",
                  boxShadow: "0 4px 12px rgba(15,23,42,0.08)",
                }}
              />
            </PieChart>
          ) : chartSpec.type === "bar" ? (
            <BarChart
              data={chartSpec.data}
              margin={{ top: 8, right: 12, left: 0, bottom: 32 }}
            >
              <CartesianGrid
                stroke="#e2e8f0"
                strokeDasharray="3 3"
                vertical={false}
              />
              <XAxis
                dataKey="name"
                tick={{ fill: "#475569", fontSize: 11 }}
                angle={-25}
                textAnchor="end"
                height={56}
                axisLine={{ stroke: "#cbd5e1" }}
                tickLine={false}
              />
              <YAxis
                tick={{ fill: "#475569", fontSize: 11 }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                cursor={{ fill: "rgba(15,23,42,0.04)" }}
                contentStyle={{
                  backgroundColor: "#ffffff",
                  border: "1px solid #e2e8f0",
                  borderRadius: "10px",
                  color: "#0f172a",
                  fontSize: "12px",
                  boxShadow: "0 4px 12px rgba(15,23,42,0.08)",
                }}
              />
              <Bar dataKey="value" fill="#059669" radius={[6, 6, 0, 0]} />
            </BarChart>
          ) : (
            <AreaChart
              data={chartSpec.data}
              margin={{ top: 8, right: 12, left: 0, bottom: 8 }}
            >
              <defs>
                <linearGradient id="sqlAreaGrad" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="5%" stopColor="#0284c7" stopOpacity={0.28} />
                  <stop offset="95%" stopColor="#0284c7" stopOpacity={0} />
                </linearGradient>
              </defs>
              <CartesianGrid
                stroke="#e2e8f0"
                strokeDasharray="3 3"
                vertical={false}
              />
              <XAxis
                dataKey="name"
                tick={{ fill: "#475569", fontSize: 11 }}
                axisLine={{ stroke: "#cbd5e1" }}
                tickLine={false}
              />
              <YAxis
                tick={{ fill: "#475569", fontSize: 11 }}
                axisLine={false}
                tickLine={false}
              />
              <Tooltip
                contentStyle={{
                  backgroundColor: "#ffffff",
                  border: "1px solid #e2e8f0",
                  borderRadius: "10px",
                  color: "#0f172a",
                  fontSize: "12px",
                  boxShadow: "0 4px 12px rgba(15,23,42,0.08)",
                }}
              />
              <Area
                type="monotone"
                dataKey="value"
                stroke="#0284c7"
                strokeWidth={2}
                fillOpacity={1}
                fill="url(#sqlAreaGrad)"
              />
            </AreaChart>
          )}
        </ResponsiveContainer>
      </div>
    </div>
  );
}
