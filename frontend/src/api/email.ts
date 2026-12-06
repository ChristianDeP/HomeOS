import apiClient from "./client";
import type { EmailStatus, ScheduleEvent } from "../types";

export async function fetchEmailStatus(): Promise<EmailStatus> {
  const response = await apiClient.get<EmailStatus>("/email/status");
  return response.data;
}

export async function fetchEmailEvents(): Promise<ScheduleEvent[]> {
  const response = await apiClient.get<ScheduleEvent[]>("/email/events");
  return response.data;
}

export async function disconnectEmail(provider: "gmail" | "outlook"): Promise<void> {
  await apiClient.post(`/email/disconnect/${provider}`);
}

export async function removeEmailEvent(id: number): Promise<void> {
  await apiClient.delete(`/email/events/${id}`);
}
