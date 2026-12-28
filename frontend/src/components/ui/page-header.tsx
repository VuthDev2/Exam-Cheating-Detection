import * as React from "react";

interface PageHeaderProps {
  title: string;
  description?: string;
  back?: React.ReactNode;
  actions?: React.ReactNode;
}

export function PageHeader({
  title,
  description,
  back,
  actions,
}: PageHeaderProps) {
  return (
    <div className="flex flex-col gap-3 border-b border-border/70 pb-5">
      {back && <div className="w-fit">{back}</div>}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-center lg:justify-between">
        <div className="min-w-0">
          <h1 className="text-page-title text-foreground sm:text-[26px] sm:leading-8">
            {title}
          </h1>
          {description && (
            <p className="mt-1.5 max-w-2xl text-description text-secondary">
              {description}
            </p>
          )}
        </div>
        {actions && (
          <div className="flex shrink-0 flex-wrap items-center gap-2">
            {actions}
          </div>
        )}
      </div>
    </div>
  );
}
