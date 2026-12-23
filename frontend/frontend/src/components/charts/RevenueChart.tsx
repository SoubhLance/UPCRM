import { ShoppingCart } from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { EmptyState } from "@/components/StateMessage";
import { formatDay, formatMoney, formatMoneyShort } from "@/lib/format";
import { AXIS, ChartTooltip } from "./parts";

export default function RevenueChart({ trend }: { trend: { date: string; revenue: number }[] }) {
  if (trend.length === 0) {
    return (
      <EmptyState
        icon={ShoppingCart}
        title="No orders yet"
        description="Upload orders to see sales per day."
      />
    );
  }
  const best = trend.reduce((a, b) => (b.revenue > a.revenue ? b : a));
  const last = trend[trend.length - 1];
  return (
    <div
      role="img"
      aria-label={`Revenue per day from ${formatDay(trend[0].date, true)} to ${formatDay(last.date, true)}. Best day: ${formatDay(best.date, true)} with ${formatMoneyShort(best.revenue)}.`}
      className="h-64"
    >
      <ResponsiveContainer width="100%" height="100%">
        <AreaChart data={trend} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
          <XAxis
            {...AXIS}
            dataKey="date"
            tickFormatter={(day: string) => formatDay(day, true)}
            minTickGap={36}
            tickMargin={8}
          />
          <YAxis {...AXIS} tickFormatter={formatMoneyShort} width={52} />
          <Tooltip
            cursor={{ stroke: "var(--stone)" }}
            content={<ChartTooltip title={(day) => formatDay(day, true)} format={formatMoney} />}
          />
          <Area
            type="linear"
            dataKey="revenue"
            name="Revenue"
            stroke="var(--chart-1)"
            strokeWidth={2}
            fill="var(--chart-1)"
            fillOpacity={0.1}
            activeDot={{ r: 5, stroke: "var(--card)", strokeWidth: 2 }}
            isAnimationActive={false}
          />
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}
