// Mirrors backend/app/schemas/memory.py
export interface Memory {
  id: string;
  category: string;
  key: string;
  value: string;
  items: string[];
  evidence: string | null;
  source_type: "chat" | "user_edit" | string;
  source_ref: string | null;
  confidence: number;
  valid_from: string;
  valid_until: string | null;
  is_active: boolean;
  user_edited: boolean;
}

export interface MemoryList {
  items: Memory[];
  consent: boolean;
  categories: Record<string, string[]>;
}
