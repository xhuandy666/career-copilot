import type { ComponentPropsWithoutRef, ReactNode } from "react";
import type { RunStatus, WorkflowStatus } from "@/lib/types";

const statusLabel: Record<RunStatus | WorkflowStatus, string> = {
  queued: "排队中",
  running: "运行中",
  cancelling: "取消中",
  needs_input: "需补充",
  succeeded: "已完成",
  failed: "失败",
  cancelled: "已取消",
  pending: "待开始",
  skipped: "已跳过",
};

const statusClass: Record<RunStatus | WorkflowStatus, string> = {
  queued: "border-[oklch(0.72_0.06_210)] bg-[oklch(0.96_0.018_210)] text-[oklch(0.32_0.08_210)]",
  running: "border-[oklch(0.72_0.06_210)] bg-[oklch(0.96_0.018_210)] text-[oklch(0.32_0.08_210)]",
  cancelling: "border-[oklch(0.76_0.11_70)] bg-[oklch(0.96_0.04_70)] text-[oklch(0.38_0.09_70)]",
  needs_input: "border-[oklch(0.76_0.11_70)] bg-[oklch(0.96_0.04_70)] text-[oklch(0.38_0.09_70)]",
  succeeded: "border-[oklch(0.74_0.08_155)] bg-[oklch(0.96_0.025_155)] text-[oklch(0.3_0.08_155)]",
  failed: "border-[oklch(0.75_0.12_28)] bg-[oklch(0.96_0.03_28)] text-[oklch(0.36_0.13_28)]",
  cancelled: "border-[var(--border)] bg-[var(--surface)] text-[var(--muted)]",
  pending: "border-[var(--border)] bg-[var(--surface)] text-[var(--muted)]",
  skipped: "border-[var(--border)] bg-[var(--surface)] text-[var(--muted)]",
};

export function StatusBadge({ status }: { status: RunStatus | WorkflowStatus }) {
  return (
    <span
      className={`inline-flex min-h-7 items-center rounded-full border px-2.5 text-xs font-semibold ${statusClass[status]}`}
    >
      {statusLabel[status]}
    </span>
  );
}

export function Panel({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={`rounded-xl border border-[var(--border)] bg-[var(--surface-raised)] ${className}`}
    >
      {children}
    </section>
  );
}

export function SectionHeader({
  title,
  description,
  action,
}: {
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3 border-b border-[var(--border)] px-5 py-4 md:flex-row md:items-start md:justify-between">
      <div className="min-w-0">
        <h2 className="text-base font-semibold leading-tight text-[var(--ink)]">{title}</h2>
        {description ? (
          <p className="mt-1 max-w-[72ch] text-sm leading-6 text-[var(--muted)]">{description}</p>
        ) : null}
      </div>
      {action ? <div className="shrink-0">{action}</div> : null}
    </div>
  );
}

export function PrimaryButton(props: ComponentPropsWithoutRef<"button">) {
  const { className = "", ...rest } = props;
  return (
    <button
      className={`inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-transparent bg-[var(--primary)] px-4 text-sm font-semibold text-white transition hover:bg-[var(--primary-hover)] active:translate-y-px disabled:opacity-60 ${className}`}
      {...rest}
    />
  );
}

export function SecondaryButton(props: ComponentPropsWithoutRef<"button">) {
  const { className = "", ...rest } = props;
  return (
    <button
      className={`inline-flex min-h-10 items-center justify-center gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-raised)] px-4 text-sm font-semibold text-[var(--ink)] transition hover:bg-[var(--surface)] active:translate-y-px disabled:opacity-60 ${className}`}
      {...rest}
    />
  );
}

export function Field({
  label,
  helper,
  children,
}: {
  label: string;
  helper?: string;
  children: ReactNode;
}) {
  return (
    <label className="grid gap-2">
      <span className="text-sm font-semibold text-[var(--ink)]">{label}</span>
      {children}
      {helper ? <span className="text-xs leading-5 text-[var(--muted)]">{helper}</span> : null}
    </label>
  );
}

export function TextInput(props: ComponentPropsWithoutRef<"input">) {
  const { className = "", ...rest } = props;
  return (
    <input
      className={`min-h-10 rounded-lg border border-[var(--border)] bg-white px-3 text-sm text-[var(--ink)] placeholder:text-[oklch(0.42_0.018_255)] focus:border-[var(--primary)] ${className}`}
      {...rest}
    />
  );
}

export function TextArea(props: ComponentPropsWithoutRef<"textarea">) {
  const { className = "", ...rest } = props;
  return (
    <textarea
      className={`min-h-28 resize-y rounded-lg border border-[var(--border)] bg-white px-3 py-2 text-sm text-[var(--ink)] placeholder:text-[oklch(0.42_0.018_255)] focus:border-[var(--primary)] ${className}`}
      {...rest}
    />
  );
}

export function Metric({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail: string;
}) {
  return (
    <div className="rounded-lg border border-[var(--border)] bg-white px-4 py-3">
      <div className="text-sm font-semibold text-[var(--ink)]">{value}</div>
      <div className="mt-1 text-xs font-medium text-[var(--muted)]">{label}</div>
      <div className="mt-2 text-xs leading-5 text-[var(--muted)]">{detail}</div>
    </div>
  );
}
