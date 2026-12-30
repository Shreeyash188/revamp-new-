import {
  BarChart3,
  BookOpen,
  Clock,
  GitBranch,
  LogOut,
  PanelLeft,
  Settings,
  Shield,
  User,
} from "lucide-react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../context/AuthProvider";
import { cn } from "../lib/utils";
import { Button } from "./ui/button";
import { useSidebar } from "./ui/sidebar";

const dashboardItems = [
  { title: "Overview", url: "/dashboard", icon: BarChart3 },
  { title: "Repositories", url: "/repositories", icon: GitBranch },
  { title: "Vulnerabilities", url: "/vulnerabilities", icon: Shield },
];

const toolsItems = [
  { title: "Scan History", url: "/history", icon: Clock },
  { title: "Documentation", url: "/docs", icon: BookOpen },
  { title: "Settings", url: "/settings", icon: Settings },
];

export function AppSidebar() {
  const { open, setOpen } = useSidebar();
  const { logout, user } = useAuth();

  return (
    <aside
      className={cn(
        "fixed left-0 top-0 h-screen flex flex-col z-50",
        "border-r border-white/10 bg-[#070909] text-white",
        "transition-all duration-300 ease-in-out",
        open ? "w-64" : "w-16"
      )}
    >
      <div className="group relative flex h-16 shrink-0 items-center justify-between border-b border-white/10 px-4">
        <div className="flex items-center gap-3 min-w-0">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-cyan-200/20 bg-cyan-200/[0.08] text-cyan-100">
            <Shield className="h-5 w-5" />
          </div>

          {open && (
            <div className="flex flex-col min-w-0 overflow-hidden">
              <span className="truncate font-display text-sm font-semibold tracking-[-0.03em] text-white">ReVAMP</span>
              <span className="truncate text-[10px] uppercase tracking-[0.12em] text-white/35">
                Security Platform
              </span>
            </div>
          )}
        </div>

        <Button
          variant="ghost"
          size="icon"
          onClick={() => setOpen(!open)}
          className={cn(
            "h-7 w-7 shrink-0",
            "text-white/35 hover:bg-white/[0.06] hover:text-white",
            "transition-opacity duration-200",
            open ? "opacity-100" : "opacity-0 group-hover:opacity-100"
          )}
        >
          <PanelLeft className="h-4 w-4" />
        </Button>
      </div>

      <div className="flex-1 overflow-y-auto overflow-x-hidden px-3 py-6">
        <div className="mb-6">
          {open && (
            <div className="mb-3 px-2 text-[10px] font-semibold uppercase tracking-[0.18em] text-white/30">
              Platform
            </div>
          )}
          <nav className="space-y-1">
            {dashboardItems.map((item) => (
              <NavLink
                key={item.title}
                to={item.url}
                className={({ isActive }) =>
                  cn(
                    "relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition-all",
                    isActive
                       ? "bg-white/[0.07] text-white before:absolute before:inset-y-2 before:left-0 before:w-0.5 before:rounded-full before:bg-cyan-200"
                       : "text-white/45 hover:bg-white/[0.045] hover:text-white",
                    !open && "justify-center"
                  )
                }
              >
                <item.icon className="h-4 w-4 shrink-0" />
                {open && <span className="truncate">{item.title}</span>}
              </NavLink>
            ))}
          </nav>
        </div>

        <div>
          {open && (
            <div className="mb-3 px-2 text-[10px] font-semibold uppercase tracking-[0.18em] text-white/30">
              Tools & Config
            </div>
          )}
          <nav className="space-y-1">
            {toolsItems.map((item) => (
              <NavLink
                key={item.title}
                to={item.url}
                className={({ isActive }) =>
                  cn(
                    "relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm transition-all",
                    isActive
                       ? "bg-white/[0.07] text-white before:absolute before:inset-y-2 before:left-0 before:w-0.5 before:rounded-full before:bg-cyan-200"
                       : "text-white/45 hover:bg-white/[0.045] hover:text-white",
                    !open && "justify-center"
                  )
                }
              >
                <item.icon className="h-4 w-4 shrink-0" />
                {open && <span className="truncate">{item.title}</span>}
              </NavLink>
            ))}
          </nav>
        </div>
      </div>

      <div className="shrink-0 border-t border-white/10 p-4">
        {open && (
          <div className="mb-3 flex items-center gap-3">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl border border-white/10 bg-white/[0.05]">
              <User className="h-4 w-4" />
            </div>
            <div className="min-w-0 truncate text-sm text-white/70">
              {user?.email || "Guest"}
            </div>
          </div>
        )}

        <Button
          variant="outline"
          className={cn(
            "w-full gap-2 border-white/10 bg-white/[0.03] text-white/45 hover:border-rose-300/30 hover:bg-rose-300/[0.06] hover:text-rose-200",
            !open && "justify-center px-0"
          )}
          onClick={logout}
        >
          <LogOut className="h-4 w-4" />
          {open && "Sign Out"}
        </Button>
      </div>
    </aside>
  );
}
