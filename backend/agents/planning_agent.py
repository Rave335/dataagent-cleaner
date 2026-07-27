"""Conversational planning agent for data-cleaning requirements."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pandas as pd

from backend.agents.base import AgentContext, BaseAgent
from backend.common.tracing import trace_llm_call
from backend.knowledge.graph_rag import GraphRAG
from backend.knowledge.memory import MemoryBlackboard


class PlanningAgent(BaseAgent):
    name = "planning_agent"

    def __init__(
        self,
        graph_rag: GraphRAG | None = None,
        memory: MemoryBlackboard | None = None,
        prompt_path: str | Path = "config/prompts/planning_prompt.txt",
        enable_remote_rag: bool | None = None,
    ) -> None:
        super().__init__(memory=memory)
        self.graph_rag = graph_rag or GraphRAG()
        self.prompt_path = Path(prompt_path)
        self.enable_remote_rag = (
            enable_remote_rag
            if enable_remote_rag is not None
            else os.getenv("ENABLE_REMOTE_RAG", "false").lower() == "true"
        )

    async def execute(self, payload: dict[str, Any], context: AgentContext) -> dict[str, Any]:
        user_goal = str(payload.get("user_goal") or "").strip()
        if not user_goal:
            raise ValueError("PlanningAgent requires a non-empty user_goal.")

        messages = self._normalize_messages(payload.get("messages"))
        workflow_name = str(payload.get("workflow_name") or "default_clean_flow").strip() or "default_clean_flow"
        file_name = self._optional_text(payload.get("file_name"))
        file_type = self._optional_text(payload.get("file_type"))
        source_type = self._infer_source_type(file_type=file_type, file_name=file_name)
        requested_output_format = self._optional_text(payload.get("output_format"))
        output_format = self._infer_output_format(requested_output_format, user_goal=user_goal, file_type=file_type)
        sanitizer_strategy = self._optional_text(payload.get("sanitizer_strategy")) or "none"
        columns = self._normalize_columns(payload.get("columns"))
        sample_rows = self._normalize_sample_rows(payload.get("sample_rows"))
        row_count = self._normalize_row_count(payload.get("row_count"))
        dataframe = pd.DataFrame(sample_rows) if sample_rows else pd.DataFrame(columns=columns)
        rag_context = self._retrieve_knowledge_context(
            user_goal=user_goal,
            owner_user_id=context.owner_user_id,
        )

        prompt = self._build_prompt(
            user_goal=user_goal,
            workflow_name=workflow_name,
            file_name=file_name,
            file_type=file_type,
            output_format=output_format,
            source_type=source_type,
            columns=columns,
            sample_rows=sample_rows,
            row_count=row_count,
            messages=messages,
            rag_context=rag_context,
            dataframe=dataframe,
        )
        llm_response = await self._call_llm(prompt)
        parsed = self._parse_llm_response(llm_response)

        plan = self._merge_plan(
            parsed_plan=parsed.get("plan") if isinstance(parsed, dict) else None,
            user_goal=user_goal,
            workflow_name=workflow_name,
            requested_output_format=requested_output_format,
            output_format=output_format,
            sanitizer_strategy=sanitizer_strategy,
            source_type=source_type,
            columns=columns,
            sample_rows=sample_rows,
            row_count=row_count,
            dataframe=dataframe,
        )

        assistant_message = self._normalize_assistant_message(parsed, plan, file_name=file_name, row_count=row_count)

        if self.memory is not None:
            await self.memory.set_json(
                "planning",
                context.task_id,
                {
                    "user_goal": user_goal,
                    "messages": messages,
                    "plan": plan,
                    "raw_response": parsed,
                },
            )

        return {
            "assistant_message": assistant_message,
            "plan": plan,
            "knowledge_context": rag_context,
            "raw_response": parsed,
        }

    @staticmethod
    def _optional_text(value: Any) -> str | None:
        text = str(value).strip() if value is not None else ""
        return text or None

    @staticmethod
    def _normalize_messages(value: Any) -> list[dict[str, str]]:
        messages: list[dict[str, str]] = []
        if not isinstance(value, list):
            return messages
        for item in value:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "user").strip().lower()
            content = str(item.get("content") or "").strip()
            if not content:
                continue
            messages.append({"role": role, "content": content})
        return messages

    @staticmethod
    def _normalize_columns(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()]

    @staticmethod
    def _normalize_sample_rows(value: Any) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        if not isinstance(value, list):
            return rows
        for item in value:
            if isinstance(item, dict):
                rows.append(item)
        return rows

    @staticmethod
    def _normalize_row_count(value: Any) -> int | None:
        if value is None:
            return None
        try:
            normalized = int(value)
        except (TypeError, ValueError):
            return None
        return normalized if normalized >= 0 else None

    @staticmethod
    def _infer_source_type(file_type: str | None, file_name: str | None) -> str | None:
        normalized = (file_type or "").lower().strip()
        if normalized in {"csv", "tsv", "xlsx", "xls", "excel", "parquet", "json"}:
            return normalized
        if file_name and "." in file_name:
            return file_name.rsplit(".", 1)[-1].lower().strip()
        return None

    @staticmethod
    def _infer_output_format(requested_output_format: Any, user_goal: str, file_type: str | None) -> str:
        normalized = str(requested_output_format or "").strip().lower()
        aliases = {"excel": "xlsx", "xls": "xlsx", "csv": "csv", "json": "json", "parquet": "parquet", "xlsx": "xlsx", "txt": "txt"}
        if normalized in aliases:
            return aliases[normalized]

        goal = user_goal.lower()
        keyword_map = {
            "csv": ("csv", "逗号分隔", "文本导出"),
            "json": ("json", "接口返回"),
            "xlsx": ("excel", "xlsx", "表格"),
            "parquet": ("parquet", "列式存储", "大数据"),
            "txt": ("txt", "纯文本", "文本文件"),
        }
        for output_format, keywords in keyword_map.items():
            if any(keyword in goal for keyword in keywords):
                return output_format

        if file_type and file_type.lower() in {"csv", "json", "parquet"}:
            return file_type.lower()
        if file_type and file_type.lower() in {"xls", "xlsx", "excel"}:
            return "xlsx"
        return "parquet"

    def _retrieve_knowledge_context(
        self,
        user_goal: str,
        owner_user_id: str | None,
    ) -> str | None:
        if not self.enable_remote_rag or not owner_user_id:
            return None
        try:
            context = self.graph_rag.build_prompt_context(
                query=user_goal,
                owner_user_id=owner_user_id,
                limit=4,
                max_chars=1800,
            )
        except Exception as exc:
            self.logger.warning("Planning knowledge retrieval failed: %s", exc)
            return None
        return context or None

    def _build_prompt(
        self,
        *,
        user_goal: str,
        workflow_name: str,
        file_name: str | None,
        file_type: str | None,
        output_format: str,
        source_type: str | None,
        columns: list[str],
        sample_rows: list[dict[str, Any]],
        row_count: int | None,
        messages: list[dict[str, str]],
        rag_context: str | None,
        dataframe: pd.DataFrame,
    ) -> str:
        template = self._load_prompt_template()
        sample = sample_rows or dataframe.head(20).to_dict(orient="records")
        return template.format(
            user_goal=user_goal,
            workflow_name=workflow_name,
            file_name=file_name or "",
            file_type=file_type or "",
            output_format=output_format,
            source_type=source_type or "",
            columns=json.dumps(columns, ensure_ascii=False),
            sample=json.dumps(sample, ensure_ascii=False),
            row_count=row_count if row_count is not None else "",
            messages=json.dumps(messages, ensure_ascii=False),
            rag_context=rag_context or "",
        )

    def _load_prompt_template(self) -> str:
        if self.prompt_path.exists():
            return self.prompt_path.read_text(encoding="utf-8")
        return (
            "???????????????????????????????????\n"
            "???????????? JSON????????????\n\n"
            "?????\n{user_goal}\n\n"
            "????\n{workflow_name}\n\n"
            "????\n{file_name}\n"
            "?????\n{file_type}\n"
            "???????\n{output_format}\n"
            "??????\n{source_type}\n"
            "???\n{columns}\n"
            "?????\n{row_count}\n"
            "?????\n{messages}\n\n"
            "???????\n{rag_context}\n\n"
            "?????\n{sample}\n\n"
            "?????\n"
            "1. ????? JSON????????????\n"
            "2. assistant_message ????????????????????????????????\n"
            "3. plan ????????????????????????\n"
            "4. follow_up_questions ??? 3 ????\n"
            "5. risk_level ??? low?medium ? high?\n"
            "6. enable_semantic_repair ? requires_confirmation ???????\n"
        )

    @trace_llm_call(name="planning_agent.llm_call", metadata={"agent": "planning_agent"})
    async def _call_llm(self, prompt: str) -> str:
        api_key = os.getenv("DEEPSEEK_API_KEY", "")
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        model = os.getenv("DEEPSEEK_MODEL", "deepseek-v4-flash")

        if not api_key or api_key == "sk-":
            return self._fallback_response(prompt)

        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        try:
            response = await client.chat.completions.create(
                model=model,
                temperature=0.2,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": "You produce JSON only."},
                    {"role": "user", "content": prompt},
                ],
            )
        except Exception as exc:
            self.logger.warning("DeepSeek call failed, falling back to local planning response: %s", exc)
            return self._fallback_response(prompt)
        return response.choices[0].message.content or "{}"

    @staticmethod
    def _fallback_response(prompt: str) -> str:
        del prompt
        return json.dumps(
            {
                "assistant_message": "我已经根据你的需求生成了一个初始清洗方案。请确认输出格式、去重规则和语义修复是否需要启用。",
                "plan": {
                    "workflow_name": "default_clean_flow",
                    "output_format": "parquet",
                    "source_type": None,
                    "target_columns": [],
                    "cleaning_goals": ["完成基础画像、空值识别、格式统一和质量评估"],
                    "quality_checks": ["完整性", "一致性", "准确性"],
                    "rule_suggestions": [],
                    "follow_up_questions": ["是否需要指定最终输出格式？"],
                    "execution_notes": ["回退模式下未调用外部模型。"],
                    "sample_observations": [],
                    "risk_level": "medium",
                    "enable_semantic_repair": False,
                    "requires_confirmation": True,
                    "conversation_summary": "fallback",
                },
            },
            ensure_ascii=False,
        )

    @staticmethod
    def _parse_llm_response(response: str) -> dict[str, Any]:
        try:
            payload = json.loads(response)
        except json.JSONDecodeError:
            return {
                "assistant_message": response.strip() or "模型返回了非 JSON 内容。",
                "plan": {},
            }
        if isinstance(payload, dict):
            return payload
        if isinstance(payload, list):
            return {"assistant_message": "模型返回了列表结构。", "plan": {"rule_suggestions": payload}}
        return {"assistant_message": str(payload), "plan": {}}

    def _merge_plan(
        self,
        *,
        parsed_plan: Any,
        user_goal: str,
        workflow_name: str,
        requested_output_format: str | None,
        output_format: str,
        sanitizer_strategy: str | None,
        source_type: str | None,
        columns: list[str],
        sample_rows: list[dict[str, Any]],
        row_count: int | None,
        dataframe: pd.DataFrame,
    ) -> dict[str, Any]:
        plan = self._build_local_plan(
            user_goal=user_goal,
            workflow_name=workflow_name,
            output_format=output_format,
            source_type=source_type,
            columns=columns,
            sample_rows=sample_rows,
            row_count=row_count,
            dataframe=dataframe,
        )

        if isinstance(parsed_plan, dict):
            for key, value in parsed_plan.items():
                if key in plan and value not in (None, "", [], {}):
                    plan[key] = value

        plan["workflow_name"] = str(plan.get("workflow_name") or workflow_name).strip() or workflow_name
        output_source = requested_output_format or plan.get("output_format")
        plan["output_format"] = self._infer_output_format(output_source, user_goal=user_goal, file_type=source_type)
        plan["source_type"] = plan.get("source_type") or source_type
        plan["target_columns"] = self._normalize_list(plan.get("target_columns")) or columns
        plan["cleaning_goals"] = self._normalize_list(plan.get("cleaning_goals"))
        plan["quality_checks"] = self._normalize_list(plan.get("quality_checks"))
        plan["follow_up_questions"] = self._normalize_list(plan.get("follow_up_questions"))
        plan["execution_notes"] = self._normalize_list(plan.get("execution_notes"))
        plan["sample_observations"] = self._normalize_list(plan.get("sample_observations"))
        plan["rule_suggestions"] = self._normalize_rule_suggestions(plan.get("rule_suggestions"))
        plan["sanitizer_strategy"] = sanitizer_strategy or plan.get("sanitizer_strategy") or "none"
        plan["risk_level"] = str(plan.get("risk_level") or "medium")
        plan["enable_semantic_repair"] = bool(plan.get("enable_semantic_repair"))
        plan["requires_confirmation"] = bool(plan.get("requires_confirmation", True))
        plan["conversation_summary"] = plan.get("conversation_summary") or user_goal
        return plan

    def _build_local_plan(
        self,
        *,
        user_goal: str,
        workflow_name: str,
        output_format: str,
        source_type: str | None,
        columns: list[str],
        sample_rows: list[dict[str, Any]],
        row_count: int | None,
        dataframe: pd.DataFrame,
    ) -> dict[str, Any]:
        observations = self._build_sample_observations(dataframe=dataframe, declared_columns=columns)
        semantic_enabled = self._should_enable_semantic(user_goal=user_goal, columns=columns, dataframe=dataframe)
        return {
            "workflow_name": workflow_name,
            "output_format": output_format,
            "source_type": source_type,
            "target_columns": columns,
            "cleaning_goals": self._build_cleaning_goals(user_goal=user_goal, columns=columns, observations=observations),
            "quality_checks": self._build_quality_checks(user_goal=user_goal, columns=columns),
            "rule_suggestions": self._build_rule_suggestions(user_goal=user_goal, columns=columns, observations=observations),
            "follow_up_questions": self._build_follow_up_questions(
                file_name=None,
                columns=columns,
                user_goal=user_goal,
                semantic_enabled=semantic_enabled,
            ),
            "execution_notes": self._build_execution_notes(
                workflow_name=workflow_name,
                output_format=output_format,
                source_type=source_type,
                semantic_enabled=semantic_enabled,
                row_count=row_count,
            ),
            "sample_observations": observations,
            "risk_level": self._infer_risk_level(user_goal=user_goal, row_count=row_count, observations=observations),
            "enable_semantic_repair": semantic_enabled,
            "requires_confirmation": True,
            "conversation_summary": self._build_conversation_summary(user_goal=user_goal, messages=[]),
        }

    @staticmethod
    def _normalize_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        result: list[str] = []
        for item in value:
            text = str(item).strip()
            if text:
                result.append(text)
        return result

    @staticmethod
    def _normalize_rule_suggestions(value: Any) -> list[dict[str, Any]]:
        if not isinstance(value, list):
            return []
        result: list[dict[str, Any]] = []
        for item in value:
            if isinstance(item, dict):
                result.append(item)
        return result

    @staticmethod
    def _should_enable_semantic(user_goal: str, columns: list[str], dataframe: pd.DataFrame) -> bool:
        goal = user_goal.lower()
        semantic_keywords = ("语义", "文本归一", "名称匹配", "地址", "自然语言", "映射", "实体")
        if any(keyword in goal for keyword in semantic_keywords):
            return True

        text_columns = [column for column in columns if any(token in column.lower() for token in ("name", "addr", "desc", "remark", "comment", "title"))]
        if len(text_columns) >= 2:
            return True

        if not dataframe.empty:
            object_columns = dataframe.select_dtypes(include=["object"]).columns.tolist()
            return len(object_columns) >= 3
        return False

    @staticmethod
    def _build_sample_observations(dataframe: pd.DataFrame, declared_columns: list[str]) -> list[str]:
        observations: list[str] = []
        if dataframe.empty:
            if declared_columns:
                observations.append(f"已拿到字段定义，共 {len(declared_columns)} 列，但暂未上传样本行。")
            return observations

        observations.append(f"当前规划基于 {len(dataframe)} 行样本、{len(dataframe.columns)} 个字段。")
        null_hotspots: list[str] = []
        for column in dataframe.columns:
            null_count = int(dataframe[column].isna().sum())
            if null_count > 0:
                null_hotspots.append(f"{column}({null_count})")
        if null_hotspots:
            observations.append(f"样本存在缺失值，重点字段：{', '.join(null_hotspots[:5])}。")

        whitespace_columns: list[str] = []
        for column in dataframe.select_dtypes(include=["object"]).columns:
            series = dataframe[column].dropna().astype(str)
            if not series.empty and series.str.contains(r"^\s+|\s+$", regex=True).any():
                whitespace_columns.append(column)
        if whitespace_columns:
            observations.append(f"存在前后空白字符风险，建议标准化字段：{', '.join(whitespace_columns[:5])}。")

        duplicate_rows = int(dataframe.duplicated().sum())
        if duplicate_rows > 0:
            observations.append(f"样本中发现 {duplicate_rows} 行完全重复记录，建议加入去重策略。")

        possible_date_columns = [column for column in dataframe.columns if any(token in column.lower() for token in ("date", "time", "日期", "时间"))]
        if possible_date_columns:
            observations.append(f"检测到日期时间字段：{', '.join(possible_date_columns[:5])}，建议统一格式。")

        return observations

    @staticmethod
    def _build_cleaning_goals(user_goal: str, columns: list[str], observations: list[str]) -> list[str]:
        goals: list[str] = []
        lowered_goal = user_goal.lower()
        keyword_goals = [
            (("去重", "重复", "dedup"), "按业务主键或高置信组合键执行去重。"),
            (("空值", "缺失", "null", "missing"), "识别缺失值并按字段规则填补或标记。"),
            (("格式", "标准化", "normalize", "统一"), "统一字段格式、大小写、空白字符和编码。"),
            (("日期", "时间", "date", "time"), "标准化日期时间字段输出格式。"),
            (("手机号", "电话", "mobile", "phone"), "清洗联系方式字段，移除噪声字符并校验长度。"),
            (("邮箱", "email", "mail"), "校验邮箱格式并统一大小写。"),
            (("地址", "地名", "addr", "city"), "做地址或地名语义标准化。"),
        ]
        for keywords, goal in keyword_goals:
            if any(keyword in lowered_goal for keyword in keywords):
                goals.append(goal)

        if not goals:
            goals.append("完成基础画像、空值识别、格式清理和质量评分。")

        if any("缺失值" in observation for observation in observations):
            goals.append("对缺失字段配置显式补齐策略，避免直接写空。")

        if columns and any(any(token in column.lower() for token in ("id", "code", "编号")) for column in columns):
            goals.append("优先保护主键类字段，避免在清洗中破坏唯一性。")

        return list(dict.fromkeys(goals))

    @staticmethod
    def _build_quality_checks(user_goal: str, columns: list[str]) -> list[str]:
        checks = [
            "完整性：必填字段缺失率低于阈值。",
            "一致性：枚举值、日期格式和编码统一。",
            "准确性：高风险字段通过规则或语义校验。",
        ]
        if columns and any(any(token in column.lower() for token in ("id", "code", "uuid")) for column in columns):
            checks.append("唯一性：主键类字段不产生重复值。")
        if any(keyword in user_goal.lower() for keyword in ("导出", "交付", "报表", "report")):
            checks.append("可交付性：输出字段顺序和格式满足下游消费方。")
        return checks

    @staticmethod
    def _build_rule_suggestions(user_goal: str, columns: list[str], observations: list[str]) -> list[dict[str, Any]]:
        suggestions: list[dict[str, Any]] = []
        lowered_goal = user_goal.lower()

        if any("重复记录" in observation for observation in observations) or any(keyword in lowered_goal for keyword in ("去重", "重复", "dedup")):
            suggestions.append(
                {
                    "rule_name": "deduplicate_records",
                    "rule_type": "deduplicate",
                    "reason": "样本存在重复风险，建议按业务主键或复合键去重。",
                    "target_columns": [column for column in columns if any(token in column.lower() for token in ("id", "code", "编号"))][:3],
                }
            )

        if any("缺失值" in observation for observation in observations) or any(keyword in lowered_goal for keyword in ("空值", "缺失", "null", "missing")):
            suggestions.append(
                {
                    "rule_name": "fill_missing_values",
                    "rule_type": "fillna",
                    "reason": "存在缺失值风险，建议按字段类型和业务语义配置补齐策略。",
                    "target_columns": columns[:5],
                }
            )

        if any(keyword in lowered_goal for keyword in ("日期", "时间", "date", "time")):
            suggestions.append(
                {
                    "rule_name": "normalize_datetime",
                    "rule_type": "datetime_format",
                    "reason": "日期时间字段需要统一输出格式，方便下游消费。",
                    "target_columns": [column for column in columns if any(token in column.lower() for token in ("date", "time", "日期", "时间"))][:5],
                }
            )

        if any(keyword in lowered_goal for keyword in ("手机号", "电话", "mobile", "phone")):
            suggestions.append(
                {
                    "rule_name": "normalize_phone",
                    "rule_type": "regex_replace",
                    "reason": "联系方式字段通常存在空格、横杠或区号噪声，建议统一清洗。",
                    "target_columns": [column for column in columns if any(token in column.lower() for token in ("phone", "mobile", "tel", "电话"))][:5],
                }
            )

        return suggestions

    @staticmethod
    def _infer_risk_level(user_goal: str, row_count: int | None, observations: list[str]) -> str:
        lowered_goal = user_goal.lower()
        sensitive_keywords = ("财务", "金额", "付款", "医疗", "证件", "身份", "手机号", "客户主数据")
        if any(keyword in lowered_goal for keyword in sensitive_keywords):
            return "high"
        if row_count is not None and row_count >= 1_000_000:
            return "high"
        if any("重复风险" in item or "缺失值" in item for item in observations):
            return "medium"
        return "low"

    @staticmethod
    def _build_follow_up_questions(
        file_name: str | None,
        columns: list[str],
        user_goal: str,
        semantic_enabled: bool,
    ) -> list[str]:
        questions: list[str] = []
        if not file_name:
            questions.append("是否已经确定要处理的文件或数据表？")
        if not columns:
            questions.append("是否能提供关键字段说明，例如主键、必填字段、日期字段和敏感字段？")
        if "输出" not in user_goal and "导出" not in user_goal:
            questions.append("清洗完成后希望输出成什么格式，给谁使用？")
        if semantic_enabled:
            questions.append("是否允许启用语义清洗，对地址、名称等文本字段做智能归一化？")
        return questions

    @staticmethod
    def _build_execution_notes(
        workflow_name: str,
        output_format: str,
        source_type: str | None,
        semantic_enabled: bool,
        row_count: int | None,
    ) -> list[str]:
        notes = [
            f"建议工作流：{workflow_name}。",
            f"建议输出格式：{output_format}。",
        ]
        if source_type:
            notes.append(f"当前识别的数据源类型：{source_type}。")
        if semantic_enabled:
            notes.append("建议在规则清洗后启用语义修复节点。")
        else:
            notes.append("当前可以先走规则驱动清洗，必要时再加语义修复。")
        if row_count is not None:
            notes.append(f"本次规划基于约 {row_count} 行数据。")
        return notes

    @staticmethod
    def _build_conversation_summary(user_goal: str, messages: list[dict[str, str]]) -> str:
        if not messages:
            return user_goal
        latest = messages[-3:]
        turns = " | ".join(f"{item['role']}:{item['content'][:60]}" for item in latest)
        return f"用户目标：{user_goal}；最近上下文：{turns}"

    @staticmethod
    def _contains_cjk(text: str) -> bool:
        return any("一" <= character <= "鿿" for character in text)

    @staticmethod
    def _build_assistant_message(file_name: str | None, row_count: int | None, plan: dict[str, Any], knowledge_context: str | None) -> str:
        prefix = "??????????????????"
        if file_name:
            prefix = f"?????? {file_name} ??????????"
        sample_note = f" ????? {row_count} ??" if row_count is not None else ""
        semantic_note = " ?????????" if plan.get("enable_semantic_repair") else " ?????????"
        risk_note = f" ????? {plan.get('risk_level', 'medium')}?"
        follow_up = plan.get("follow_up_questions") or []
        follow_up_text = f" ??????{follow_up[0]}" if follow_up else ""
        knowledge_note = " ?????????????" if knowledge_context else ""
        return f"{prefix}{sample_note}{risk_note}{knowledge_note}{semantic_note}{follow_up_text}".strip()

    @staticmethod
    def _normalize_assistant_message(parsed: dict[str, Any], plan: dict[str, Any], file_name: str | None, row_count: int | None) -> str:
        assistant_message = str(parsed.get("assistant_message") or "").strip()
        if assistant_message and PlanningAgent._contains_cjk(assistant_message):
            return assistant_message
        return PlanningAgent._build_assistant_message(file_name=file_name, row_count=row_count, plan=plan, knowledge_context=None)
