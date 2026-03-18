import * as React from "react"

type Breakpoint = "xs" | "sm" | "md" | "lg" | "xl" | "2xl"

export function useBreakpoint(breakpoint: Breakpoint): boolean {
  const [matches, setMatches] = React.useState(false)

  React.useEffect(() => {
    const breakpointValues: Record<Breakpoint, number> = {
      xs: 0,
      sm: 640,
      md: 768,
      lg: 1024,
      xl: 1280,
      "2xl": 1536,
    }

    const query = `(min-width: ${breakpointValues[breakpoint]}px)`
    const media = window.matchMedia(query)
    
    if (media.matches !== matches) {
      setMatches(media.matches)
    }
    
    const listener = () => setMatches(media.matches)
    media.addEventListener("change", listener)
    
    return () => media.removeEventListener("change", listener)
  }, [breakpoint, matches])

  return matches
}