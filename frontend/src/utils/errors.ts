import axios from "axios";

const FIELD_LABELS: Record<string, string> = {
  username: "用户名",
  password: "密码",
  current_password: "当前密码",
  new_password: "新密码",
  confirm_password: "确认密码",
  display_name: "显示名",
  role: "角色",
  refresh_token: "刷新令牌",
  access_token: "访问令牌",
  session_id: "会话 ID",
  user_id: "用户 ID",
  data_source_id: "数据源 ID",
  workflow_name: "工作流名称",
  file: "文件",
};

const EXACT_TEXT_MAP = new Map<string, string>([
  ["Invalid credentials", "用户名或密码错误"],
  ["Not authenticated", "未登录或登录状态已失效"],
  ["Could not validate credentials", "登录凭证校验失败"],
  ["Database temporarily unavailable", "数据库暂时不可用"],
  ["Data source not found", "数据源不存在"],
  ["Task not found", "任务不存在"],
  ["Preview not found", "预览记录不存在"],
  ["Preview input file not found", "预览输入文件不存在"],
  ["Unsupported file type", "不支持的文件类型"],
  ["Unsupported preview file type", "不支持的预览文件类型"],
  ["Network Error", "网络连接失败，请检查前后端服务是否已启动"],
  ["Request failed with status code 401", "登录状态已失效，请重新登录"],
  ["Request failed with status code 403", "当前账号没有执行此操作的权限"],
  ["Request failed with status code 404", "请求的资源不存在"],
  ["Request failed with status code 422", "请求参数校验失败"],
  ["Request failed with status code 429", "请求过于频繁，请稍后再试"],
  ["Request failed with status code 500", "服务器内部错误，请稍后重试"],
  ["Redis is required for login, refresh, and logout in this environment", "当前环境要求 Redis 支持登录、令牌刷新和退出，请先确认 Redis 服务可用"],
  ["Invalid or expired refresh token", "刷新令牌无效或已过期"],
  ["Invalid token type", "令牌类型无效"],
  ["Refresh token has been revoked or is unknown", "刷新令牌已失效或不存在"],
  ["Auth session has expired or been revoked", "登录会话已过期或已失效"],
  ["Missing username in token", "令牌中缺少用户名"],
  ["Session not found", "会话不存在"],
  ["Cannot revoke another user's session", "不能撤销其他用户的会话"],
  ["Missing bearer token", "缺少登录令牌"],
  ["Token has been revoked", "登录令牌已失效"],
  ["Invalid or expired token", "登录令牌无效或已过期"],
  ["Invalid token subject", "登录令牌主体无效"],
  ["Admin role required", "需要管理员权限"],
  ["Username already exists", "用户名已存在"],
  ["Registration role must be operator or viewer", "注册角色仅支持操作员或观察者"],
  ["User not found", "用户不存在"],
  ["Role not found", "角色不存在"],
  ["Audit log not found", "审计日志不存在"],
  ["Planning agent failed", "规划智能体执行失败"],
]);

const REGEX_REPLACEMENTS: Array<[RegExp, string]> = [
  [/Account locked due to repeated failures\. Retry in (\d+)s\.?/g, "账号因连续登录失败已被锁定，请在 $1 秒后重试"],
  [/Rate limit exceeded\. Retry in (\d+)s\.?/g, "请求过于频繁，请在 $1 秒后重试"],
  [/Permission '([^']+)' required/g, "缺少权限：$1"],
  [/Unsupported preview file type: (.+)/g, "不支持的预览文件类型：$1"],
  [/Invalid messages_json: (.+)/g, "消息参数 messages_json 无效：$1"],
  [/Invalid conversation message: (.+)/g, "对话消息格式无效：$1"],
  [/Invalid assistant_plan_json: (.+)/g, "助手计划 assistant_plan_json 无效：$1"],
  [/Invalid YAML: (.+)/g, "YAML 格式无效：$1"],
  [/Invalid role: (.+)\. Must be admin, operator, or viewer\./g, "角色无效：$1。仅支持 admin、operator、viewer"],
  [/String should have at least (\d+) characters?/g, "长度不能少于 $1 个字符"],
  [/String should have at most (\d+) characters?/g, "长度不能超过 $1 个字符"],
  [/Field required/g, "该字段不能为空"],
  [/Input should be a valid string/g, "请输入有效的文本内容"],
  [/Input should be a valid integer/g, "请输入有效的整数"],
  [/Input should be a valid number/g, "请输入有效的数字"],
  [/Input should be a valid boolean/g, "请输入有效的布尔值"],
  [/Input should be a valid dictionary/g, "请输入有效的对象数据"],
  [/Value error, /g, ""],
];

function translateField(field: string): string {
  return FIELD_LABELS[field] || field;
}

function translateKnownText(text: string): string {
  if (!text) {
    return "请求失败，请稍后重试。";
  }

  const exact = EXACT_TEXT_MAP.get(text);
  if (exact) {
    return exact;
  }

  let translated = text;
  for (const [pattern, replacement] of REGEX_REPLACEMENTS) {
    translated = translated.replace(pattern, replacement);
  }

  if (translated.startsWith("Rate limit exceeded")) {
    return "请求过于频繁，请稍后再试。";
  }

  return translated;
}

function normalizeValidationMessage(item: Record<string, any>): string {
  const loc = Array.isArray(item.loc) ? item.loc : [];
  const fieldName = loc
    .filter((part) => typeof part === "string" && !["body", "query", "path", "header"].includes(part))
    .map((part) => translateField(String(part)))
    .join(" / ");

  const type = String(item.type || "");
  const ctx = item.ctx || {};
  let message = "";

  if (type === "string_too_short") {
    const minLength = ctx.min_length ?? ctx.limit_value ?? "";
    message = `长度不能少于 ${minLength} 个字符`;
  } else if (type === "string_too_long") {
    const maxLength = ctx.max_length ?? ctx.limit_value ?? "";
    message = `长度不能超过 ${maxLength} 个字符`;
  } else if (type === "missing") {
    message = "不能为空";
  } else {
    message = translateKnownText(String(item.msg || item.message || "参数不合法"));
  }

  return fieldName ? `${fieldName}${message.startsWith("长度") ? "" : "："}${message}` : message;
}

function stringifyDetail(detail: unknown): string | null {
  if (!detail) {
    return null;
  }

  if (typeof detail === "string") {
    return translateKnownText(detail);
  }

  if (Array.isArray(detail)) {
    const parts = detail
      .map((item) => {
        if (item && typeof item === "object") {
          return normalizeValidationMessage(item as Record<string, any>);
        }
        return translateKnownText(String(item));
      })
      .filter(Boolean);
    return parts.join("；");
  }

  if (typeof detail === "object") {
    const payload = detail as Record<string, unknown>;
    if (typeof payload.message === "string") {
      return translateKnownText(payload.message);
    }
    if (typeof payload.msg === "string") {
      return translateKnownText(payload.msg);
    }
    return translateKnownText(JSON.stringify(payload));
  }

  return translateKnownText(String(detail));
}

export function getErrorMessage(error: unknown): string {
  if (axios.isAxiosError(error)) {
    const detailMessage = stringifyDetail(error.response?.data?.detail);
    if (detailMessage) {
      return detailMessage;
    }

    if (typeof error.response?.data?.message === "string") {
      return translateKnownText(error.response.data.message);
    }

    if (typeof error.message === "string" && error.message.length > 0) {
      return translateKnownText(error.message);
    }
  }

  if (error instanceof Error) {
    return translateKnownText(error.message);
  }

  return "请求失败，请稍后重试。";
}
