import { useEffect, useState } from "react";
import { apiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { TaskCard } from "../components/TaskCard";
import { TaskFormModal } from "../components/TaskFormModal";
import { useDebounce } from "../hooks/useDebounce";
import { useTasks, useUsers } from "../hooks/useTasks";
import { STATUSES, SortField, Task, TaskFilters, TaskStatus } from "../types";

const PAGE_SIZE = 10;

const SORTS: { value: string; label: string }[] = [
  { value: "created_at:desc", label: "Newest" },
  { value: "created_at:asc", label: "Oldest" },
  { value: "due_date:asc", label: "Due soonest" },
  { value: "updated_at:desc", label: "Recently updated" },
  { value: "title:asc", label: "Title A–Z" },
];

interface Ui {
  q: string;
  status: "" | TaskStatus;
  assignee: string; // "" | "me" | "none" | "<id>"
  overdue: boolean;
  sort: string;
}

export default function TasksPage() {
  const { user } = useAuth();
  const { data: users = [] } = useUsers();
  const [ui, setUi] = useState<Ui>({ q: "", status: "", assignee: "", overdue: false, sort: "created_at:desc" });
  const [page, setPage] = useState(0);
  const [modal, setModal] = useState<{ task?: Task } | null>(null);
  const q = useDebounce(ui.q.trim(), 300);

  const change = (patch: Partial<Ui>) => {
    setUi((u) => ({ ...u, ...patch }));
    setPage(0); // any filter change goes back to page 1
  };

  const [sort_by, order] = ui.sort.split(":") as [SortField, "asc" | "desc"];
  const filters: TaskFilters = {
    q: q || undefined,
    status: ui.status || undefined,
    assignee_id: ui.assignee === "me" ? user?.id : /^\d+$/.test(ui.assignee) ? Number(ui.assignee) : undefined,
    unassigned: ui.assignee === "none" ? true : undefined,
    overdue: ui.overdue || undefined,
    sort_by,
    order,
    skip: page * PAGE_SIZE,
    limit: PAGE_SIZE,
  };

  const { data, isLoading, isFetching, error } = useTasks(filters);
  const pages = data ? Math.max(1, Math.ceil(data.total / PAGE_SIZE)) : 1;

  // if the last item on the last page was deleted (here or by someone else), step back
  useEffect(() => {
    if (data && data.items.length === 0 && page > 0) setPage(page - 1);
  }, [data, page]);

  return (
    <>
      <div className="toolbar">
        <h1>Tasks</h1>
        <button className="btn" onClick={() => setModal({})}>+ New task</button>
      </div>

      <section className="filters">
        <input
          type="search"
          placeholder="Search title or description…"
          value={ui.q}
          onChange={(e) => change({ q: e.target.value })}
        />
        <select value={ui.status} onChange={(e) => change({ status: e.target.value as Ui["status"] })} aria-label="Status filter">
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s.value} value={s.value}>{s.label}</option>
          ))}
        </select>
        <select value={ui.assignee} onChange={(e) => change({ assignee: e.target.value })} aria-label="Assignee filter">
          <option value="">Anyone</option>
          <option value="me">Assigned to me</option>
          <option value="none">Unassigned</option>
          {users.map((u) => (
            <option key={u.id} value={u.id}>{u.username}</option>
          ))}
        </select>
        <select value={ui.sort} onChange={(e) => change({ sort: e.target.value })} aria-label="Sort">
          {SORTS.map((s) => (
            <option key={s.value} value={s.value}>{s.label}</option>
          ))}
        </select>
        <label className="check">
          <input type="checkbox" checked={ui.overdue} onChange={(e) => change({ overdue: e.target.checked })} />
          Overdue only
        </label>
      </section>

      {error && <p className="error">{apiError(error)}</p>}
      {isLoading && <p className="muted center">Loading tasks…</p>}
      {data && data.items.length === 0 && <p className="muted center">No tasks match. Try changing the filters or create one.</p>}

      <div className={`grid ${isFetching ? "fetching" : ""}`}>
        {data?.items.map((t) => (
          <TaskCard key={t.id} task={t} users={users} onEdit={(task) => setModal({ task })} />
        ))}
      </div>

      {data && data.total > PAGE_SIZE && (
        <div className="pager">
          <button className="btn btn-ghost" disabled={page === 0} onClick={() => setPage(page - 1)}>← Prev</button>
          <span className="muted">Page {page + 1} of {pages} · {data.total} tasks</span>
          <button className="btn btn-ghost" disabled={page + 1 >= pages} onClick={() => setPage(page + 1)}>Next →</button>
        </div>
      )}

      {modal && <TaskFormModal task={modal.task} users={users} onClose={() => setModal(null)} />}
    </>
  );
}
