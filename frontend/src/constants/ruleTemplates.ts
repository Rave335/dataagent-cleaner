export interface RuleTemplate {
  key: string;
  name: string;
  category: string;
  description: string;
  yaml: string;
}

export const RULE_TEMPLATES: RuleTemplate[] = [
  {
    key: "fill_missing_city",
    name: "城市空值补齐",
    category: "缺失值",
    description: "基于省份字段将城市空值补齐为标准化默认值。",
    yaml: `rule_name: fill_missing_city
rule_type: fillna
definition:
  target_columns:
    - city
  strategy: constant
  value: UNKNOWN_CITY`
  },
  {
    key: "normalize_phone",
    name: "手机号归一化",
    category: "标准化",
    description: "移除手机号中的空格、横杠和国家码前缀。",
    yaml: `rule_name: normalize_phone
rule_type: regex_replace
definition:
  target_columns:
    - mobile
  pattern: "[^0-9]"
  replacement: ""`
  },
  {
    key: "drop_invalid_amount",
    name: "异常金额过滤",
    category: "过滤",
    description: "移除金额为负数或明显异常的记录行。",
    yaml: `rule_name: drop_invalid_amount
rule_type: filter_rows
definition:
  condition: "amount >= 0 and amount < 100000000"`
  },
  {
    key: "dedupe_customer",
    name: "客户去重",
    category: "去重",
    description: "按客户编号优先保留最近更新时间的一条记录。",
    yaml: `rule_name: dedupe_customer
rule_type: deduplicate
definition:
  subset:
    - customer_id
  keep: last
  sort_by:
    - updated_at`
  }
];
