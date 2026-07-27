import { Alert, Card, Col, Row, Space, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useQuery } from "@tanstack/react-query";
import ReactECharts from "echarts-for-react";

import { MetricCard } from "@/components/common/MetricCard";
import { PageIntro } from "@/components/common/PageIntro";
import { TaskStatusTag } from "@/components/common/StatusTag";
import { SystemHealthPanel } from "@/components/monitoring/SystemHealthPanel";
import { WorkflowGraph } from "@/components/workflow/WorkflowGraph";
import { listCleaningTasks } from "@/services/api/cleaning";
import { listDataSources } from "@/services/api/dataSources";
import { getHealthCheck } from "@/services/api/health";
import { listRules } from "@/services/api/rules";
import type { CleaningTaskSummary } from "@/types/api";
import { formatDateTime, formatNumber, formatPercent } from "@/utils/format";
import { getErrorMessage } from "@/utils/errors";
import { getWorkflowLabel } from "@/utils/workflow";

const recentTaskColumns: ColumnsType<CleaningTaskSummary> = [
  {
    title: "任务 ID",
    dataIndex: "id",
    key: "id",
    ellipsis: true,
  },
  {
    title: "工作流",
    dataIndex: "workflow_name",
    key: "workflow_name",
    render: (value: string) => getWorkflowLabel(value),
  },
  {
    title: "状态",
    dataIndex: "status",
    key: "status",
    render: (_value: string, record) => <TaskStatusTag status={record.status} label={record.status_label} />,
  },
  {
    title: "质量分",
    dataIndex: "quality_score",
    key: "quality_score",
    render: (value?: number | null) => formatPercent(value),
  },
  {
    title: "创建时间",
    dataIndex: "created_at",
    key: "created_at",
    render: (value: string) => formatDateTime(value),
  },
];

export function DashboardPage() {
  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: getHealthCheck,
    refetchInterval: 60_000,
  });
  const taskQuery = useQuery({
    queryKey: ["cleaning", "tasks"],
    queryFn: listCleaningTasks,
    placeholderData: [],
  });
  const dataSourceQuery = useQuery({
    queryKey: ["data-sources"],
    queryFn: listDataSources,
    placeholderData: [],
  });
  const ruleQuery = useQuery({
    queryKey: ["rules"],
    queryFn: listRules,
    placeholderData: [],
  });

  const tasks = taskQuery.data || [];
  const dataSources = dataSourceQuery.data || [];
  const rules = ruleQuery.data || [];

  const successCount = tasks.filter((task) => task.status === "success").length;
  const failedCount = tasks.filter((task) => task.status === "failed").length;
  const scoredTasks = tasks.filter((task) => typeof task.quality_score === "number");
  const averageQuality =
    scoredTasks.length > 0
      ? scoredTasks.reduce((sum, task) => sum + Number(task.quality_score || 0), 0) / scoredTasks.length
      : null;

  const trendSource = [...tasks]
    .filter((task) => typeof task.quality_score === "number")
    .sort((left, right) => left.created_at.localeCompare(right.created_at))
    .slice(-8);

  const trendOption = {
    tooltip: {
      trigger: "axis",
    },
    grid: {
      left: 24,
      right: 24,
      top: 24,
      bottom: 24,
      containLabel: true,
    },
    xAxis: {
      type: "category",
      data: trendSource.map((item) => item.created_at.slice(5, 16).replace("T", " ")),
    },
    yAxis: {
      type: "value",
      min: 0,
      max: 100,
    },
    series: [
      {
        type: "line",
        smooth: true,
        data: trendSource.map((item) => Number(item.quality_score || 0)),
        lineStyle: {
          color: "#2563eb",
        },
        areaStyle: {
          color: "rgba(37, 99, 235, 0.14)",
        },
      },
    ],
  };

  const businessQueryErrors = [taskQuery.error, dataSourceQuery.error, ruleQuery.error].filter(Boolean);
  const businessApiUnavailable = businessQueryErrors.length > 0;

  return (
    <div className="page-shell">
      <PageIntro
        title="工作台"
        subtitle="汇总今日任务、规则资产、基础中间件健康与默认清洗工作流。"
      />

      {businessApiUnavailable ? (
        <Alert
          showIcon
          type="warning"
          message="部分业务接口暂不可用"
          description={
            <Space direction="vertical" size={4}>
              <Typography.Text>
                当前不是前端问题，通常是后端业务表未初始化、数据库迁移未执行，或当前账号无对应权限。
              </Typography.Text>
              <Typography.Text type="secondary">
                最近错误：{getErrorMessage(businessQueryErrors[0])}
              </Typography.Text>
            </Space>
          }
          style={{ marginBottom: 16 }}
        />
      ) : null}

      <Row gutter={[16, 16]}>
        <Col xs={24} md={12} xl={6}>
          <MetricCard title="任务总数" value={formatNumber(tasks.length)} helper={`${successCount} 个成功 / ${failedCount} 个失败`} />
        </Col>
        <Col xs={24} md={12} xl={6}>
          <MetricCard title="数据源" value={formatNumber(dataSources.length)} helper="已接入数据源数量" />
        </Col>
        <Col xs={24} md={12} xl={6}>
          <MetricCard title="活跃规则版本" value={formatNumber(rules.filter((rule) => rule.is_active).length)} helper="当前启用中的规则版本" />
        </Col>
        <Col xs={24} md={12} xl={6}>
          <MetricCard title="平均质量分" value={formatPercent(averageQuality)} helper="基于已有质量报告统计" />
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={16}>
          <Card title="质量趋势" bordered={false}>
            {trendSource.length > 0 ? (
              <ReactECharts option={trendOption} style={{ height: 260 }} />
            ) : (
              <Typography.Text type="secondary">暂无足够任务样本用于绘制趋势。</Typography.Text>
            )}
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <SystemHealthPanel
            health={healthQuery.data}
            loading={healthQuery.isFetching}
            onRefresh={() => healthQuery.refetch()}
          />
        </Col>
      </Row>

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={14}>
          <WorkflowGraph />
        </Col>
        <Col xs={24} xl={10}>
          <Card title="最近任务" bordered={false}>
            <Table<CleaningTaskSummary>
              rowKey="id"
              columns={recentTaskColumns}
              dataSource={[...tasks].sort((left, right) => right.created_at.localeCompare(left.created_at)).slice(0, 6)}
              pagination={false}
              size="small"
              locale={{ emptyText: "暂无任务数据" }}
            />
          </Card>
        </Col>
      </Row>

      <Card title="当前运行说明" bordered={false} style={{ marginTop: 16 }}>
        <Space direction="vertical" size={8}>
          <Typography.Text>1. 数据当前按 `Profiler → Rule Caller → Sanitizer → Validator → Evolver` 主链路执行。</Typography.Text>
          <Typography.Text>2. 高风险场景可在脱敏后插入 `Semantic Caller`，用 GraphRAG 做补充清洗与召回增强。</Typography.Text>
          <Typography.Text>3. 规则收益与案例沉淀最终由 `Evolver` 回写知识层，用于后续规则演进。</Typography.Text>
        </Space>
      </Card>
    </div>
  );
}
