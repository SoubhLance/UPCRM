import { createFileRoute } from "@tanstack/react-router";
import { useId, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CheckCircle2, FileSpreadsheet, Upload } from "lucide-react";
import AdminOnly from "@/components/AdminOnly";
import PageHeader from "@/components/PageHeader";
import Panel from "@/components/Panel";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { useNotifications } from "@/context/NotificationContext";
import { apiErrorMessage } from "@/lib/api/client";
import { ingestCustomers } from "@/lib/api/customers";
import { ingestOrders } from "@/lib/api/orders";
import { formatNumber } from "@/lib/format";
import type { IngestResult } from "@/types";

export const Route = createFileRoute("/_app/upload")({
  component: UploadPage,
});

function UploadPage() {
  return (
    <div className="space-y-6">
      <PageHeader
        title="Upload data"
        description="Add customers first, then their orders. Rows that already exist are skipped, never changed."
      />
      <AdminOnly>
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <UploadCard
            title="Customers"
            things="customers"
            columns="customer_id, name, email_addr, phone, channel_preference, segment, total_orders, total_spent, days_since_last_order"
            upload={ingestCustomers}
          />
          <UploadCard
            title="Orders"
            things="orders"
            columns="customer_id, purchase_date, product_category, quantity, total_amount"
            upload={ingestOrders}
          />
        </div>
      </AdminOnly>
    </div>
  );
}

interface UploadCardProps {
  title: string;
  /** For sentences, for example "12 customers added". */
  things: string;
  columns: string;
  upload: (file: File, onProgress: (percent: number) => void) => Promise<IngestResult>;
}

function UploadCard({ title, things, columns, upload }: UploadCardProps) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const queryClient = useQueryClient();
  const { addNotification } = useNotifications();
  const [file, setFile] = useState<File | null>(null);
  const [progress, setProgress] = useState(0);
  const [dragging, setDragging] = useState(false);

  const send = useMutation({
    mutationFn: (chosen: File) => upload(chosen, setProgress),
    onSuccess: (result, chosen) => {
      addNotification({
        title: `${title} uploaded`,
        message: `${chosen.name}: ${formatNumber(result.added)} added, ${formatNumber(result.skipped)} skipped`,
        type: result.added > 0 ? "success" : "warning",
      });
      // Every page can show the new rows
      queryClient.invalidateQueries();
    },
  });

  const choose = (chosen: File | undefined) => {
    if (!chosen || send.isPending) return;
    setFile(chosen);
    setProgress(0);
    send.reset();
  };

  return (
    <Panel title={title} note="A .csv or .xlsx file">
      <label
        htmlFor={inputId}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          choose(e.dataTransfer.files[0]);
        }}
        className={`flex cursor-pointer flex-col items-center gap-2 rounded-xl border-2 border-dashed px-4 py-9 text-center text-sm transition-colors focus-within:ring-2 focus-within:ring-ring ${dragging ? "border-primary bg-secondary" : "border-input hover:bg-secondary/60"}`}
      >
        <input
          ref={inputRef}
          id={inputId}
          type="file"
          accept=".csv,.xlsx"
          aria-label={`Choose a file with ${things}`}
          disabled={send.isPending}
          className="sr-only"
          onChange={(e) => {
            choose(e.target.files?.[0]);
            // So the same file can be chosen again after it was corrected
            e.target.value = "";
          }}
        />
        {file ? (
          <FileSpreadsheet
            size={26}
            strokeWidth={1.5}
            className="text-primary"
            aria-hidden="true"
          />
        ) : (
          <Upload size={26} strokeWidth={1.5} className="text-primary" aria-hidden="true" />
        )}
        <span className="max-w-full font-medium break-all">
          {file ? file.name : "Choose a file or drop it here"}
        </span>
        {file && <span className="text-muted-foreground">Choose another file</span>}
      </label>

      <Button
        className="mt-4 h-11"
        disabled={!file || send.isPending || send.isSuccess}
        onClick={() => file && send.mutate(file)}
      >
        {!send.isPending
          ? `Upload ${things}`
          : progress < 100
            ? `Uploading ${progress}%`
            : "Checking the rows…"}
      </Button>
      {send.isPending && (
        <Progress value={progress} aria-label="Upload progress" className="mt-3 h-1.5" />
      )}

      <div aria-live="polite">
        {send.isError && (
          <p className="mt-4 flex gap-2.5 rounded-lg bg-destructive-soft p-3 text-sm text-destructive">
            <AlertTriangle size={18} className="mt-px shrink-0" aria-hidden="true" />
            <span className="min-w-0 break-words">
              {apiErrorMessage(send.error, "The file could not be uploaded.")}
            </span>
          </p>
        )}
        {send.isSuccess && <Result result={send.data} things={things} />}
      </div>

      <details className="mt-4 text-sm text-muted-foreground">
        <summary className="min-h-11 cursor-pointer rounded-md py-3 font-medium text-foreground outline-none focus-visible:ring-2 focus-visible:ring-ring">
          Columns the file needs
        </summary>
        <p className="leading-relaxed break-words">{columns}</p>
      </details>
    </Panel>
  );
}

function Result({ result, things }: { result: IngestResult; things: string }) {
  const reasons = Object.entries(result.skip_reasons).sort((a, b) => b[1] - a[1]);
  const nothingAdded = result.added === 0;
  const Icon = nothingAdded ? AlertTriangle : CheckCircle2;
  return (
    <div className="mt-4 space-y-4 text-sm">
      <p
        className={`flex gap-2.5 rounded-lg p-3 ${nothingAdded ? "bg-warning-soft text-warning" : "bg-success-soft text-success"}`}
      >
        <Icon size={18} className="mt-px shrink-0" aria-hidden="true" />
        <span>
          <strong className="font-semibold">
            {formatNumber(result.added)} {things} added
          </strong>
          , {formatNumber(result.skipped)} skipped. The database now has{" "}
          {formatNumber(result.total_in_db)}.
        </span>
      </p>
      {reasons.length > 0 && (
        <div>
          <h3 className="font-semibold">Why rows were skipped</h3>
          <dl className="mt-1 divide-y">
            {reasons.map(([reason, count]) => (
              <div key={reason} className="flex justify-between gap-4 py-2">
                <dt className="min-w-0 break-words">{reason}</dt>
                <dd className="font-semibold tabular-nums">{formatNumber(count)}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      {result.skipped_rows.length > 0 && (
        <details>
          <summary className="min-h-11 cursor-pointer rounded-md py-3 font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">
            {result.skipped > result.skipped_rows.length
              ? `Show the first ${result.skipped_rows.length} skipped rows`
              : "Show the skipped rows"}
          </summary>
          <ul className="space-y-1.5 text-muted-foreground">
            {result.skipped_rows.map((row) => (
              <li key={row.row}>
                Row {row.row}: {row.reason}
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
