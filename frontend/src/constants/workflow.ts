export interface WorkflowNodeMeta {
  key: string;
  title: string;
  description: string;
  optional?: boolean;
}

export const DEFAULT_WORKFLOW_NODES: WorkflowNodeMeta[] = [
  {
    key: "profiler",
    title: "数据画像 Agent",
    description: "识别字段分布、缺失率与异常模式，为后续清洗提供输入画像。"
  },
  {
    key: "sanitizer",
    title: "基础清洗 Agent",
    description: "执行基础标准化、空值处理、编码清理与格式修正。"
  },
  {
    key: "rule_caller",
    title: "规则执行 Agent",
    description: "应用显式规则引擎，将 YAML/版本化规则落到当前数据批次。"
  },
  {
    key: "validator",
    title: "质量校验 Agent",
    description: "复核质量得分、问题行数与回滚建议，形成最终质量报告。"
  },
  {
    key: "semantic_caller",
    title: "语义增强 Agent",
    description: "在高风险或规则命中不足时，触发 RAG 语义补充清洗。",
    optional: true
  },
  {
    key: "evolver",
    title: "规则演化 Agent",
    description: "将新案例沉淀回图谱与规则知识库，支持持续演进。",
    optional: true
  }
];

export const DEFAULT_WORKFLOW_YAML = `workflow_name: default_clean_flow
description: "Standard data cleaning pipeline: profile → sanitize → rule → validate"
entry_point: profiler

engine_policy:
  small_data: pandas
  large_data: spark
  spark_threshold_rows: 1000000
  spark_threshold_file_mb: 100

topology:
  - node: profiler
    next: sanitizer
  - node: sanitizer
    next: rule_caller
  - node: rule_caller
    next: validator
  - node: validator
  - node: semantic_caller
  - node: evolver

semantic_policy:
  enabled: false
  insert_after: rule_caller
  semantic_node: semantic_caller
  enable_when:
    risk_level:
      - high
    rule_errors_gte: 10
`;
