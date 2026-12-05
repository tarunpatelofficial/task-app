import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { Link } from "react-router-dom";
import { z } from "zod";
import { apiError } from "../api/client";
import { useAuth } from "../auth/AuthContext";
import { PASSWORD_HINT, passwordSchema } from "../validation";

const schema = z
  .object({
    email: z.string().email("Enter a valid email"),
    username: z
      .string()
      .min(3, "At least 3 characters")
      .max(50)
      .regex(/^[A-Za-z0-9_.-]+$/, "Letters, numbers, . _ - only"),
    password: passwordSchema,
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ["confirm"], message: "Passwords do not match" });
type Values = z.infer<typeof schema>;

export default function RegisterPage() {
  const { register: signUp } = useAuth();
  const [error, setError] = useState<string | null>(null);
  const { register, handleSubmit, formState: { errors, isSubmitting } } = useForm<Values>({ resolver: zodResolver(schema) });

  const onSubmit = async (v: Values) => {
    setError(null);
    try {
      await signUp({ email: v.email, username: v.username, password: v.password });
    } catch (e) {
      setError(apiError(e));
    }
  };

  return (
    <div className="auth">
      <form className="panel" onSubmit={handleSubmit(onSubmit)} noValidate>
        <h1>Create account</h1>
        <label>
          Email
          <input type="email" autoComplete="email" autoFocus {...register("email")} />
          {errors.email && <span className="error">{errors.email.message}</span>}
        </label>
        <label>
          Username
          <input autoComplete="username" {...register("username")} />
          {errors.username && <span className="error">{errors.username.message}</span>}
        </label>
        <label>
          Password
          <input type="password" autoComplete="new-password" {...register("password")} />
          <span className="hint">{PASSWORD_HINT}</span>
          {errors.password && <span className="error">{errors.password.message}</span>}
        </label>
        <label>
          Confirm password
          <input type="password" autoComplete="new-password" {...register("confirm")} />
          {errors.confirm && <span className="error">{errors.confirm.message}</span>}
        </label>
        {error && <p className="error">{error}</p>}
        <button className="btn" disabled={isSubmitting}>Register</button>
        <p className="muted">Already registered? <Link to="/login">Log in</Link></p>
      </form>
    </div>
  );
}
