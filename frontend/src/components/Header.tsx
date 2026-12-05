import { NavLink } from "react-router-dom";
import { useAuth } from "../auth/AuthContext";
import type { RealtimeStatus } from "../hooks/useRealtime";

const LABEL: Record<RealtimeStatus, string> = { live: "Live", connecting: "Connecting…", offline: "Offline" };

export function Header({ status }: { status: RealtimeStatus }) {
  const { user, logout } = useAuth();
  return (
    <header className="header">
      <div className="header-inner">
        <strong className="brand">Task Manager</strong>
        <nav>
          <NavLink to="/" end>Tasks</NavLink>
          <NavLink to="/account">Account</NavLink>
        </nav>
        <span className={`live live-${status}`} title="Real-time connection">
          <i /> {LABEL[status]}
        </span>
        <span className="muted">{user?.username}</span>
        <button className="btn btn-ghost" onClick={logout}>Log out</button>
      </div>
    </header>
  );
}
