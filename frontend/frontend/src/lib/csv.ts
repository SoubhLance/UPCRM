type Cell = string | number | boolean | null | undefined;

function escapeCell(value: Cell): string {
  let text = String(value ?? "");
  // Excel runs text that starts with these signs as a formula. The quote keeps it plain text.
  if (typeof value === "string" && /^[=+\-@\t\r]/.test(text)) text = `'${text}`;
  return `"${text.replace(/"/g, '""')}"`;
}

export function toCsv(rows: Record<string, Cell>[]): string {
  if (rows.length === 0) return "";
  const lines = [Object.keys(rows[0]), ...rows.map((row) => Object.values(row))];
  return lines.map((cells) => cells.map(escapeCell).join(",")).join("\r\n");
}

export function downloadCsv(name: string, rows: Record<string, Cell>[]) {
  // The first character tells Excel that the file is UTF-8
  const url = URL.createObjectURL(new Blob(["\uFEFF", toCsv(rows)], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `${name}_${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
}
