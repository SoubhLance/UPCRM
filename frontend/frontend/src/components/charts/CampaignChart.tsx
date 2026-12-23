import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatNumber } from "@/lib/format";
import type { Analytics } from "@/types";
import { AXIS, ChartTooltip } from "./parts";

const SERIES = [
  { key: "Sent", color: "var(--chart-1)" },
  { key: "Delivered", color: "var(--chart-2)" },
  { key: "Opened", color: "var(--chart-3)" },
  { key: "Clicked", color: "var(--chart-4)" },
];

interface CampaignChartProps {
  campaigns: Analytics["charts"]["campaign_performance"];
}

export default function CampaignChart({ campaigns }: CampaignChartProps) {
  return (
    // On a phone the chart scrolls inside its own box, so the bars stay readable
    <div
      className="overflow-x-auto rounded-md pb-3 outline-none focus-visible:ring-2 focus-visible:ring-ring"
      tabIndex={0}
      role="group"
      aria-label="Campaign comparison chart"
    >
      <div
        role="img"
        aria-label={campaigns
          .map(
            (c) =>
              `${c.name}: ${c.Sent} sent, ${c.Delivered} delivered, ${c.Opened} opened, ${c.Clicked} clicked.`,
          )
          .join(" ")}
        className="h-72"
        style={{ minWidth: campaigns.length * 96 }}
      >
        <ResponsiveContainer width="100%" height="100%">
          <BarChart
            data={campaigns}
            barGap={2}
            barCategoryGap="22%"
            maxBarSize={22}
            margin={{ top: 8, right: 8, bottom: 0, left: 0 }}
          >
            <CartesianGrid vertical={false} stroke="var(--chart-grid)" />
            <XAxis {...AXIS} dataKey="name" interval={0} tickMargin={8} />
            <YAxis {...AXIS} width={36} allowDecimals={false} />
            <Tooltip
              cursor={{ fill: "var(--secondary)", opacity: 0.6 }}
              content={<ChartTooltip format={formatNumber} />}
            />
            <Legend
              align="left"
              iconType="circle"
              iconSize={8}
              wrapperStyle={{ paddingTop: 12, fontSize: 14 }}
              formatter={(name: string) => <span className="mr-2 text-foreground">{name}</span>}
            />
            {SERIES.map((s) => (
              <Bar
                key={s.key}
                dataKey={s.key}
                fill={s.color}
                radius={[4, 4, 0, 0]}
                isAnimationActive={false}
              />
            ))}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
