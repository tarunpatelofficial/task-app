import { Component, ErrorInfo, ReactNode } from "react";

interface Props {
  children: ReactNode;
}
interface State {
  error: Error | null;
}

/**
 * Catches errors thrown while rendering anything below it, so a bug shows a readable
 * message with a Reload button instead of a blank white page.
 * (Error boundaries must be class components; React has no hook for this.)
 */
export class ErrorBoundary extends Component<Props, State> {
  state: State = { error: null };

  static getDerivedStateFromError(error: Error): State {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Unhandled UI error:", error, info.componentStack);
  }

  render() {
    const { error } = this.state;
    if (!error) return this.props.children;
    return (
      <div className="auth" role="alert">
        <div className="panel">
          <h1>Something went wrong</h1>
          <p className="muted">The page hit an unexpected error. Reloading usually fixes it.</p>
          <p className="error">{error.message || String(error)}</p>
          <button className="btn" onClick={() => window.location.reload()}>Reload page</button>
        </div>
      </div>
    );
  }
}
