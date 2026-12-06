import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { disconnectEmail, fetchEmailEvents, fetchEmailStatus, removeEmailEvent } from "../api/email";

const STATUS_KEY = ["email", "status"];
const EVENTS_KEY = ["email", "events"];

export function useEmailStatus() {
  return useQuery({
    queryKey: STATUS_KEY,
    queryFn: fetchEmailStatus,
    refetchInterval: 60_000,
  });
}

export function useEmailEvents() {
  return useQuery({
    queryKey: EVENTS_KEY,
    queryFn: fetchEmailEvents,
    refetchInterval: 60_000,
  });
}

export function useDisconnectEmail() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (provider: "gmail" | "outlook") => disconnectEmail(provider),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: STATUS_KEY });
    },
  });
}

export function useRemoveEmailEvent() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => removeEmailEvent(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: EVENTS_KEY });
      queryClient.invalidateQueries({ queryKey: ["calendar"] });
    },
  });
}
