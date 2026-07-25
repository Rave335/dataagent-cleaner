from __future__ import annotations

from tests.smoke.test_launch_smoke import (
    test_meta_agent_loads_workflow,
    test_orchestrator_runs_smoke_workflow,
    test_rule_engine_skips_missing_optional_columns,
    test_rule_validation_happens_before_sanitization,
    test_standardize_date_supports_common_formats,
)


def main() -> None:
    checks = [
        ("加载工作流", test_meta_agent_loads_workflow),
        ("运行清洗编排", test_orchestrator_runs_smoke_workflow),
        ("校验规则执行顺序", test_rule_validation_happens_before_sanitization),
        ("校验缺列时规则降级", test_rule_engine_skips_missing_optional_columns),
        ("校验多格式日期标准化", test_standardize_date_supports_common_formats),
    ]

    for label, check in checks:
        check()
        print(f"[OK] {label}")

    print("smoke ok")


if __name__ == "__main__":
    main()
