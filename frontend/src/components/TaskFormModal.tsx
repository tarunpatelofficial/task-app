import { zodResolver } from "@hookform/resolvers/zod";
import axios from "axios";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { apiError } from "../api/client";
import { fetchTask } from "../api/endpoints";
import { useCreateTask, useUpdateTask } from "../hooks/useTasks";
import { STATUSES, Task, TaskInput, UserBrief } from "../types";

const schema = z.object({
  title: z.string().trim().min(1, "Title is required").max(200, "Max 200 characters"),
  description: z.string().max(5000, "Max 5000 characters"),
  status: z.enum(["todo", "in_progress", "done"]),
  due_date: z.string(), // datetime-local value or ""
  assignee_id: z.string(), // user id or ""
});
type FormValues = z.infer<typeof schema>;

/** ISO string -> value for <input type="datetime-local"> in the user's timezone */
function toLocalInput(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
}

function valuesOf(t?: Task): FormValues {
  return {
    title: t?.title ?? "",
    description: t?.description ?? "",
    status: t?.status ?? "todo",
    due_date: toLocalInput(t?.due_date ?? null),
    assignee_id: t?.assignee ? String(t.assignee.id) : "",
  };
}

export function TaskFormModal({ task, users, onClose }: { task?: Task; users: UserBrief[]; onClose: () => void }) {
  const create = useCreateTask();
  const update = useUpdateTask();
  const mutation = task ? update : create;

  // The version of the task this form is based on. It is sent with the save; the server answers 409
  // if the task has changed since (someone else edited it while this form was open).
  const [baseVersion, setBaseVersion] = useState(task?.version);
  const [conflict, setConflict] = useState(false);
  const [reloadError, setReloadError] = useState<string | null>(null);
  const [reloading, setReloading] = useState(false);

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<FormValues>({ resolver: zodResolver(schema), defaultValues: valuesOf(task) });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const onSubmit = async (v: FormValues) => {
    const body: TaskInput = {
      title: v.title.trim(),
      description: v.description.trim() || null,
      status: v.status,
      due_date: v.due_date ? new Date(v.due_date).toISOString() : null,
      assignee_id: v.assignee_id ? Number(v.assignee_id) : null,
    };
    setConflict(false);
    try {
      if (task) await update.mutateAsync({ id: task.id, patch: { ...body, version: baseVersion } });
      else await create.mutateAsync(body);
      onClose();
    } catch (e) {
      if (axios.isAxiosError(e) && e.response?.status === 409) setConflict(true);
      /* other errors are shown via mutation.error */
    }
  };

  /** Fetch the task as it is now. replaceForm=true also overwrites the form with it. */
  const syncWithLatest = async (replaceForm: boolean) => {
    if (!task) return;
    setReloading(true);
    setReloadError(null);
    try {
      const latest = await fetchTask(task.id);
      setBaseVersion(latest.version);
      if (replaceForm) reset(valuesOf(latest));
      setConflict(false);
    } catch (e) {
      setReloadError(apiError(e)); // for example: the task was deleted in the meantime
    } finally {
      setReloading(false);
    }
  };

  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <form className="modal" onSubmit={handleSubmit(onSubmit)} noValidate>
        <h2>{task ? "Edit task" : "New task"}</h2>

        <label>
          Title
          <input {...register("title")} autoFocus />
          {errors.title && <span className="error">{errors.title.message}</span>}
        </label>

        <label>
          Description
          <textarea rows={4} {...register("description")} />
          {errors.description && <span className="error">{errors.description.message}</span>}
        </label>

        <div className="row">
          <label>
            Status
            <select {...register("status")}>
              {STATUSES.map((s) => (
                <option key={s.value} value={s.value}>{s.label}</option>
              ))}
            </select>
          </label>
          <label>
            Assign to
            <select {...register("assignee_id")}>
              <option value="">Unassigned</option>
              {users.map((u) => (
                <option key={u.id} value={u.id}>{u.username}</option>
              ))}
            </select>
          </label>
        </div>

        <label>
          Due date
          <input type="datetime-local" {...register("due_date")} />
        </label>

        {conflict && (
          <div className="conflict" role="alert">
            <strong>Someone else changed this task while you were editing.</strong>
            <p>
              Load their version (what you typed here is replaced), or keep your edits and save over their changes.
            </p>
            {reloadError && <p className="error">{reloadError}</p>}
            <div className="conflict-actions">
              <button type="button" className="btn btn-ghost" disabled={reloading} onClick={() => syncWithLatest(true)}>
                Load their version
              </button>
              <button type="button" className="btn" disabled={reloading} onClick={() => syncWithLatest(false)}>
                Keep my edits
              </button>
            </div>
          </div>
        )}
        {mutation.error && !conflict && <p className="error">{apiError(mutation.error)}</p>}

        <div className="modal-actions">
          <button type="button" className="btn btn-ghost" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn" disabled={isSubmitting || mutation.isPending}>
            {task ? "Save changes" : "Create task"}
          </button>
        </div>
      </form>
    </div>
  );
}
