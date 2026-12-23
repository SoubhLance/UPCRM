import { api } from "./client";
import type { Customer, IngestResult } from "@/types";

export interface CustomerQuery {
  segment?: string;
  channel?: string;
  days_inactive_min?: number;
  search?: string;
  limit?: number;
  offset?: number;
}

export async function getCustomers(params: CustomerQuery = {}): Promise<Customer[]> {
  const { data } = await api.get<Customer[]>("/customers", { params });
  return data;
}

export async function getCustomer(id: number): Promise<Customer> {
  const { data } = await api.get<Customer>(`/customers/${id}`);
  return data;
}

/** Admin only. Every call is written to the audit log. */
export async function revealContact(id: number, field: "email" | "phone"): Promise<string | null> {
  const { data } = await api.post<{ value: string | null }>(`/customers/${id}/reveal`, { field });
  return data.value;
}

export async function ingestCustomers(
  file: File,
  onProgress?: (pct: number) => void,
): Promise<IngestResult> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await api.post<IngestResult>("/ingest/customers", form, {
    timeout: 180000,
    headers: { "Content-Type": "multipart/form-data" },
    onUploadProgress: (e) => {
      if (e.total && onProgress) onProgress(Math.round((e.loaded * 100) / e.total));
    },
  });
  return data;
}
