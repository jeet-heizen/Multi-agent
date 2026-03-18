"use client"

import * as React from "react"
import { MobileNav } from "@/components/mobile-nav"

export function MobileHeader({ 
  title,
  actions
}: { 
  title?: string;
  actions?: React.ReactNode;
}) {
  return (
    <header className="md:hidden fixed top-0 left-0 right-0 h-16 bg-background border-b border-border z-40 flex items-center justify-between px-4 mobile-safe-area">
      <div className="flex items-center gap-2">
        <MobileNav />
        {title && (
          <h1 className="text-lg font-semibold truncate max-w-[200px]">
            {title}
          </h1>
        )}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </header>
  )
}