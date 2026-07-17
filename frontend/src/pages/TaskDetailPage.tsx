import { ReloadOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Col, Descriptions, Form, Input, Row, Table, Timeline, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useParams } from "react-router-dom";

import { QualityRadarChart } from "@/components/charts/QualityRadarChart";
import { JsonBlock } from "@/components/common/JsonBlock";
import { PageIntro } from "@/components/common/PageIntro";
import { TaskStatusTag } from "@/components/common/StatusTag";
import { WorkflowGraph, type WorkflowNodeState } from "@/components/workflow/WorkflowGraph";
import { getTaskEvents, getTaskLogs, getTaskMonitor, getTaskQuality, rollbackTable } from "@/services/api/monitor";
import type { ExecutionLogRead, RollbackRequest } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { formatDateTime, formatNumber, formatPercent } from "@/utils/format";

const logColumns: ColumnsType<ExecutionLogRead> = [
  { title: "时间", dataIndex: "created_at", key: "created_at", render: (value: string) => formatDateTime(value) },
  { title: "Agent", dataIndex: "agent_name", key: "agent_name" },
  { title: "节点", dataIndex: "node_name", key: "node_name" },
  { title: "耗时(ms)", dataIndex: "duration_ms", key: "duration_ms", render: (value?: number | null) => formatNumber(value) },
  {
    title: "异常",
    dataIndex: "error_message",
    key: "error_message",
    ellipsis: true,
    render: (value?: string | null) => value || "--"
  }
];

export function TaskDetailPage() {
  const { taskId } = useParams<{ taskId: string }>();
  const [rollbackForm] = Form.useForm<RollbackRequest>();

  const monitorQuery = useQuery({
    queryKey: ["monitor", "task", taskId],
    queryFn: () => getTaskMonitor(String(taskId)),
    enabled: Boolean(taskId),
    staleTime: 15_000,
    refetchInterval: 10_000
  });
  const qualityQuery = useQuery({
    queryKey: ["monitor", "quality", taskId],
    queryFn: () => getTaskQuality(String(taskId)),
    enabled: Boolean(taskId),
    staleTime: 15_000,
    refetchInterval: 10_000
  });
  const logsQuery = useQuery({
    queryKey: ["monitor", "logs", taskId],
    queryFn: () => getTaskLogs(String(taskId)),
    enabled: Boolean(taskId),
    staleTime: 15_000,
    refetchInterval: 10_000
  });
  const eventsQuery = useQuery({
    queryKey: ["monitor", "events", taskId],
    queryFn: () => getTaskEvents(String(taskId)),
    enabled: Boolean(taskId),
    staleTime: 15_000,
    refetchInterval: 10_000
  });

  const rollbackMutation = useMutation({
    mutationFn: (payload: RollbackRequest) => rollbackTable(payload),
    onSuccess: () => {
      message.success("回滚请求已执行");
      rollbackForm.resetFields();
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const task = monitorQuery.data?.task;
  const latestReport = qualityQuery.data?.quality_reports?.[0] || null;
  const logs = logsQuery.data?.logs || [];
  const events = eventsQuery.data?.events || [];

  const workflowStates = useMemo<Record<string, WorkflowNodeState>>(() => {
    return logs.reduce<Record<string, WorkflowNodeState>>((acc, item) => {
      const key = String(item.node_name || item.agent_name || "").trim();
      if (!key) {
        return acc;
      }
      acc[key] = {
        status: item.error_message ? "failed" : "success",
        durationMs: item.duration_ms,
        hint: `${item.agent_name} · ${formatDateTime(item.created_at)}`
      };
      return acc;
    }, {});
  }, [logs]);

  if (!taskId) {
    return (
      <div className="page-shell">
        <Alert type="error" showIcon message="缺少任务 ID" />
      </div>
    );
  }

  return (
    <div className="page-shell">
      <PageIntro
        title="任务详情"
        subtitle="展示任务状态、节点执行日志、质量报告与回滚入口。"
        extra={
          <Button
            icon={<ReloadOutlined />}
            onClick={() => {
              monitorQuery.refetch();
              qualityQuery.refetch();
              logsQuery.refetch();
              eventsQuery.refetch();
            }}
          >
            刷新
          </Button>
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={16}>
          <Card bordered={false} title="任务概览">
            <Descriptions column={2} size="small">
              <Descriptions.Item label="任务 ID">{task?.id || taskId}</Descriptions.Item>
              <Descriptions.Item label="状态">{<TaskStatusTag status={task?.status} />}</Descriptions.Item>
              <Descriptions.Item label="工作流">{task?.workflow_name || "--"}</Descriptions.Item>
              <Descriptions.Item label="数据源">{task?.data_source_id || "--"}</Descriptions.Item>
              <Descriptions.Item label="总行数">{formatNumber(task?.total_rows)}</Descriptions.Item>
              <Descriptions.Item label="清洗后行数">{formatNumber(task?.cleaned_rows)}</Descriptions.Item>
              <Descriptions.Item label="异常行数">{formatNumber(task?.error_rows)}</Descriptions.Item>
              <Descriptions.Item label="质量分">{formatPercent(task?.quality_score)}</Descriptions.Item>
              <Descriptions.Item label="开始时间">{formatDateTime(task?.started_at)}</Descriptions.Item>
              <Descriptions.Item label="完成时间">{formatDateTime(task?.finished_at)}</Descriptions.Item>
            </Descriptions>
          </Card>
          <WorkflowGraph title="工作流节点执行态" states={workflowStates} />
        </Col>
        <Col xs={24} xl={8}>
          <QualityRadarChart report={latestReport} />
          <Card bordered={false} title="最新质量明细" style={{ marginTop: 16 }}>
            <JsonBlock value={latestReport?.details || { message: "暂无明细" }} minHeight={180} />
          </Card>
        </Col>
      </Row>

      {latestReport?.rollback_recommended ? (
        <Alert
          type="warning"
          showIcon
          style={{ marginTop: 16 }}
          message="质量报告建议回滚"
          description="如果当前任务已经写入数据湖，可在下方填写表名和快照信息后执行回滚。"
        />
      ) : null}

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={14}>
          <Card bordered={false} title="执行日志">
            <Table<ExecutionLogRead>
              rowKey="id"
              columns={logColumns}
              dataSource={logs}
              pagination={{ pageSize: 8 }}
              size="small"
            />
          </Card>
        </Col>
        <Col xs={24} xl={10}>
          <Card bordered={false} title="事件流">
            {events.length > 0 ? (
              <Timeline
                items={events.map((event, index) => ({
                  key: `${index}`,
                  children: <Typography.Text>{event}</Typography.Text>
                }))}
              />
            ) : (
              <Typography.Text type="secondary">Redis 事件流暂为空。</Typography.Text>
            )}
          </Card>
        </Col>
      </Row>

      <Card bordered={false} title="回滚控制" style={{ marginTop: 16 }}>
        <Form<RollbackRequest>
          form={rollbackForm}
          layout="vertical"
          onFinish={(values) => rollbackMutation.mutate(values)}
        >
          <Row gutter={[16, 16]}>
            <Col xs={24} md={8}>
              <Form.Item label="表名" name="table_name" rules={[{ required: true, message: "请输入表名" }]}>
                <Input placeholder="cleaned_customer" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="命名空间" name="namespace" initialValue="default">
                <Input placeholder="default" />
              </Form.Item>
            </Col>
            <Col xs={24} md={8}>
              <Form.Item label="快照 ID" name="snapshot_id">
                <Input placeholder="可选" />
              </Form.Item>
            </Col>
          </Row>
          <Button type="primary" danger htmlType="submit" loading={rollbackMutation.isPending}>
            执行回滚
          </Button>
        </Form>
      </Card>
    </div>
  );
}
