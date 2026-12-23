import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { EmptyState, ErrorState } from "@/components/StateMessage";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { apiErrorMessage } from "@/lib/api/client";
import { formatNumber } from "@/lib/format";

export interface Column<T> {
  header: string;
  cell: (row: T) => ReactNode;
  align?: "right";
  /** Hide the column on small screens. The first column always stays. */
  from?: "sm" | "md" | "lg";
}

interface DataTableProps<T> {
  /** Read by screen readers. */
  label: string;
  rows: T[] | undefined;
  columns: Column<T>[];
  rowKey: (row: T) => number | string;
  /** The first cell becomes a button, and the whole row can be clicked. Leave it out for plain rows. */
  onOpen?: (row: T) => void;
  error?: unknown;
  onRetry: () => void;
  empty: { icon: LucideIcon; title: string; description?: string; action?: ReactNode };
}

const FROM = {
  sm: "hidden sm:table-cell",
  md: "hidden md:table-cell",
  lg: "hidden lg:table-cell",
};

/** One table for all pages, with its loading, error and empty states. */
export default function DataTable<T>({
  label,
  rows,
  columns,
  rowKey,
  onOpen,
  error,
  onRetry,
  empty,
}: DataTableProps<T>) {
  if (error) {
    return (
      <ErrorState
        title="This list could not be loaded"
        message={apiErrorMessage(error, "Something went wrong on the server.")}
        onRetry={onRetry}
      />
    );
  }
  if (!rows) {
    return (
      <div role="status" aria-label="Loading" className="space-y-3 p-5">
        {Array.from({ length: 8 }, (_, i) => (
          <Skeleton key={i} className="h-9" />
        ))}
      </div>
    );
  }
  if (rows.length === 0) return <EmptyState {...empty} />;

  const cellClass = (column: Column<T>) =>
    `px-4 first:pl-5 last:pr-5 ${column.align === "right" ? "text-right tabular-nums" : ""} ${column.from ? FROM[column.from] : ""}`;

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" aria-label={label}>
        <thead>
          <tr className="border-b text-left text-muted-foreground">
            {columns.map((column) => (
              <th
                key={column.header}
                scope="col"
                className={`py-3 font-medium whitespace-nowrap ${cellClass(column)}`}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={rowKey(row)}
              onClick={onOpen && (() => onOpen(row))}
              className={`border-b last:border-0 ${onOpen ? "cursor-pointer transition-colors hover:bg-secondary/60" : ""}`}
            >
              {columns.map((column, i) => (
                <td key={column.header} className={`h-13 py-2 ${cellClass(column)}`}>
                  {i === 0 && onOpen ? (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        onOpen(row);
                      }}
                      className="min-h-9 cursor-pointer rounded text-left font-medium outline-none hover:underline focus-visible:ring-2 focus-visible:ring-ring"
                    >
                      {column.cell(row)}
                    </button>
                  ) : (
                    column.cell(row)
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

interface PagerProps {
  page: number;
  onPage: (page: number) => void;
  /** Rows on this page. A page that is not full is the last one. */
  count: number;
  pageSize: number;
  /** All rows on all pages, if the backend says it. */
  total?: number;
}

export function Pager({ page, onPage, count, pageSize, total }: PagerProps) {
  const isLast = total === undefined ? count < pageSize : (page + 1) * pageSize >= total;
  if (page === 0 && isLast) return null;
  return (
    <nav aria-label="Pages" className="flex items-center justify-between gap-3 border-t px-5 py-3">
      <p className="text-sm text-muted-foreground">
        Page {page + 1}
        {total !== undefined && ` of ${formatNumber(Math.ceil(total / pageSize))}`}
      </p>
      <div className="flex gap-2">
        <Button
          variant="outline"
          className="h-11"
          disabled={page === 0}
          onClick={() => onPage(page - 1)}
        >
          <ChevronLeft /> Previous
        </Button>
        <Button
          variant="outline"
          className="h-11"
          disabled={isLast}
          onClick={() => onPage(page + 1)}
        >
          Next <ChevronRight />
        </Button>
      </div>
    </nav>
  );
}
