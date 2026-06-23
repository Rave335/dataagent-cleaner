import { PlusOutlined } from "@ant-design/icons";
import { Button, Card, Col, Drawer, Form, Input, Row, Select, Space, Table, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { JsonBlock } from "@/components/common/JsonBlock";
import { PageIntro } from "@/components/common/PageIntro";
import { createDataSource, listDataSources } from "@/services/api/dataSources";
import type { DataSourceCreatePayload, DataSourceRead } from "@/types/api";
import { getErrorMessage } from "@/utils/errors";
import { formatDateTime } from "@/utils/format";

const sourceTypeOptions = [
  { label: "CSV", value: "csv" },
  { label: "Excel", value: "excel" },
  { label: "Parquet", value: "parquet" },
  { label: "Database", value: "database" },
  { label: "API", value: "api" },
  { label: "Lake", value: "lake" }
];

const columns: ColumnsType<DataSourceRead> = [
  { title: "名称", dataIndex: "name", key: "name" },
  { title: "类型", dataIndex: "source_type", key: "source_type" },
  { title: "描述", dataIndex: "description", key: "description", ellipsis: true },
  { title: "更新时间", dataIndex: "updated_at", key: "updated_at", render: (value: string) => formatDateTime(value) }
];

interface DataSourceFormValues {
  name: string;
  source_type: string;
  description?: string;
  connection_info: string;
}

export function DataSourcesPage() {
  const queryClient = useQueryClient();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [form] = Form.useForm<DataSourceFormValues>();

  const dataSourceQuery = useQuery({
    queryKey: ["data-sources"],
    queryFn: listDataSources
  });

  const createMutation = useMutation({
    mutationFn: (payload: DataSourceCreatePayload) => createDataSource(payload),
    onSuccess: () => {
      message.success("数据源创建成功");
      queryClient.invalidateQueries({ queryKey: ["data-sources"] });
      setDrawerOpen(false);
      form.resetFields();
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  const selectedSource = useMemo(
    () => (dataSourceQuery.data || []).find((item) => item.id === selectedId) || null,
    [dataSourceQuery.data, selectedId]
  );

  const handleCreate = async (values: DataSourceFormValues) => {
    let parsedConnectionInfo: Record<string, unknown>;
    try {
      parsedConnectionInfo = JSON.parse(values.connection_info) as Record<string, unknown>;
    } catch {
      message.error("连接信息必须是合法 JSON");
      return;
    }

    createMutation.mutate({
      name: values.name,
      source_type: values.source_type,
      description: values.description,
      connection_info: parsedConnectionInfo
    });
  };

  return (
    <div className="page-shell">
      <PageIntro
        title="数据源管理"
        subtitle="维护 CSV / Excel / Parquet / API / 数据库接入信息。当前前端支持列表、创建与 schema 预览。"
        extra={
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setDrawerOpen(true)}>
            新建数据源
          </Button>
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} xl={16}>
          <Card bordered={false} title="数据源列表">
            <Table<DataSourceRead>
              rowKey="id"
              loading={dataSourceQuery.isLoading}
              columns={columns}
              dataSource={dataSourceQuery.data || []}
              pagination={{ pageSize: 8 }}
              onRow={(record) => ({
                onClick: () => setSelectedId(record.id)
              })}
            />
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="Schema / 连接详情">
            {selectedSource ? (
              <Space direction="vertical" size={16} style={{ width: "100%" }}>
                <div>
                  <Typography.Text strong>{selectedSource.name}</Typography.Text>
                  <br />
                  <Typography.Text type="secondary">{selectedSource.source_type}</Typography.Text>
                </div>
                <div>
                  <Typography.Text strong>Connection Info</Typography.Text>
                  <JsonBlock value={selectedSource.connection_info} />
                </div>
                <div>
                  <Typography.Text strong>Schema Info</Typography.Text>
                  <JsonBlock value={selectedSource.schema_info || { message: "后端尚未写入 schema_info" }} />
                </div>
              </Space>
            ) : (
              <Typography.Text type="secondary">点击左侧数据源行查看详情。</Typography.Text>
            )}
          </Card>
        </Col>
      </Row>

      <Drawer title="创建数据源" width={520} open={drawerOpen} onClose={() => setDrawerOpen(false)} destroyOnHidden>
        <Form<DataSourceFormValues>
          form={form}
          layout="vertical"
          initialValues={{
            source_type: "csv",
            connection_info: JSON.stringify({ path: "E:/DataAgent/runtime/inputs/example.csv" }, null, 2)
          }}
          onFinish={handleCreate}
        >
          <Form.Item label="名称" name="name" rules={[{ required: true, message: "请输入数据源名称" }]}>
            <Input placeholder="客户主数据" />
          </Form.Item>
          <Form.Item label="类型" name="source_type" rules={[{ required: true, message: "请选择数据源类型" }]}>
            <Select options={sourceTypeOptions} />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input.TextArea rows={3} placeholder="描述数据来源、用途、更新周期" />
          </Form.Item>
          <Form.Item label="连接信息 JSON" name="connection_info" rules={[{ required: true, message: "请输入连接信息 JSON" }]}>
            <Input.TextArea rows={12} spellCheck={false} />
          </Form.Item>
          <Button type="primary" htmlType="submit" block loading={createMutation.isPending}>
            保存数据源
          </Button>
        </Form>
      </Drawer>
    </div>
  );
}
