import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";
import { apiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";

const schema = z.object({
  username: z.string().min(1, "Username is required"),
  password: z.string().min(1, "Password is required"),
});
type Values = z.infer<typeof schema>;

export default function LoginPage() {
  const { login } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({ resolver: zodResolver(schema) });

  const onSubmit = async (v: Values) => {
    setError(null);
    try {
      await login(v.username, v.password); // PublicOnly redirects once the user is set
    } catch (e) {
      setError(apiError(e));
    }
  };

  return (
    <div className="auth">
      <form className="panel" onSubmit={handleSubmit(onSubmit)} noValidate>
        <h1>Log in</h1>
        <label>
          Username
          <input autoComplete="username" autoFocus {...register("username")} />
          {errors.username && <span className="error">{errors.username.message}</span>}
        </label>
        <label>
          Password
          <input type="password" autoComplete="current-password" {...register("password")} />
          {errors.password && <span className="error">{errors.password.message}</span>}
        </label>
        {error && <p className="error">{error}</p>}
        <button className="btn" disabled={isSubmitting}>Log in</button>
        <p className="muted">No account? <Link to="/register">Register</Link></p>
      </form>
    </div>
  );
}