import { api } from "./client";
import type { ChatAnswer, StartedPlan } from "@/types";

export async function sendChatMessage(message: string, chatId?: string): Promise<ChatAnswer> {
  const { data } = await api.post<ChatAnswer>(
    "/chat",
    { message, chat_id: chatId },
    { timeout: 180000 },
  );
  return data;
}

export async function startPlan(planId: string): Promise<StartedPlan> {
  const { data } = await api.post<StartedPlan>(`/agent/plans/${encodeURIComponent(planId)}/start`);
  return data;
}
