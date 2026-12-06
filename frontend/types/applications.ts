export type AppStatus =
  "saved" | "interested" | "applied" | "assessment" | "interview" | "offer" | "rejected" | "withdrawn";

export interface StatusChange {
  status: AppStatus;
  at: string;
  by: "you" | "matches" | string;
  note?: string;
}

export interface Application {
  id: string;
  job_id: string | null;
  company: string;
  role: string;
  job_url: string | null;
  status: AppStatus;
  applied_at: string | null;
  interview_at: string | null;
  followup_at: string | null;
  followup_due: boolean;
  recruiter_name: string | null;
  recruiter_email: string | null;
  notes: string | null;
  outcome: string | null;
  status_history: StatusChange[];
  created_at: string;
  updated_at: string;
  job: { id: string; location: string | null; is_active: boolean; is_demo: boolean; source: string } | null;
}

export interface ApplicationList {
  items: Application[];
  counts: Record<AppStatus, number>;
  total: number;
}

export type ApplicationInput = Partial<
  Pick<
    Application,
    | "company"
    | "role"
    | "job_url"
    | "status"
    | "applied_at"
    | "interview_at"
    | "followup_at"
    | "recruiter_name"
    | "recruiter_email"
    | "notes"
    | "outcome"
  >
> & { job_id?: string; note?: string };
