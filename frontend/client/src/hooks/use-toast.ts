import { toast as sonner } from "sonner"

/**
 * Compatibility shim over sonner (see components/ui/toaster.tsx).
 *
 * Keeps the historical `useToast()` / `toast({ title, description, variant })`
 * API so existing call sites keep working, while rendering through the
 * token-themed sonner surface.
 */
export interface ToastOptions {
  title?: string
  description?: string
  variant?: "default" | "destructive" | "success" | "warning"
}

export function toast({ title, description, variant }: ToastOptions) {
  const body = { description }
  if (variant === "destructive") return sonner.error(title ?? "Error", body)
  if (variant === "success") return sonner.success(title ?? "Success", body)
  if (variant === "warning") return sonner.warning(title ?? "Warning", body)
  return sonner(title ?? "", body)
}

export function useToast() {
  return { toast, toasts: [] as unknown[] }
}
