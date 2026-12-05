import { z } from "zod";

/** Shown under password fields. Mirrors the backend rule in backend/app/schemas/user.py. */
export const PASSWORD_HINT =
  "At least 8 characters, with one uppercase letter, one lowercase letter and one special character (e.g. ! @ # $ -).";

/** 8-128 characters, 1 uppercase, 1 lowercase, 1 special (not a letter, digit or whitespace). */
export const passwordSchema = z
  .string()
  .min(8, "At least 8 characters")
  .max(128, "At most 128 characters")
  .regex(/[A-Z]/, "Add an uppercase letter")
  .regex(/[a-z]/, "Add a lowercase letter")
  .regex(/[^A-Za-z0-9\s]/, "Add a special character (e.g. ! @ # $ -)");
