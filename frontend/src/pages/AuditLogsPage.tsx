import { ReloadOutlined } from "@ant-design/icons";
import { Button, Card, Col, Descriptions, Form, Input, Row, Select, Space, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { JsonBlock } from "@/components/common/JsonBlock";
import { PageIntro } from "@/components/common/PageIntro";
import { getAudit, listAudits } from "@/services/api/admin";
import type { ApiAuditLogSummary, PageResponse } from "@/types/api";
import { formatDateTime } from "@/utils/format";

interface AuditFilterValues {
  username?: string;
  path?: string;
  method?: string;
}

const columns: ColumnsType<ApiAuditLogSummary> = [
  { title: "用户名", dataIndex: "username", key: "username", render: (value?: string | null) => value || "--" },
  { title: "路径", dataIndex: "path", key: "path", ellipsis: true },
  { title: "方法", dataIndex: "method", key: "method", render: (value: string) => <Tag>{value}</Tag> },
  { title: "状态码", dataIndex: "status_code", key: "status_code" },
  { title: "客户端 IP", dataIndex: "client_ip", key: "client_ip", render: (value?: string | null) => value || "--" },
  { title: "时间", dataIndex: "created_at", key: "created_at", render: (value: string) => formatDateTime(value) },
];

export function AuditLogsPage() {
  const queryClient = useQueryClient();
  const [selectedAuditId, setSelectedAuditId] = useState<string | null>(null);
  const [filters, setFilters] = useState<AuditFilterValues>({});
  const [form] = Form.useForm<AuditFilterValues>();

  const auditQuery = useQuery<PageResponse<ApiAuditLogSummary>>({
    queryKey: ["admin", "audits", filters],
    queryFn: () =>
      listAudits({
        page: 1,
        page_size: 20,
        username: filters.username,
        path: filters.path,
        method: filters.method,
      }),
    staleTime: 30_000,
    placeholderData: { total: 0, page: 1, page_size: 20, items: [] },
  });

  const selectedAuditQuery = useQuery({
    queryKey: ["admin", "audits", selectedAuditId],
    queryFn: () => getAudit(selectedAuditId as string),
    enabled: Boolean(selectedAuditId),
  });

  const selectedAudit = selectedAuditQuery.data || null;
  const page = auditQuery.data;

  const summary = useMemo(
    () => ({
      total: page?.total ?? 0,
      errors: (page?.items || []).filter((item) => item.status_code >= 400).length,
    }),
    [page]
  );

  const applyFilters = (values: AuditFilterValues) => {
    setFilters({
      username: values.username?.trim() || undefined,
      path: values.path?.trim() || undefined,
      method: values.method || undefined,
    });
  };

  const resetFilters = () => {
    form.resetFields();
    setFilters({});
  };

  return (
    <div className="page-shell">
      <PageIntro
        title="审计查询"
        subtitle="按用户名、路径和方法检索接口审计日志。"
        extra={
          <Button
            icon={<ReloadOutlined />}
            onClick={() => queryClient.invalidateQueries({ queryKey: ["admin", "audits"] })}
            loading={auditQuery.isFetching}
          >
            刷新
          </Button>
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} md={12}>
          <Card bordered={false}>
            <Typography.Text type="secondary">匹配记录</Typography.Text>
            <div className="metric-value">{summary.total}</div>
          </Card>
        </Col>
        <Col xs={24} md={12}>
          <Card bordered={false}>
            <Typography.Text type="secondary">错误请求</Typography.Text>
            <div className="metric-value">{summary.errors}</div>
          </Card>
        </Col>
      </Row>

      <Card bordered={false} style={{ marginTop: 16 }}>
        <Form<AuditFilterValues> form={form} layout="inline" onFinish={applyFilters}>
          <Form.Item name="username">
            <Input placeholder="用户名" allowClear style={{ width: 180 }} />
          </Form.Item>
          <Form.Item name="path">
            <Input placeholder="路径" allowClear style={{ width: 240 }} />
          </Form.Item>
          <Form.Item name="method">
            <Select
              allowClear
              placeholder="方法"
              style={{ width: 140 }}
              options={["GET", "POST", "PUT", "PATCH", "DELETE"].map((method) => ({ label: method, value: method }))}
            />
          </Form.Item>
          <Space>
            <Button type="primary" htmlType="submit">
              查询
            </Button>
            <Button onClick={resetFilters}>重置</Button>
          </Space>
        </Form>
      </Card>

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={15}>
          <Card bordered={false} title="审计列表">
            <Table<ApiAuditLogSummary>
              rowKey="id"
              loading={auditQuery.isFetching && !auditQuery.data}
              columns={columns}
              dataSource={page?.items || []}
              pagination={false}
              locale={{ emptyText: "暂无审计记录" }}
              onRow={(record) => ({
                onClick: () => setSelectedAuditId(record.id),
              })}
            />
          </Card>
        </Col>
        <Col xs={24} xl={9}>
          <Card bordered={false} title="审计详情">
            {selectedAudit ? (
              <Space direction="vertical" size={12} style={{ width: "100%" }}>
                <Descriptions column={1} size="small">
                  <Descriptions.Item label="ID">{selectedAudit.id}</Descriptions.Item>
                  <Descriptions.Item label="用户">{selectedAudit.username || "--"}</Descriptions.Item>
                  <Descriptions.Item label="路径">{selectedAudit.path}</Descriptions.Item>
                  <Descriptions.Item label="方法">{selectedAudit.method}</Descriptions.Item>
                  <Descriptions.Item label="状态码">{selectedAudit.status_code}</Descriptions.Item>
                  <Descriptions.Item label="客户端 IP">{selectedAudit.client_ip || "--"}</Descriptions.Item>
                  <Descriptions.Item label="时间">{formatDateTime(selectedAudit.created_at)}</Descriptions.Item>
                </Descriptions>
                <div>
                  <Typography.Text strong>设备信息</Typography.Text>
                  <Typography.Paragraph type="secondary" style={{ marginBottom: 0 }}>
                    {selectedAudit.user_agent || "--"}
                  </Typography.Paragraph>
                </div>
                <div>
                  <Typography.Text strong>详细信息</Typography.Text>
                  <JsonBlock value={selectedAudit.detail || {}} minHeight={120} />
                </div>
              </Space>
            ) : (
              <Typography.Text type="secondary">点击一条审计记录查看详情。</Typography.Text>
            )}
          </Card>
        </Col>
      </Row>
    </div>
  );
}
