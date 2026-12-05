export type TaskStatus = "todo" | "in_progress" | "done";

export const STATUSES: { value: TaskStatus; label: string }[] = [
  { value: "todo", label: "To do" },
  { value: "in_progress", label: "In progress" },
  { value: "done", label: "Done" },
];

export interface User {
  id: number;
  email: string;
  username: string;
  is_active: boolean;
  created_at: string;
}

export interface UserBrief {
  id: number;
  username: string;
}

export interface Task {
  id: number;
  version: number; // goes up on every change; sent back when editing so conflicts can be detected
  title: string;
  description: string | null;
  status: TaskStatus;
  due_date: string | null;
  created_at: string;
  updated_at: string;
  creator: UserBrief | null;
  assignee: UserBrief | null;
}

export interface TaskPage {
  items: Task[];
  total: number;
  skip: number;
  limit: number;
}

export type SortField = "created_at" | "updated_at" | "due_date" | "title" | "status";

export interface TaskFilters {
  assignee_id?: number;
  unassigned?: boolean;
  status?: TaskStatus;
  overdue?: boolean;
  q?: string;
  sort_by: SortField;
  order: "asc" | "desc";
  skip: number;
  limit: number;
}

export interface TaskInput {
  title: string;
  description: string | null;
  status: TaskStatus;
  due_date: string | null;
  assignee_id: number | null;
}

export interface Tokens {
  access_token: string;
  refresh_token: string;
}
