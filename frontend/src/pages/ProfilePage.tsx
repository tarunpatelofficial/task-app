import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { apiError } from "../api/client";
import { deleteUser, updateUser } from "../api/endpoints";
import { useAuth } from "../auth/AuthContext";
import { useUsers } from "../hooks/useTasks";
import { PASSWORD_HINT, passwordSchema } from "../validation";

const schema = z
  .object({
    email: z.string().email("Enter a valid email"),
    username: z
      .string()
      .min(3, "At least 3 characters")
      .max(50)
      .regex(/^[A-Za-z0-9_.-]+$/, "Letters, numbers, . _ - only"),
    // empty = keep the current password; otherwise it must satisfy the password rules
    password: z.string().superRefine((p, ctx) => {
      if (p === "") return;
      const result = passwordSchema.safeParse(p);
      if (!result.success) ctx.addIssue({ code: "custom", message: result.error.issues[0].message });
    }),
    // only shown (and only required) while a new password is being typed
    currentPassword: z.string(),
  })
  .superRefine((v, ctx) => {
    if (v.password !== "" && v.currentPassword === "") {
      ctx.addIssue({ code: "custom", path: ["currentPassword"], message: "Enter your current password to set a new one" });
    }
  });
type Values = z.infer<typeof schema>;

export default function ProfilePage() {
  const { user, setUser, login, logout } = useAuth();
  const { data: users = [] } = useUsers();
  const [saved, setSaved] = useState<string | null>(null);

  const { register, handleSubmit, reset, watch, formState: { errors } } = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { email: user?.email, username: user?.username, password: "", currentPassword: "" },
  });
  const typingNewPassword = watch("password") !== "";

  const save = useMutation({
    mutationFn: async (v: Values) => {
      const changingPassword = v.password !== "";
      const u = await updateUser(user!.id, {
        email: v.email,
        username: v.username,
        ...(changingPassword ? { password: v.password, current_password: v.currentPassword } : {}),
      });
      if (changingPassword) {
        // The server has just revoked every token issued before this change, including ours.
        // Sign in again with the new password so this session carries on without interruption.
        try {
          await login(u.username, v.password);
        } catch (e) {
          logout(); // the password did change, but we cannot continue the session: back to the login page
          throw e;
        }
      }
      return { u, changingPassword };
    },
    onSuccess: ({ u, changingPassword }) => {
      setUser(u);
      reset({ email: u.email, username: u.username, password: "", currentPassword: "" });
      setSaved(changingPassword ? "Saved. Your password was changed and your other sessions were signed out." : "Saved.");
    },
  });

  const remove = useMutation({ mutationFn: () => deleteUser(user!.id), onSuccess: logout });

  if (!user) return null;

  return (
    <>
      <h1>Account</h1>
      <form className="panel" onSubmit={handleSubmit((v) => { setSaved(null); save.mutate(v); })} noValidate>
        <label>
          Email
          <input type="email" {...register("email")} />
          {errors.email && <span className="error">{errors.email.message}</span>}
        </label>
        <label>
          Username
          <input {...register("username")} />
          {errors.username && <span className="error">{errors.username.message}</span>}
        </label>
        <label>
          New password <span className="muted">(leave blank to keep current)</span>
          <input type="password" autoComplete="new-password" {...register("password")} />
          <span className="hint">{PASSWORD_HINT}</span>
          {errors.password && <span className="error">{errors.password.message}</span>}
        </label>
        {typingNewPassword && (
          <label>
            Current password <span className="muted">(needed to set a new password)</span>
            <input type="password" autoComplete="current-password" {...register("currentPassword")} />
            {errors.currentPassword && <span className="error">{errors.currentPassword.message}</span>}
          </label>
        )}
        {save.error && <p className="error">{apiError(save.error)}</p>}
        {saved && <p className="ok">{saved}</p>}
        <button className="btn" disabled={save.isPending}>Save changes</button>
      </form>

      <section className="panel danger-zone">
        <h2>Delete account</h2>
        <p className="muted">Your tasks stay, but become “created by deleted user”; tasks assigned to you become unassigned.</p>
        {remove.error && <p className="error">{apiError(remove.error)}</p>}
        <button
          className="btn btn-danger"
          disabled={remove.isPending}
          onClick={() => window.confirm("Permanently delete your account?") && remove.mutate()}
        >
          Delete my account
        </button>
      </section>

      <section className="panel">
        <h2>Team ({users.length})</h2>
        <ul className="team">
          {users.map((u) => (
            <li key={u.id}>
              <strong>{u.username}</strong>{u.id === user.id && <span className="muted"> (you)</span>}
            </li>
          ))}
        </ul>
      </section>
    </>
  );
}