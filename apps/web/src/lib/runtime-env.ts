/**
 * Read a NEXT_PUBLIC_* env var at runtime.
 *
 * In production we serve /env.js which sets window.__env from the container's
 * actual environment variables (written by scripts/generate-runtime-env.sh at
 * container startup). This means you never need to rebuild the image to change
 * a public env value — just update .env.local on the VM and restart.
 *
 * Falls back to process.env so local `next dev` still works without any script.
 */
export function runtimeEnv(key: string, fallback = ""): string {
  if (typeof window !== "undefined") {
    const win = window as unknown as { __env?: Record<string, string> };
    const val = win.__env?.[key];
    if (val !== undefined && val !== "") return val;
  }
  return (process.env[key] as string | undefined) ?? fallback;
}
