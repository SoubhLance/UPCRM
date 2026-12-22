import type { Analytics } from "@/types";
import { api } from "./client";

export async function getAnalytics(): Promise<Analytics> {
  const { data } = await api.get<Analytics>("/analytics");
  return data;
}
