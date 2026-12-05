import type { Task, TaskFilters, TaskInput, TaskPage, Tokens, User, UserBrief } from "../types";
import { api } from "./client";

// ---- auth & users ----
export const loginRequest = async (username: string, password: string) =>
  (await api.post<Tokens>("/auth/login", new URLSearchParams({ username, password }))).data;

export const registerUser = async (body: { email: string; username: string; password: string }) =>
  (await api.post<User>("/auth/register", body)).data;

export const fetchMe = async () => (await api.get<User>("/users/me")).data;
// Other users are public as id + username only (no emails). Limit: the first 100 users.
export const fetchUsers = async () => (await api.get<UserBrief[]>("/users", { params: { limit: 100 } })).data;

// `current_password` is required by the server whenever `password` is sent.
export const updateUser = async (
  id: number,
  body: Partial<{ email: string; username: string; password: string; current_password: string }>,
) =>
  (await api.patch<User>(`/users/${id}`, body)).data;

export const deleteUser = async (id: number) => {
  await api.delete(`/users/${id}`);
};

// ---- tasks ----
export const fetchTasks = async (filters: TaskFilters) =>
  (await api.get<TaskPage>("/tasks", { params: filters })).data; // undefined params are omitted

export const fetchTask = async (id: number) => (await api.get<Task>(`/tasks/${id}`)).data;

export const createTask = async (body: TaskInput) => (await api.post<Task>("/tasks", body)).data;

export type TaskPatch = Partial<TaskInput> & { version?: number };

export const updateTask = async (id: number, body: TaskPatch) =>
  (await api.patch<Task>(`/tasks/${id}`, body)).data;

export const assignTask = async (id: number, assignee_id: number | null) =>
  (await api.put<Task>(`/tasks/${id}/assignee`, { assignee_id })).data;

export const removeTask = async (id: number) => {
  await api.delete(`/tasks/${id}`);
};
