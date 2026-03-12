export default function DashboardCard({
  icon,
  title,
  description,
  meta,
  children,
}: {
  icon: React.ReactNode;
  title: string;
  description?: string;
  meta?: React.ReactNode;
  children?: React.ReactNode;
}) {
  return (
    <div className="group relative rounded-xl border border-border p-4 transition-all duration-200 ease-out hover:shadow-md hover:border-primary/20 hover:bg-accent/20">
      <div className="flex items-start gap-3">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-muted">
          {icon}
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-sm font-semibold">{title}</span>
          </div>

          {description && (
            <p className="mt-0.5 text-xs text-muted-foreground">
              {description}
            </p>
          )}

          {meta && (
            <div className="mt-1 flex items-center gap-3 text-[11px] text-muted-foreground">
              {meta}
            </div>
          )}
        </div>
      </div>

      {children && <div className="mt-4">{children}</div>}
    </div>
  );
}
