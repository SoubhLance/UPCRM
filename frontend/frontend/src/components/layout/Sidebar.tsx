import Logo from "@/components/Logo";
import NavList from "./NavList";

export default function Sidebar() {
  return (
    <aside className="sticky top-0 hidden h-dvh w-60 shrink-0 flex-col border-r bg-sidebar text-sidebar-foreground lg:flex">
      <div className="px-6 pt-7 pb-3">
        <Logo />
      </div>
      <NavList />
    </aside>
  );
}
