const CLEANING_PREFERENCES_STORAGE_KEY = "dataagent.frontend.cleaning-preferences";

export interface CleaningPreferences {
  workflowName: string;
  outputFormat: string;
  sanitizerStrategy: string;
}

export const DEFAULT_CLEANING_PREFERENCES: CleaningPreferences = {
  workflowName: "default_clean_flow",
  outputFormat: "parquet",
  sanitizerStrategy: "none",
};

export const CLEANING_OUTPUT_FORMAT_OPTIONS = [
  { label: "Parquet", value: "parquet" },
  { label: "CSV", value: "csv" },
  { label: "Excel (.xlsx)", value: "xlsx" },
  { label: "JSON", value: "json" },
  { label: "Markdown (RAG 推荐)", value: "md" },
  { label: "文本 (逐行)", value: "txt" },
];

export const CLEANING_SANITIZER_OPTIONS = [
  { label: "不脱敏 (保留原始值)", value: "none" },
  { label: "保留后4位 (****1234)", value: "last4" },
  { label: "哈希化 (SHA256)", value: "hash" },
  { label: "令牌化 (可逆)", value: "tokenize" },
  { label: "完全替换 [REDACTED]", value: "redact" },
];

const workflowNames = new Set(["default_clean_flow", "ocr_clean_flow"]);
const outputFormats = new Set(CLEANING_OUTPUT_FORMAT_OPTIONS.map((item) => item.value));
const sanitizerStrategies = new Set(CLEANING_SANITIZER_OPTIONS.map((item) => item.value));

function normalizePreferences(value: Partial<CleaningPreferences> | null | undefined): CleaningPreferences {
  return {
    workflowName: workflowNames.has(String(value?.workflowName))
      ? String(value?.workflowName)
      : DEFAULT_CLEANING_PREFERENCES.workflowName,
    outputFormat: outputFormats.has(String(value?.outputFormat))
      ? String(value?.outputFormat)
      : DEFAULT_CLEANING_PREFERENCES.outputFormat,
    sanitizerStrategy: sanitizerStrategies.has(String(value?.sanitizerStrategy))
      ? String(value?.sanitizerStrategy)
      : DEFAULT_CLEANING_PREFERENCES.sanitizerStrategy,
  };
}

export function readCleaningPreferences(): CleaningPreferences {
  if (typeof window === "undefined") {
    return DEFAULT_CLEANING_PREFERENCES;
  }

  try {
    const raw = window.localStorage.getItem(CLEANING_PREFERENCES_STORAGE_KEY);
    return normalizePreferences(raw ? (JSON.parse(raw) as Partial<CleaningPreferences>) : undefined);
  } catch {
    return DEFAULT_CLEANING_PREFERENCES;
  }
}

export function saveCleaningPreferences(value: CleaningPreferences): CleaningPreferences {
  const normalized = normalizePreferences(value);
  if (typeof window !== "undefined") {
    window.localStorage.setItem(CLEANING_PREFERENCES_STORAGE_KEY, JSON.stringify(normalized));
  }
  return normalized;
}
