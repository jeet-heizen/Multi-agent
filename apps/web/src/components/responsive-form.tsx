"use client"

import * as React from "react"
import { cn } from "@/lib/utils"
import { Label } from "@/components/ui/label"

interface ResponsiveFormFieldProps extends React.HTMLAttributes<HTMLDivElement> {
  label?: string
  required?: boolean
  error?: string
}

const ResponsiveFormField = React.forwardRef<HTMLDivElement, ResponsiveFormFieldProps>(
  ({ className, label, required, error, children, ...props }, ref) => (
    <div
      ref={ref}
      className={cn("space-y-2", className)}
      {...props}
    >
      {label && (
        <Label className={cn(error && "text-destructive")}>
          {label}
          {required && <span className="text-destructive"> *</span>}
        </Label>
      )}
      {children}
      {error && (
        <p className="text-sm text-destructive">{error}</p>
      )}
    </div>
  )
)
ResponsiveFormField.displayName = "ResponsiveFormField"

interface ResponsiveFormGridProps extends React.HTMLAttributes<HTMLDivElement> {
  cols?: 1 | 2 | 3
}

const ResponsiveFormGrid = React.forwardRef<HTMLDivElement, ResponsiveFormGridProps>(
  ({ className, cols = 1, children, ...props }, ref) => (
    <div
      ref={ref}
      className={cn(
        "grid gap-6",
        cols === 1 && "grid-cols-1",
        cols === 2 && "grid-cols-1 md:grid-cols-2",
        cols === 3 && "grid-cols-1 md:grid-cols-3",
        className
      )}
      {...props}
    >
      {children}
    </div>
  )
)
ResponsiveFormGrid.displayName = "ResponsiveFormGrid"

export { ResponsiveFormField, ResponsiveFormGrid }