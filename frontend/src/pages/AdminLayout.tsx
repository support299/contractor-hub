import { useEffect, useState } from "react";
import { Link, Navigate, Outlet, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { LogOut, Menu } from "lucide-react";
import { Logo } from "@/components/Logo";
import { AlertsBanner } from "@/components/AlertsBanner";
import { NotificationBell } from "@/components/NotificationBell";
import {
  QuickEntryHeaderButton,
  QuickEntryProvider,
} from "@/components/QuickEntryProvider";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet";
import { clearAuth, isAdminSession, refreshSession } from "@/lib/api";
import { useSession } from "@/lib/hub-store";
import { cn } from "@/lib/utils";

export default function AdminLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const session = useSession();
  const admin = isAdminSession(session);
  const [searchParams] = useSearchParams();
  const [navOpen, setNavOpen] = useState(false);
  const roleLabel = (session?.role || "staff").toUpperCase();
  useEffect(() => {
    void refreshSession();
  }, []);
  const navItems = [
    { to: "/admin/dashboard", label: "Dashboard" },
    ...(admin ? [{ to: "/admin/quick-entry", label: "Quick Entry" }] : []),
    ...(admin ? [{ to: "/admin/scoreboard", label: "Scoreboard" }] : []),
    { to: "/admin/payrolls", label: "Payrolls" },
    ...(admin ? [{ to: "/admin/contractor-pay", label: "Contractor Pay" }] : []),
    ...(admin
      ? [{ to: "/admin/my-schedule", label: "Contractor Schedules" }]
      : session?.role === "contractor"
        ? [{ to: "/admin/my-schedule", label: "My Schedule" }]
        : []),
    { to: "/admin/calendar", label: "Calendar" },
    ...(admin || session?.role === "employee" ? [{ to: "/admin/ratings", label: "Ratings" }] : []),
    { to: "/admin/announcements", label: "Announcements" },
    { to: "/admin/resources", label: "Resources" },
    { to: "/admin/profile", label: "Profile" },
    ...(admin ? [{ to: "/admin/data", label: "Records" }] : []),
  ];
  const adminNavItems = admin
    ? [
        { to: "/admin/settings", label: "Settings" },
        { to: "/admin/forms", label: "Forms" },
      ]
    : [];

  useEffect(() => {
    setNavOpen(false);
  }, [location.pathname]);

  const logout = () => {
    clearAuth();
    navigate("/login", { replace: true });
  };

  if (
    searchParams.get("tv") === "1" &&
    location.pathname.startsWith("/admin/scoreboard")
  ) {
    return <Navigate to="/tv/scoreboard" replace />;
  }

  const navLinkClass = (to: string) =>
    cn(
      "block px-3 py-2 rounded-lg text-sm font-medium transition",
      location.pathname.startsWith(to)
        ? "bg-emerald-100 text-emerald-700"
        : "text-muted-foreground hover:bg-muted hover:text-foreground",
    );

  const renderLinks = (
    items: { to: string; label: string }[],
    onNavigate?: () => void,
  ) =>
    items.map((item) => (
      <Link key={item.to} to={item.to} onClick={onNavigate} className={navLinkClass(item.to)}>
        {item.label}
      </Link>
    ));

  return (
    <QuickEntryProvider>
      <div className="h-dvh bg-background flex flex-col overflow-hidden">
        <AlertsBanner />
        <header className="border-b bg-card shrink-0 z-40">
          <div className="px-3 py-2.5 md:px-6 md:py-4 flex items-center gap-2">
            <Button
              type="button"
              variant="ghost"
              size="icon"
              className="md:hidden shrink-0"
              aria-label="Open menu"
              onClick={() => setNavOpen(true)}
            >
              <Menu className="h-5 w-5" />
            </Button>
            <div className="flex items-center gap-2 min-w-0 flex-1">
              <Logo className="h-8 md:h-10 w-auto max-w-[9.5rem] sm:max-w-[14rem] md:max-w-none shrink min-w-0" />
              <span className="px-1.5 sm:px-2 py-0.5 rounded-md bg-foreground text-background text-[10px] sm:text-xs font-semibold shrink-0">
                {roleLabel}
              </span>
              {session?.name ? (
                <Link
                  to="/admin/profile"
                  className="text-sm text-muted-foreground truncate hidden lg:inline hover:text-foreground"
                >
                  {session.name}
                </Link>
              ) : null}
            </div>
            <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
              {admin ? <QuickEntryHeaderButton /> : null}
              <NotificationBell />
              <Button
                variant="outline"
                size="sm"
                className="hidden md:inline-flex"
                onClick={logout}
              >
                Sign out
              </Button>
            </div>
          </div>
        </header>

        <Sheet open={navOpen} onOpenChange={setNavOpen}>
          <SheetContent
            side="left"
            className="w-[min(20rem,85vw)] p-0 gap-0 flex flex-col h-dvh max-h-dvh overflow-hidden"
          >
            <SheetHeader className="px-4 py-4 border-b text-left space-y-1 shrink-0">
              <SheetTitle className="text-base">Menu</SheetTitle>
              <SheetDescription className="sr-only">
                Hub navigation
              </SheetDescription>
              {session?.name ? (
                <Link
                  to="/admin/profile"
                  onClick={() => setNavOpen(false)}
                  className="text-sm text-muted-foreground truncate hover:text-foreground"
                >
                  {session.name}
                </Link>
              ) : null}
            </SheetHeader>
            <nav className="flex-1 min-h-0 overflow-y-auto p-3 flex flex-col gap-1">
              {renderLinks(navItems, () => setNavOpen(false))}
            </nav>
            {adminNavItems.length > 0 ? (
              <div className="px-3 py-2 border-t flex flex-col gap-1 shrink-0">
                {renderLinks(adminNavItems, () => setNavOpen(false))}
              </div>
            ) : null}
            <div className="p-3 border-t shrink-0">
              <Button variant="outline" className="w-full" onClick={logout}>
                <LogOut className="h-4 w-4" />
                Sign out
              </Button>
            </div>
          </SheetContent>
        </Sheet>

        <div className="flex-1 min-h-0 px-3 py-4 md:px-6 md:py-6 grid grid-cols-1 md:grid-cols-[200px_minmax(0,1fr)] gap-4 md:gap-6 overflow-hidden">
          <nav className="hidden md:flex flex-col min-h-0">
            <div className="flex flex-col gap-1 overflow-y-auto min-h-0">
              {renderLinks(navItems)}
            </div>
            {adminNavItems.length > 0 ? (
              <div className="mt-auto pt-3 border-t flex flex-col gap-1 shrink-0">
                {renderLinks(adminNavItems)}
              </div>
            ) : null}
          </nav>
          <main className="min-w-0 min-h-0 overflow-y-auto">
            <Outlet />
          </main>
        </div>
      </div>
    </QuickEntryProvider>
  );
}
