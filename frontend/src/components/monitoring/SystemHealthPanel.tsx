import { ReloadOutlined } from "@ant-design/icons";
import { Button, Card, Descriptions, Space, Typography } from "antd";
import { useEffect, useState } from "react";

import { ServiceStatusTag } from "@/components/common/StatusTag";
import type { HealthCheck } from "@/types/api";

interface SystemHealthPanelProps {
  health?: HealthCheck | null;
  loading?: boolean;
  onRefresh?: () => void;
}

export function SystemHealthPanel({ health, loading, onRefresh }: SystemHealthPanelProps) {
  const [lastUpdated, setLastUpdated] = useState<string | null>(null);

  useEffect(() => {
    if (health) {
      setLastUpdated(new Date().toLocaleTimeString("zh-CN"));
    }
  }, [health]);

  const cardTitle = (
    <Space>
      <span>基础中间件健康状态</span>
      {lastUpdated && (
        <Typography.Text type="secondary" style={{ fontSize: 12, fontWeight: "normal" }}>
          （上次检查：{lastUpdated}）
        </Typography.Text>
      )}
    </Space>
  );

  return (
    <Card
      title={cardTitle}
      bordered={false}
      extra={
        onRefresh ? (
          <Button
            icon={<ReloadOutlined spin={loading} />}
            onClick={onRefresh}
            loading={loading}
            size="small"
          >
            刷新
          </Button>
        ) : null
      }
    >
      {loading && !health ? (
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Descriptions column={1} size="small">
            <Descriptions.Item label="整体状态">
              <ServiceStatusTag status={undefined} />
            </Descriptions.Item>
            <Descriptions.Item label="PostgreSQL">
              <ServiceStatusTag status={undefined} />
            </Descriptions.Item>
            <Descriptions.Item label="Redis">
              <ServiceStatusTag status={undefined} />
            </Descriptions.Item>
            <Descriptions.Item label="Neo4j">
              <ServiceStatusTag status={undefined} />
            </Descriptions.Item>
            <Descriptions.Item label="Chroma">
              <ServiceStatusTag status={undefined} />
            </Descriptions.Item>
            <Descriptions.Item label="MinIO">
              <ServiceStatusTag status={undefined} />
            </Descriptions.Item>
          </Descriptions>
          <Typography.Text type="secondary">正在获取中间件状态...</Typography.Text>
        </Space>
      ) : (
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
            <Descriptions.Item label="MinIO">
              <ServiceStatusTag status={health?.minio} />
            </Descriptions.Item>
          </Descriptions>
          <Typography.Text type="secondary">
            当前面板直接对应后端 `/health`，用于部署前核验 PostgreSQL、Redis、Neo4j、Chroma 与 MinIO 的连通性。
          </Typography.Text>
        </Space>
      )}
    </Card>
  );
}
