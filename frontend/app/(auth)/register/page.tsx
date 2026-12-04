"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Loader2 } from "lucide-react";
import { toast } from "sonner";

import { FormAlert } from "@/components/common/form-alert";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { ApiError } from "@/lib/api/client";
import { useAuth } from "@/lib/auth";
import { registerSchema, type RegisterValues } from "@/lib/validation";

export default function RegisterPage() {
  const { register: signUp } = useAuth();
  const router = useRouter();
  const [formError, setFormError] = React.useState<string | null>(null);
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<RegisterValues>({ resolver: zodResolver(registerSchema) });

  const onSubmit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await signUp(values.email, values.password, values.full_name);
      toast.success("Account created");
      router.replace("/onboarding");
    } catch (err) {
      if (err instanceof ApiError && err.code === "email_taken") {
        setError("email", { message: "An account with this email already exists. Sign in instead." });
        return;
      }
      if (err instanceof ApiError) {
        const fields = err.fieldErrors();
        for (const [k, msg] of Object.entries(fields)) {
          if (k === "email" || k === "password" || k === "full_name") setError(k, { message: msg });
        }
        if (Object.keys(fields).length) return;
      }
      setFormError(err instanceof Error ? err.message : "Couldn't create your account.");
    }
  });

  return (
    <div className="grid gap-8">
      <div className="space-y-2">
        <h1 className="text-4xl font-semibold">Create your account</h1>
        <p className="text-muted-foreground">Takes a minute. Your resume and data stay private to you.</p>
      </div>
      <form onSubmit={onSubmit} noValidate className="grid gap-5">
        <FormAlert message={formError} />
        <Field id="full_name" label="Full name" error={errors.full_name?.message}>
          <Input autoComplete="name" {...register("full_name")} />
        </Field>
        <Field id="email" label="Email" error={errors.email?.message}>
          <Input type="email" autoComplete="email" {...register("email")} />
        </Field>
        <Field
          id="password"
          label="Password"
          hint="At least 10 characters, with a letter and a number."
          error={errors.password?.message}
        >
          <Input type="password" autoComplete="new-password" {...register("password")} />
        </Field>
        <Button type="submit" size="lg" disabled={isSubmitting}>
          {isSubmitting && <Loader2 className="animate-spin" aria-hidden />}
          Create account
        </Button>
      </form>
      <p className="text-sm text-muted-foreground">
        Already have an account?{" "}
        <Link href="/login" className="font-medium text-primary underline-offset-4 hover:underline">
          Sign in
        </Link>
      </p>
    </div>
  );
}
