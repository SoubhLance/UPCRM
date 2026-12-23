import type { AgentRunDetail, AgentRunList, AtRiskPage, DraftReply, Risk } from "@/types";
import { api } from "./client";

export async function getAtRisk(params: {
  risk?: Risk;
  limit: number;
  offset: number;
}): Promise<AtRiskPage> {
  const { data } = await api.get<AtRiskPage>("/agent/at-risk", { params });
  return data;
}

export async function getRuns(): Promise<AgentRunList> {
  const { data } = await api.get<AgentRunList>("/agent/runs");
  return data;
}

export async function getRun(id: string): Promise<AgentRunDetail> {
  const { data } = await api.get<AgentRunDetail>(`/agent/runs/${encodeURIComponent(id)}`);
  return data;
}

export async function startRun(): Promise<AgentRunDetail> {
  const { data } = await api.post<AgentRunDetail>("/agent/runs");
  return data;
}

/** customerId says which draft the answer is for. The backend refuses it for any other draft. */
export async function answerDraft(
  id: string,
  customerId: number,
  reply: DraftReply,
): Promise<AgentRunDetail> {
  const { data } = await api.post<AgentRunDetail>(`/agent/runs/${encodeURIComponent(id)}/answer`, {
    customer_id: customerId,
    ...reply,
  });
  return data;
}

export async function continueRun(id: string): Promise<AgentRunDetail> {
  const { data } = await api.post<AgentRunDetail>(`/agent/runs/${encodeURIComponent(id)}/continue`);
  return data;
}

export async function cancelRun(id: string): Promise<AgentRunDetail> {
  const { data } = await api.post<AgentRunDetail>(`/agent/runs/${encodeURIComponent(id)}/cancel`);
  return data;
}
