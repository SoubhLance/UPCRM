import { useState } from "react";
import { Bell, Menu } from "lucide-react";
import Logo from "@/components/Logo";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import { useAuth } from "@/context/AuthContext";
import { useNotifications } from "@/context/NotificationContext";
import NavList from "./NavList";

const ICON_BUTTON =
  "relative grid size-11 cursor-pointer place-items-center rounded-lg outline-none transition-colors hover:bg-accent focus-visible:ring-2 focus-visible:ring-ring";

export default function Navbar() {
  const { user } = useAuth();
  const { notifications, unreadCount, markAllRead } = useNotifications();
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <div className="sticky top-0 z-30 flex h-16 items-center gap-2 border-b bg-background px-3 sm:px-6 lg:px-8">
      <Sheet open={menuOpen} onOpenChange={setMenuOpen}>
        <SheetTrigger className={`${ICON_BUTTON} lg:hidden`} aria-label="Open menu">
          <Menu size={20} strokeWidth={1.75} />
        </SheetTrigger>
        <SheetContent side="left" className="flex w-72 max-w-[85vw] flex-col gap-0 bg-sidebar p-0">
          <div className="px-6 pt-7 pb-3">
            <SheetTitle asChild>
              <div>
                <Logo />
              </div>
            </SheetTitle>
            <SheetDescription className="sr-only">Pages of the app</SheetDescription>
          </div>
          <NavList onNavigate={() => setMenuOpen(false)} />
        </SheetContent>
      </Sheet>
      <div className="lg:hidden">
        <Logo size="sm" />
      </div>

      <div className="ml-auto flex items-center gap-2 sm:gap-4">
        <p className="hidden text-sm text-muted-foreground md:block">
          {new Date().toLocaleDateString("en-US", {
            weekday: "long",
            month: "long",
            day: "numeric",
          })}
        </p>
        <Popover onOpenChange={(open) => !open && markAllRead()}>
          <PopoverTrigger
            className={ICON_BUTTON}
            aria-label={unreadCount ? `Notifications, ${unreadCount} new` : "Notifications"}
          >
            <Bell size={19} strokeWidth={1.75} />
            {unreadCount > 0 && (
              <span className="absolute top-1 right-1 grid h-5 min-w-5 place-items-center rounded-full bg-primary px-1 text-xs font-semibold text-primary-foreground">
                {unreadCount}
              </span>
            )}
          </PopoverTrigger>
          <PopoverContent align="end" className="w-80 max-w-[calc(100vw-1.5rem)] rounded-xl p-0">
            <p className="border-b px-4 py-3 text-sm font-semibold">Notifications</p>
            {notifications.length === 0 ? (
              <p className="px-4 py-8 text-center text-sm text-muted-foreground">
                Nothing yet. Uploads and campaigns you start show up here.
              </p>
            ) : (
              <ul className="max-h-80 divide-y overflow-y-auto">
                {notifications.map((n) => (
                  <li key={n.id} className="px-4 py-3">
                    <p className="text-sm font-medium">{n.title}</p>
                    <p className="mt-0.5 text-sm text-muted-foreground">{n.message}</p>
                  </li>
                ))}
              </ul>
            )}
          </PopoverContent>
        </Popover>
        {user && (
          <div className="hidden border-l pl-4 text-sm leading-tight sm:block">
            <p className="max-w-48 truncate font-medium">{user.email}</p>
            <p className="mt-0.5 text-xs text-muted-foreground capitalize">{user.role}</p>
          </div>
        )}
      </div>
    </div>
  );
}
