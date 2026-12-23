const number = new Intl.NumberFormat("en-US");
const compact = new Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 });

export const formatNumber = (value: number) => number.format(value);
export const formatMoney = (value: number) => `$${number.format(Math.round(value))}`;
export const formatMoneyShort = (value: number) => `$${compact.format(value)}`;
export const percent = (part: number, whole: number) =>
  whole ? Math.round((part / whole) * 100) : 0;

/** "at_risk" and "At_Risk" become "At risk". */
export function humanize(text: string): string {
  const words = text.replace(/_/g, " ").toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/** The backend sends days like "2023-09-13". Read them as UTC so the day never shifts. */
export const formatDay = (day: string, year = false) =>
  new Date(`${day.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: year ? "numeric" : undefined,
    timeZone: "UTC",
  });

/** The win-back API sends UTC times without a "Z". */
const fromUtc = (time: string) => new Date(/Z|[+-]\d\d:\d\d$/.test(time) ? time : `${time}Z`);

/** Both show the time in the time zone of this computer. */
export const formatDateTime = (time: string) =>
  fromUtc(time).toLocaleString("en-US", { dateStyle: "medium", timeStyle: "short" });
export const formatTime = (time: string) =>
  fromUtc(time).toLocaleTimeString("en-US", { timeStyle: "short" });

export const plural = (count: number, one: string, many = `${one}s`) =>
  `${formatNumber(count)} ${count === 1 ? one : many}`;

export function channelLabel(channel?: string): string {
  const names: Record<string, string> = {
    auto: "Preferred channel",
    email: "Email",
    sms: "SMS",
    whatsapp: "WhatsApp",
  };
  return channel ? (names[channel.toLowerCase()] ?? channel) : "None";
}
