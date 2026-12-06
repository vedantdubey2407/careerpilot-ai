import {
  BarChart3,
  Brain,
  BriefcaseBusiness,
  ClipboardList,
  FileText,
  Gauge,
  LayoutDashboard,
  MessagesSquare,
  Mic,
  PenLine,
  Route,
  Settings,
  Sparkles,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  /** Build phase that delivers this page. `live` pages are backed by working endpoints today. */
  live: boolean;
  phase?: number;
  description: string;
}

export const NAV: NavItem[] = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard, live: true, description: "Your plan and progress." },
  {
    href: "/resume",
    label: "Resume",
    icon: FileText,
    live: true,
    description: "Upload a PDF or DOCX, check what was extracted, and get a scored, explained resume review.",
  },
  {
    href: "/jobs",
    label: "Job search",
    icon: BriefcaseBusiness,
    live: true,
    description:
      "Search real postings from Adzuna, Remotive, Arbeitnow, Greenhouse and Lever with keyword and semantic search.",
  },
  {
    href: "/recommendations",
    label: "Matches",
    icon: Gauge,
    live: true,
    description: "Ranked jobs with a full score breakdown: skills, experience, semantic fit, location and preferences.",
  },
  {
    href: "/assistant",
    label: "Assistant",
    icon: MessagesSquare,
    live: true,
    description: "Ask career questions. Answers cite your resume and saved jobs, and say so when they can't.",
  },
  {
    href: "/skills",
    label: "Skill gaps",
    icon: Sparkles,
    live: true,
    description: "See which required skills your resume shows, which it doesn't mention, and which to learn first.",
  },
  {
    href: "/roadmap",
    label: "Roadmap",
    icon: Route,
    live: true,
    description: "A learning plan with milestones and projects you can edit and tick off.",
  },
  {
    href: "/interviews",
    label: "Mock interviews",
    icon: Mic,
    live: true,
    description: "Practise one question at a time and get rubric-based feedback on each answer.",
  },
  {
    href: "/applications",
    label: "Applications",
    icon: ClipboardList,
    live: true,
    description: "Track every application from saved to offer on a board, with notes and follow-up reminders.",
  },
  {
    href: "/documents",
    label: "Documents",
    icon: PenLine,
    live: true,
    description: "Cover letters, outreach and follow-ups written from your resume and checked for invented facts.",
  },
  {
    href: "/analytics",
    label: "Analytics",
    icon: BarChart3,
    live: false,
    phase: 10,
    description: "Charts built from your own activity: applications over time, conversion and skill progress.",
  },
  {
    href: "/memory",
    label: "Memory",
    icon: Brain,
    live: true,
    description: "Review, correct or delete what CareerPilot remembers about your goals and preferences.",
  },
  { href: "/settings", label: "Settings", icon: Settings, live: true, description: "Profile and job preferences." },
];
