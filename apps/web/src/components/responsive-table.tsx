"use client"

import * as React from "react"
import { cn } from "@/lib/utils"

type ResponsiveTableProps = React.HTMLAttributes<HTMLDivElement> & {
  // Responsive table container props
}

const ResponsiveTable = React.forwardRef<HTMLDivElement, ResponsiveTableProps>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn("table-responsive", className)}
      {...props}
    />
  )
)
ResponsiveTable.displayName = "ResponsiveTable"

type ResponsiveTableHeaderProps = React.HTMLAttributes<HTMLDivElement> & {
  // Responsive table header props
}

const ResponsiveTableHeader = React.forwardRef<HTMLDivElement, ResponsiveTableHeaderProps>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn("flex flex-col gap-4", className)}
      {...props}
    />
  )
)
ResponsiveTableHeader.displayName = "ResponsiveTableHeader"

type ResponsiveTableRowProps = React.HTMLAttributes<HTMLDivElement> & {
  // Responsive table row props
}

const ResponsiveTableRow = React.forwardRef<HTMLDivElement, ResponsiveTableRowProps>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref}
      className={cn("flex flex-col md:table-row gap-4 md:gap-0 border-b border-border py-4 md:py-3", className)}
      {...props}
    />
  )
)
ResponsiveTableRow.displayName = "ResponsiveTableRow"

type ResponsiveTableHeadProps = React.ThHTMLAttributes<HTMLTableCellElement> & {
  // Responsive table head props
}

const ResponsiveTableHead = React.forwardRef<HTMLTableCellElement, ResponsiveTableHeadProps>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref as React.Ref<HTMLDivElement>}
      className={cn(
        "md:table-cell text-left text-sm font-medium text-muted-foreground md:px-4 md:py-2",
        "pb-2 md:pb-0 font-semibold text-base md:text-sm",
        className
      )}
      {...props}
    />
  )
)
ResponsiveTableHead.displayName = "ResponsiveTableHead"

type ResponsiveTableCellProps = React.TdHTMLAttributes<HTMLTableCellElement> & {
  // Responsive table cell props
}

const ResponsiveTableCell = React.forwardRef<HTMLTableCellElement, ResponsiveTableCellProps>(
  ({ className, ...props }, ref) => (
    <div
      ref={ref as React.Ref<HTMLDivElement>}
      className={cn(
        "md:table-cell align-middle md:px-4 md:py-2",
        "flex justify-between md:justify-start md:table-cell py-1",
        className
      )}
      {...props}
    />
  )
)
ResponsiveTableCell.displayName = "ResponsiveTableCell"

// Mobile label component for responsive tables
type MobileTableLabelProps = React.HTMLAttributes<HTMLSpanElement> & {
  // Mobile table label props
}

const MobileTableLabel = React.forwardRef<HTMLSpanElement, MobileTableLabelProps>(
  ({ className, ...props }, ref) => (
    <span
      ref={ref}
      className={cn(
        "font-medium text-muted-foreground md:hidden mr-2",
        className
      )}
      {...props}
    />
  )
)
MobileTableLabel.displayName = "MobileTableLabel"

export {
  ResponsiveTable,
  ResponsiveTableHeader,
  ResponsiveTableRow,
  ResponsiveTableHead,
  ResponsiveTableCell,
  MobileTableLabel
}