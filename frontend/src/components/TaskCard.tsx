import { useLayoutEffect, useRef, useState } from "react";
import { useAuth } from "../auth/AuthContext";
import { apiError } from "../api/client";
import { useAssignTask, useDeleteTask, useUpdateTask } from "../hooks/useTasks";
import { taskPermissions } from "../permissions";
import { STATUSES, Task, TaskStatus, UserBrief } from "../types";

interface Props {
  task: Task;
  users: UserBrief[];
  onEdit: (t: Task) => void;
}

export function TaskCard({ task, users, onEdit }: Props) {
  const { user } = useAuth();
  const update = useUpdateTask();
  const assign = useAssignTask();
  const del = useDeleteTask();

  // what this user may do on this task (mirrors the server's rules, see permissions.ts)
  const perms = taskPermissions(task, user);

  // long descriptions: clamp to 3 lines, offer "Show more" only if the text is really cut off
  const descRef = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [overflowing, setOverflowing] = useState(false);
  useLayoutEffect(() => {
    const el = descRef.current;
    if (!el) return;
    const measure = () => {
      if (!expanded) setOverflowing(el.scrollHeight > el.clientHeight + 1);
    };
    measure();
    window.addEventListener("resize", measure);
    return () => window.removeEventListener("resize", measure);
  }, [task.description, expanded]);

  const overdue = !!task.due_date && task.status !== "done" && new Date(task.due_date) < new Date();
  const error = update.error || assign.error || del.error;

  return (
    <article className={`card status-${task.status}`}>
      <div className="card-head">
        <h3>{task.title}</h3>
        <select
          className={`badge badge-${task.status}`}
          value={task.status}
          disabled={!perms.canChangeStatus}
          aria-label="Status"
          onChange={(e) => update.mutate({ id: task.id, patch: { status: e.target.value as TaskStatus } })}
        >
          {STATUSES.filter((s) => perms.statuses.includes(s.value)).map((s) => (
            <option key={s.value} value={s.value}>{s.label}</option>
          ))}
        </select>
      </div>

      {task.description && (
        <>
          <p ref={descRef} className={`desc${expanded ? " expanded" : ""}`}>{task.description}</p>
          {(overflowing || expanded) && (
            <button type="button" className="link-btn" onClick={() => setExpanded((v) => !v)}>
              {expanded ? "Show less" : "Show more"}
            </button>
          )}
        </>
      )}

      <dl className="meta">
        <div>
          <dt>Assignee</dt>
          <dd>
            <select
              value={task.assignee?.id ?? ""}
              disabled={!perms.canReassign}
              aria-label="Assignee"
              onChange={(e) =>
                assign.mutate({ id: task.id, assignee_id: e.target.value ? Number(e.target.value) : null })
              }
            >
              <option value="">Unassigned</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>{u.username}</option>
              ))}
            </select>
          </dd>
        </div>
        <div>
          <dt>Due</dt>
          <dd className={overdue ? "overdue" : ""}>
            {task.due_date ? new Date(task.due_date).toLocaleString([], { dateStyle: "medium", timeStyle: "short" }) : "—"}
            {overdue && " (overdue)"}
          </dd>
        </div>
        <div>
          <dt>Created by</dt>
          <dd>{task.creator?.username ?? "deleted user"}</dd>
        </div>
      </dl>

      {error && <p className="error">{apiError(error)}</p>}

      {(perms.canClaim || perms.canEdit || perms.canDelete) && (
        <div className="card-actions">
          {perms.canClaim && (
            <button
              className="btn"
              disabled={assign.isPending}
              onClick={() => user && assign.mutate({ id: task.id, assignee_id: user.id })}
            >
              Claim task
            </button>
          )}
          {perms.canEdit && <button className="btn btn-ghost" onClick={() => onEdit(task)}>Edit</button>}
          {perms.canDelete && (
            <button
              className="btn btn-danger"
              disabled={del.isPending}
              onClick={() => window.confirm(`Delete “${task.title}”?`) && del.mutate(task.id)}
            >
              Delete
            </button>
          )}
        </div>
      )}
    </article>
  );
}
