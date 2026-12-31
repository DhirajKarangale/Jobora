import * as React from "react";
import { Link, useLocation } from "react-router-dom";
import {
  BarChart3,
  Bot,
  Briefcase,
  ClipboardList,
  FileText,
  Mail,
  MessageSquareText,
  Settings,
  UserCircle2,
} from "lucide-react";
import { cn } from "@/lib/utils";

interface NavItem {
  name: string;
  mobileName: string;
  path: string;
  icon: React.ComponentType<{ className?: string }>;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  {
    label: "Jobs",
    items: [
      { name: "Automation", mobileName: "Automation", path: "/", icon: Bot },
      { name: "Eligible Jobs", mobileName: "Eligible", path: "/eligible", icon: Briefcase },
      { name: "Job Tracker", mobileName: "Tracker", path: "/jobs", icon: ClipboardList },
    ],
  },
  {
    label: "Application Tools",
    items: [
      { name: "Resumes", mobileName: "Resumes", path: "/resumes", icon: FileText },
      { name: "Application Q&A", mobileName: "App Q&A", path: "/application-qa", icon: MessageSquareText },
      { name: "Outreach Emails", mobileName: "Emails", path: "/outreach-emails", icon: Mail },
    ],
  },
  {
    label: "Insights & Setup",
    items: [
      { name: "Analytics", mobileName: "Analytics", path: "/analytics", icon: BarChart3 },
      { name: "Profile", mobileName: "Profile", path: "/profile", icon: UserCircle2 },
      { name: "Settings", mobileName: "Settings", path: "/settings", icon: Settings },
    ],
  },
];

const ALL_NAV_ITEMS = NAV_GROUPS.flatMap((g) => g.items);

export function Sidebar() {
  const location = useLocation();

  const renderLink = (item: NavItem, mobile = false) => {
    const isActive = location.pathname === item.path;
    return (
      <Link
        key={item.path}
        to={item.path}
        className={cn(
          mobile
            ? "flex flex-col items-center gap-1 px-2 py-1.5 rounded-lg text-[10px] font-medium transition-all duration-200 group shrink-0 min-w-[64px] justify-center text-center"
            : "flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-all duration-200 group",
          isActive
            ? "bg-indigo-500/10 text-indigo-600 dark:text-indigo-400"
            : "text-muted-foreground hover:bg-muted/50 hover:text-foreground"
        )}
      >
        <item.icon
          className={cn(
            "w-4 h-4 transition-colors shrink-0",
            isActive
              ? "text-indigo-600 dark:text-indigo-400"
              : "text-muted-foreground group-hover:text-foreground"
          )}
        />
        <span className="whitespace-nowrap overflow-hidden text-ellipsis leading-tight">
          {mobile ? item.mobileName : item.name}
        </span>
      </Link>
    );
  };

  return (
    <aside className="w-full md:w-64 border-t md:border-t-0 md:border-r border-border/40 bg-background/80 backdrop-blur-xl flex-shrink-0 flex md:flex-col h-auto md:h-full z-40 shadow-sm order-last md:order-first">
      <div className="hidden md:flex h-[73px] px-6 border-b border-border/40 items-center gap-3 shrink-0">
        <div className="h-10 w-10 rounded-xl bg-gradient-to-tr from-indigo-600 via-purple-600 to-pink-500 flex items-center justify-center shadow-lg shadow-indigo-500/20 text-white font-extrabold text-xl tracking-wider shrink-0">
          J
        </div>
        <div>
          <h1 className="text-xl font-black tracking-tight bg-gradient-to-r from-foreground via-foreground/90 to-muted-foreground bg-clip-text text-transparent truncate">
            JOBORA
          </h1>
          <p className="text-[10px] text-muted-foreground font-semibold uppercase tracking-widest leading-none mt-0.5">
            Workspace
          </p>
        </div>
      </div>

      {/* Desktop grouped navigation */}
      <nav aria-label="Main navigation" className="hidden md:flex flex-col p-4 space-y-5 overflow-y-auto flex-1">
        {NAV_GROUPS.map((group) => (
          <div key={group.label} className="space-y-1">
            <p className="px-3 pb-1 text-[10px] font-bold uppercase tracking-wider text-muted-foreground/80">
              {group.label}
            </p>
            {group.items.map((item) => renderLink(item, false))}
          </div>
        ))}
      </nav>

      {/* Mobile scrollable bottom navigation */}
      <nav aria-label="Mobile navigation" className="flex md:hidden p-1.5 flex-row overflow-x-auto gap-1 w-full">
        {ALL_NAV_ITEMS.map((item) => renderLink(item, true))}
      </nav>
    </aside>
  );
}
