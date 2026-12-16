import type { ReactNode } from "react";
import { IconAlert, IconCheck } from "./Icons";

export function Spinner({ size = 18 }: { size?: number }) {
  return (
    <span
      className="spinner"
      style={{ width: size, height: size }}
      role="status"
      aria-label="Loading"
    />
  );
}

export function ErrorBanner({ message, onDismiss }: { message: string; onDismiss?: () => void }) {
  if (!message) return null;
  return (
    <div className="banner banner-error" role="alert">
      <span className="banner-icon">
        <IconAlert size={18} />
      </span>
      <span>{message}</span>
      {onDismiss && (
        <button type="button" onClick={onDismiss} aria-label="Dismiss error">
          ×
        </button>
      )}
    </div>
  );
}

export function SuccessBanner({ message, onDismiss }: { message: string; onDismiss?: () => void }) {
  if (!message) return null;
  return (
    <div className="banner banner-success" role="status">
      <span className="banner-icon">
        <IconCheck size={18} />
      </span>
      <span>{message}</span>
      {onDismiss && (
        <button type="button" onClick={onDismiss} aria-label="Dismiss message">
          ×
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  hint,
  action,
  tone = "neutral",
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
  tone?: "neutral" | "success";
}) {
  return (
    <div className="empty-state">
      <span className={`empty-mark ${tone === "success" ? "empty-mark-success" : ""}`}>
        {tone === "success" ? "✓" : "–"}
      </span>
      <h3>{title}</h3>
      {hint && <p>{hint}</p>}
      {action}
    </div>
  );
}

export function Skeleton({ height = 16, width = "100%" }: { height?: number; width?: string | number }) {
  return <span className="skeleton" style={{ height, width }} aria-hidden="true" />;
}

export function DashboardSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading dashboard">
      <div className="kpi-grid">
        {[0, 1, 2, 3].map((index) => (
          <div className="card kpi-card kpi-skeleton" key={index}>
            <Skeleton height={12} width="52%" />
            <div style={{ marginTop: 14 }}>
              <Skeleton height={30} width="46%" />
            </div>
            <div style={{ marginTop: 12 }}>
              <Skeleton height={10} width="68%" />
            </div>
          </div>
        ))}
      </div>
      <div className="card skeleton-chart">
        <Skeleton height={14} width="24%" />
        <div className="skeleton-chart-grid">
          <div className="skeleton-gauge">
            <Skeleton height={190} width={190} />
          </div>
          <div className="skeleton-bars">
            <Skeleton height={12} width="30%" />
            <Skeleton height={170} />
            <Skeleton height={12} width="56%" />
          </div>
        </div>
      </div>
      <div className="card skeleton-card">
        <Skeleton height={14} width="22%" />
        <div className="skeleton-pills">
          {[76, 104, 88, 120, 70].map((width) => (
            <Skeleton height={28} width={width} key={width} />
          ))}
        </div>
      </div>
    </div>
  );
}

export function PanelSkeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div className="card panel-skeleton" aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, index) => (
        <div className="panel-skeleton-row" key={index}>
          <Skeleton height={14} width={`${58 - index * 4}%`} />
          <Skeleton height={10} width={`${34 + index * 3}%`} />
        </div>
      ))}
    </div>
  );
}
