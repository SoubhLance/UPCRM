interface LogoProps {
  size?: "sm" | "md";
}

export default function Logo({ size = "md" }: LogoProps) {
  return (
    <div className="leading-none">
      <p className={`font-bold tracking-tight ${size === "sm" ? "text-lg" : "text-2xl"}`}>
        UP<span className="text-primary">CRM</span>
      </p>
      {size === "md" && <p className="mt-1.5 text-xs text-muted-foreground">Customer retention</p>}
    </div>
  );
}
