import { createFileRoute, Navigate } from "@tanstack/react-router";
import { useEffect, useState } from "react";
import { AlertTriangle, Clock, Eye, EyeOff } from "lucide-react";
import GlassCurves from "@/components/GlassCurves";
import Logo from "@/components/Logo";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useAuth } from "@/context/AuthContext";
import { apiErrorMessage } from "@/lib/api/client";
import { sessionHasExpired } from "@/lib/session";

export const Route = createFileRoute("/login")({
  component: LoginPage,
});

function LoginPage() {
  const { login, user } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [expired] = useState(sessionHasExpired);

  useEffect(() => {
    document.title = "Log in | UPCRM";
  }, []);

  if (user) return <Navigate to="/dashboard" replace />;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoading(true);
    setError("");
    try {
      await login(email, password);
    } catch (err) {
      setError(apiErrorMessage(err, "Login did not work. Please try again."));
      setLoading(false);
    }
  };

  return (
    <div className="relative isolate flex min-h-dvh flex-col overflow-hidden bg-background lg:flex-row">
      <div className="relative -z-10 h-56 shrink-0 sm:h-72 lg:absolute lg:inset-y-0 lg:right-0 lg:h-auto lg:w-2/3">
        <GlassCurves className="absolute inset-0 size-full mask-b-from-70% lg:mask-b-from-100% lg:mask-l-from-75%" />
      </div>

      <main className="flex flex-1 flex-col px-6 pt-8 pb-10 sm:mx-auto sm:w-full sm:max-w-md lg:mx-0 lg:w-[30rem] lg:max-w-none lg:flex-none lg:px-16 lg:py-12">
        <Logo />
        <div className="mt-10 lg:my-auto">
          <h1 className="text-3xl font-semibold tracking-tight lg:text-4xl">Welcome back</h1>
          <p className="mt-2 text-muted-foreground">Log in to see who to win back today.</p>

          {expired && !error && (
            <p
              role="status"
              className="mt-6 flex gap-2.5 rounded-lg bg-info-soft p-3 text-sm text-info"
            >
              <Clock size={18} className="mt-px shrink-0" aria-hidden="true" />
              Your session has ended. Please log in again.
            </p>
          )}
          {error && (
            <p
              role="alert"
              className="mt-6 flex gap-2.5 rounded-lg bg-destructive-soft p-3 text-sm text-destructive"
            >
              <AlertTriangle size={18} className="mt-px shrink-0" aria-hidden="true" />
              {error}
            </p>
          )}

          <form onSubmit={handleSubmit} className="mt-8 space-y-5">
            <div className="space-y-2">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                type="email"
                autoComplete="username"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                className="h-12 bg-card"
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <div className="relative">
                <Input
                  id="password"
                  type={showPassword ? "text" : "password"}
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  className="h-12 bg-card pr-12"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  className="absolute inset-y-0 right-0 grid w-12 cursor-pointer place-items-center rounded-md text-muted-foreground outline-none hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                >
                  {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                </button>
              </div>
            </div>
            <Button type="submit" disabled={loading} className="h-12 w-full text-base">
              {loading ? "Logging in…" : "Log in"}
            </Button>
          </form>
        </div>
      </main>
    </div>
  );
}
