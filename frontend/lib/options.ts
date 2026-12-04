import type { EmploymentType, ExperienceLevel, WorkMode } from "@/types/api";

export const WORK_MODES: { value: WorkMode; label: string }[] = [
  { value: "remote", label: "Remote" },
  { value: "hybrid", label: "Hybrid" },
  { value: "onsite", label: "On-site" },
];

export const EMPLOYMENT_TYPES: { value: EmploymentType; label: string }[] = [
  { value: "internship", label: "Internship" },
  { value: "full_time", label: "Full-time" },
  { value: "part_time", label: "Part-time" },
  { value: "contract", label: "Contract" },
];

export const EXPERIENCE_LEVELS: { value: ExperienceLevel; label: string }[] = [
  { value: "internship", label: "Student / intern" },
  { value: "entry", label: "Entry level (0–2 yrs)" },
  { value: "mid", label: "Mid level (2–5 yrs)" },
  { value: "senior", label: "Senior (5+ yrs)" },
];

export const ROLE_SUGGESTIONS = [
  "Backend Developer",
  "AI/ML Engineer",
  "Full Stack Developer",
  "Data Scientist",
  "Frontend Developer",
  "DevOps Engineer",
];

export const LOCATION_SUGGESTIONS = ["Bengaluru", "Remote (India)", "Hyderabad", "Pune", "Chennai", "Delhi NCR"];
