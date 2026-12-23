import { useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { supabase } from "../lib/supabase";
import { useAuth } from "../lib/auth-context";

type AuthMode = "login" | "register" | "reset";

export function LoginPage() {
  const { session } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from =
    (location.state as { from?: string } | null)?.from || "/";

  const [mode, setMode] = useState<AuthMode>("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  if (session) {
    return <Navigate to={from} replace />;
  }

  const switchMode = (next: AuthMode) => {
    setMode(next);
    setError(null);
    setNotice(null);
  };

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    setSubmitting(true);

    try {
      const trimmedEmail = email.trim();
      if (mode === "login") {
        const { error: signInError } = await supabase.auth.signInWithPassword({
          email: trimmedEmail,
          password,
        });
        if (signInError) {
          setError(signInError.message);
          return;
        }
        navigate(from, { replace: true });
      } else if (mode === "register") {
        const { data, error: signUpError } = await supabase.auth.signUp({
          email: trimmedEmail,
          password,
        });
        if (signUpError) {
          setError(signUpError.message);
          return;
        }
        if (data.session) {
          navigate("/", { replace: true });
        } else {
          setNotice(
            "Account created. Check your email to confirm your address before signing in."
          );
          setMode("login");
        }
      } else {
        const { error: resetError } = await supabase.auth.resetPasswordForEmail(
          trimmedEmail,
          { redirectTo: `${window.location.origin}/login` }
        );
        if (resetError) {
          setError(resetError.message);
          return;
        }
        setNotice("Password reset link sent. Check your email inbox.");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="min-h-screen bg-surface flex items-center justify-center px-4 py-12">
      <div className="w-full max-w-sm space-y-6">
        <div className="text-center space-y-1.5">
          <h1 className="text-xl font-semibold tracking-tight text-ink">
            GATE CSE Practice
          </h1>
          <p className="text-sm text-gray-500">
            Novel GATE-style MCQ sets grounded in topic references.
          </p>
        </div>

        <div className="bg-white border border-line rounded-xl p-6 shadow-sm space-y-5">
          <div className="flex border-b border-line -mx-6 px-6 gap-5">
            <button
              type="button"
              onClick={() => switchMode("login")}
              className={`pb-3 text-sm font-medium border-b-2 transition-colors ${
                mode === "login"
                  ? "border-accent text-accent"
                  : "border-transparent text-gray-500 hover:text-ink"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => switchMode("register")}
              className={`pb-3 text-sm font-medium border-b-2 transition-colors ${
                mode === "register"
                  ? "border-accent text-accent"
                  : "border-transparent text-gray-500 hover:text-ink"
              }`}
            >
              Create Account
            </button>
          </div>

          {error && (
            <div className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
              {error}
            </div>
          )}

          {notice && (
            <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-700">
              {notice}
            </div>
          )}

          <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
            <div className="space-y-1.5">
              <label
                htmlFor="auth-email"
                className="block text-sm font-medium text-gray-700"
              >
                Email
              </label>
              <input
                id="auth-email"
                type="email"
                required
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full rounded-lg border border-line px-3 py-2 text-sm text-ink placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-accent/30 focus:border-accent"
              />
            </div>

            {mode !== "reset" && (
              <div className="space-y-1.5">
                <label
                  htmlFor="auth-password"
                  className="block text-sm font-medium text-gray-700"
                >
                  Password
                </label>
                <input
                  id="auth-password"
                  type="password"
                  required
                  minLength={6}
                  autoComplete={
                    mode === "login" ? "current-password" : "new-password"
                  }
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full rounded-lg border border-line px-3 py-2 text-sm text-ink placeholder:text-gray-400 focus:outline-none focus:ring-2 focus:ring-accent/30 focus:border-accent"
                />
              </div>
            )}

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white hover:bg-accent-hover disabled:opacity-50 transition-colors"
            >
              {submitting
                ? "Please wait…"
                : mode === "login"
                  ? "Sign In"
                  : mode === "register"
                    ? "Create Account"
                    : "Send Reset Link"}
            </button>
          </form>

          <div className="text-center">
            {mode === "login" ? (
              <button
                type="button"
                onClick={() => switchMode("reset")}
                className="text-xs text-gray-500 hover:text-accent transition-colors"
              >
                Forgot password?
              </button>
            ) : mode === "reset" ? (
              <button
                type="button"
                onClick={() => switchMode("login")}
                className="text-xs text-gray-500 hover:text-accent transition-colors"
              >
                Back to sign in
              </button>
            ) : null}
          </div>
        </div>
      </div>
    </div>
  );
}
