"use client"

import * as React from "react"
import { cn } from "@/lib/utils"

interface ResponsiveCardProps extends React.HTMLAttributes<HTMLDivElement> {
  title?: string
  description?: string
  actions?: React.ReactNode
}

const ResponsiveCard = React.forwardRef<HTMLDivElement, ResponsiveCardProps>(
  ({ className, title, description, children, actions, ...props }, ref) => (
    <div
      ref={ref}
      className={cn(
        "rounded-lg border border-border bg-card text-card-foreground shadow-xs card-responsive",
        className
      )}
      {...props}
    >
      {(title || description || actions) && (
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 p-6">
          <div>
            {title && (
              <h3 className="text-lg font-semibold leading-none tracking-tight">
                {title}
              </h3>
            )}
            {description && (
              <p className="mt-1 text-sm text-muted-foreground">
                {description}
              </p>
            )}
          </div>
          {actions && <div>{actions}</div>}
        </div>
      )}
      <div className="p-6 pt-0">
        {title || description || actions ? (
          <div className="pt-0">{children}</div>
        ) : (
          children
        )}
      </div>
    </div>
  )
)
ResponsiveCard.displayName = "ResponsiveCard"

export { ResponsiveCard }