import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { assignTask, createTask, fetchTasks, fetchUsers, removeTask, updateTask, TaskPatch } from "../api/endpoints";
import type { TaskFilters, TaskInput, TaskPage } from "../types";

export const taskKeys = { all: ["tasks"] as const, list: (f: TaskFilters) => ["tasks", "list", f] as const };

export function useTasks(filters: TaskFilters) {
  return useQuery({
    queryKey: taskKeys.list(filters),
    queryFn: () => fetchTasks(filters),
    placeholderData: keepPreviousData, // no flicker while paging/filtering
  });
}

export function useUsers() {
  return useQuery({ queryKey: ["users"], queryFn: fetchUsers, staleTime: 60_000 });
}

export function useCreateTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: TaskInput) => createTask(body),
    onSuccess: () => qc.invalidateQueries({ queryKey: taskKeys.all }),
  });
}

/** Optimistic: the card updates instantly, and rolls back if the server rejects the change. */
export function useUpdateTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, patch }: { id: number; patch: TaskPatch }) => updateTask(id, patch),
    onMutate: async ({ id, patch }) => {
      await qc.cancelQueries({ queryKey: taskKeys.all });
      const snapshots = qc.getQueriesData<TaskPage>({ queryKey: taskKeys.all });
      const visible: TaskPatch = { ...patch };
      delete visible.assignee_id; // needs the full user object; applied after the server responds
      delete visible.version; // the server decides the new version
      qc.setQueriesData<TaskPage>({ queryKey: taskKeys.all }, (old) =>
        old ? { ...old, items: old.items.map((t) => (t.id === id ? { ...t, ...visible } : t)) } : old,
      );
      return { snapshots };
    },
    onError: (_e, _v, ctx) => ctx?.snapshots.forEach(([key, data]) => qc.setQueryData(key, data)),
    onSettled: () => qc.invalidateQueries({ queryKey: taskKeys.all }),
  });
}

export function useAssignTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, assignee_id }: { id: number; assignee_id: number | null }) => assignTask(id, assignee_id),
    onSettled: () => qc.invalidateQueries({ queryKey: taskKeys.all }),
  });
}

export function useDeleteTask() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: number) => removeTask(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: taskKeys.all }),
  });
}
