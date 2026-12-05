import { STATUSES, Task, TaskStatus, User } from "./types";

/**
 * What the UI offers a user on a task. This mirrors the server rules in
 * backend/app/services/task.py (role_of / update / assign / delete).
 * The server is still the one that enforces them.
 */
export type Role = "creator" | "assignee" | "claimer" | "none";

const ORDER: Record<TaskStatus, number> = { todo: 0, in_progress: 1, done: 2 };

export function roleOf(task: Task, user: User | null): Role {
  if (!user) return "none";
  if (task.creator?.id === user.id) return "creator";
  if (task.assignee?.id === user.id) return "assignee";
  if (!task.creator && !task.assignee) return "claimer"; // creator's account is gone, nobody assigned
  return "none";
}

/** Statuses the user may pick: creator any; assignee the current one and anything ahead of it. */
export function allowedStatuses(task: Task, role: Role): TaskStatus[] {
  if (role === "creator") return STATUSES.map((s) => s.value);
  if (role === "assignee") return STATUSES.map((s) => s.value).filter((s) => ORDER[s] >= ORDER[task.status]);
  return [task.status];
}

export function taskPermissions(task: Task, user: User | null) {
  const role = roleOf(task, user);
  const statuses = allowedStatuses(task, role);
  return {
    role,
    statuses,
    canChangeStatus: statuses.length > 1,
    canEdit: role === "creator", // title, description, due date
    canReassign: role === "creator",
    canClaim: role === "claimer",
    // creator, or the assignee of a task whose creator is gone
    canDelete: role === "creator" || (role === "assignee" && !task.creator),
  };
}
