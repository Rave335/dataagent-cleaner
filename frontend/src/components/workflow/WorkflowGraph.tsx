import { Card, Col, Row, Space, Tag, Typography } from "antd";

import { DEFAULT_WORKFLOW_NODES } from "@/constants/workflow";
import { getTaskStatusMeta } from "@/utils/format";

export interface WorkflowNodeState {
  status?: string;
  durationMs?: number | null;
  hint?: string;
}

interface WorkflowGraphProps {
  title?: string;
  states?: Record<string, WorkflowNodeState>;
}

export function WorkflowGraph({ title = "LangGraph 工作流", states = {} }: WorkflowGraphProps) {
  const primaryNodes = DEFAULT_WORKFLOW_NODES.filter((item) => !item.optional);
  const secondaryNodes = DEFAULT_WORKFLOW_NODES.filter((item) => item.optional);

  return (
    <Card title={title} bordered={false}>
      <Space direction="vertical" size={20} style={{ width: "100%" }}>
        <Row gutter={[16, 16]}>
          {primaryNodes.map((node, index) => {
            const meta = getTaskStatusMeta(states[node.key]?.status);
            return (
              <Col xs={24} md={12} xl={6} key={node.key}>
                <Card className="workflow-node-card" size="small">
                  <Space direction="vertical" size={8} style={{ width: "100%" }}>
                    <Space align="center">
                      <Tag color="blue">#{index + 1}</Tag>
                      <Tag color={meta.color}>{meta.label}</Tag>
                    </Space>
                    <Typography.Title level={5} style={{ margin: 0 }}>
                      {node.title}
                    </Typography.Title>
                    <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
                      {node.description}
                    </Typography.Paragraph>
                    {states[node.key]?.durationMs ? (
                      <Typography.Text type="secondary">
                        耗时 {Math.round((states[node.key]?.durationMs || 0) / 1000)} 秒
                      </Typography.Text>
                    ) : null}
                    {states[node.key]?.hint ? (
                      <Typography.Text type="secondary">{states[node.key]?.hint}</Typography.Text>
                    ) : null}
                  </Space>
                </Card>
              </Col>
            );
          })}
        </Row>
        <div>
          <Typography.Text strong>可插拔节点</Typography.Text>
          <Row gutter={[16, 16]} style={{ marginTop: 12 }}>
            {secondaryNodes.map((node) => {
              const meta = getTaskStatusMeta(states[node.key]?.status);
              return (
                <Col xs={24} md={12} key={node.key}>
                  <Card size="small" className="workflow-node-card workflow-node-card-optional">
                    <Space direction="vertical" size={8}>
                      <Space>
                        <Tag color="purple">可选</Tag>
                        <Tag color={meta.color}>{meta.label}</Tag>
                      </Space>
                      <Typography.Title level={5} style={{ margin: 0 }}>
                        {node.title}
                      </Typography.Title>
                      <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
                        {node.description}
                      </Typography.Paragraph>
                    </Space>
                  </Card>
                </Col>
              );
            })}
          </Row>
        </div>
      </Space>
    </Card>
  );
}
