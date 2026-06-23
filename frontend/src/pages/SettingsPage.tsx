import { Alert, Card, Col, Descriptions, Row, Space, Typography } from "antd";
import { useQuery } from "@tanstack/react-query";

import { PageIntro } from "@/components/common/PageIntro";
import { SystemHealthPanel } from "@/components/monitoring/SystemHealthPanel";
import { DEFAULT_WORKFLOW_YAML } from "@/constants/workflow";
import { getHealthCheck } from "@/services/api/health";
import { API_BASE_URL } from "@/services/http";
import { useAuthStore } from "@/stores/auth";
import { decodeJwtPayload } from "@/utils/format";

export function SettingsPage() {
  const { accessToken, refreshToken, username, role } = useAuthStore();
  const healthQuery = useQuery({
    queryKey: ["health"],
    queryFn: getHealthCheck
  });

  const accessClaims = decodeJwtPayload(accessToken);
  const refreshClaims = decodeJwtPayload(refreshToken);

  return (
    <div className="page-shell">
      <PageIntro title="系统设置" subtitle="汇总当前前端会话、接口地址、默认工作流定义与基础中间件状态。" />

      <Alert
        type="warning"
        showIcon
        message="用户管理与审计列表尚未接入专用后台页面"
        description="目前页面先展示 JWT 会话与系统能力，后续可在后端开放角色、用户和审计查询接口后补全。"
        style={{ marginBottom: 16 }}
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="当前会话">
            <Descriptions column={1} size="small">
              <Descriptions.Item label="用户名">{username || "--"}</Descriptions.Item>
              <Descriptions.Item label="角色">{role || "--"}</Descriptions.Item>
              <Descriptions.Item label="API Base URL">{API_BASE_URL}</Descriptions.Item>
              <Descriptions.Item label="Access Claims">
                <Typography.Paragraph className="code-preview">
                  <pre>{JSON.stringify(accessClaims, null, 2)}</pre>
                </Typography.Paragraph>
              </Descriptions.Item>
              <Descriptions.Item label="Refresh Claims">
                <Typography.Paragraph className="code-preview">
                  <pre>{JSON.stringify(refreshClaims, null, 2)}</pre>
                </Typography.Paragraph>
              </Descriptions.Item>
            </Descriptions>
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <SystemHealthPanel health={healthQuery.data} />
        </Col>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="前端能力说明">
            <Space direction="vertical" size={10}>
              <Typography.Text>1. JWT 登录、自动刷新、登出已接通。</Typography.Text>
              <Typography.Text>2. 数据源、任务、规则、健康检查已接通真实后端接口。</Typography.Text>
              <Typography.Text>3. 任务进度先用轮询方案，待后端开放 SSE / WebSocket 后切换实时推送。</Typography.Text>
              <Typography.Text>4. Neo4j 图谱页先用组合视图，待后端开放图查询 API 后升级。</Typography.Text>
            </Space>
          </Card>
        </Col>
      </Row>

      <Card bordered={false} title="默认工作流 YAML" style={{ marginTop: 16 }}>
        <Typography.Paragraph className="code-preview">
          <pre>{DEFAULT_WORKFLOW_YAML}</pre>
        </Typography.Paragraph>
      </Card>
    </div>
  );
}
