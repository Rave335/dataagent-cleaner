import { Card, Descriptions, Space, Typography } from "antd";

import { ServiceStatusTag } from "@/components/common/StatusTag";
import type { HealthCheck } from "@/types/api";

interface SystemHealthPanelProps {
  health?: HealthCheck | null;
}

export function SystemHealthPanel({ health }: SystemHealthPanelProps) {
  return (
    <Card title="基础中间件健康" bordered={false}>
      <Space direction="vertical" size={16} style={{ width: "100%" }}>
        <Descriptions column={1} size="small">
          <Descriptions.Item label="整体状态">
            <ServiceStatusTag status={health?.status} />
          </Descriptions.Item>
          <Descriptions.Item label="PostgreSQL">
            <ServiceStatusTag status={health?.postgres} />
          </Descriptions.Item>
          <Descriptions.Item label="Redis">
            <ServiceStatusTag status={health?.redis} />
          </Descriptions.Item>
          <Descriptions.Item label="Neo4j">
            <ServiceStatusTag status={health?.neo4j} />
          </Descriptions.Item>
          <Descriptions.Item label="Chroma">
            <ServiceStatusTag status={health?.chroma} />
          </Descriptions.Item>
        </Descriptions>
        <Typography.Text type="secondary">
          当前面板直接对应后端 `/health`，用于部署前的基础依赖可用性判定。
        </Typography.Text>
      </Space>
    </Card>
  );
}
