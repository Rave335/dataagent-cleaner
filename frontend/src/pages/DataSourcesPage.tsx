import { PlusOutlined } from "@ant-design/icons";
import { Button, Card, Col, Drawer, Form, Input, InputNumber, Row, Select, Space, Table, Typography, message } from "antd";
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

const fileSourceTypes = new Set(["csv", "excel", "parquet", "lake"]);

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
  source_path?: string;
  connection_host?: string;
  connection_port?: number | null;
  database?: string;
  table_name?: string;
  api_url?: string;
}

export function DataSourcesPage() {
  const queryClient = useQueryClient();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [form] = Form.useForm<DataSourceFormValues>();
  const sourceType = Form.useWatch("source_type", form) || "csv";

  const dataSourceQuery = useQuery({
    queryKey: ["data-sources"],
    queryFn: listDataSources,
    refetchInterval: 10000,
    staleTime: 15000,
    placeholderData: []
  });

  const createMutation = useMutation({
    mutationFn: (payload: DataSourceCreatePayload) => createDataSource(payload),
    onSuccess: () => {
      message.success("数据源创建成功");
      queryClient.invalidateQueries({ queryKey: ["data-sources"] });
      setDrawerOpen(false);
      form.resetFields();
      form.setFieldsValue({ source_type: "csv" });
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
    const connectionInfo: Record<string, unknown> = {};
    const normalizedSourceType = values.source_type.trim();

    if (fileSourceTypes.has(normalizedSourceType)) {
      if (!values.source_path?.trim()) {
        message.error("请选择或填写本地文件路径");
        return;
      }
      connectionInfo.path = values.source_path.trim();
    }

    if (normalizedSourceType === "database") {
      if (!values.connection_host?.trim() || !values.database?.trim()) {
        message.error("数据库类型需要填写主机和数据库名");
        return;
      }
      connectionInfo.host = values.connection_host.trim();
      connectionInfo.port = values.connection_port || undefined;
      connectionInfo.database = values.database.trim();
      if (values.table_name?.trim()) {
        connectionInfo.table = values.table_name.trim();
      }
    }

    if (normalizedSourceType === "api") {
      if (!values.api_url?.trim()) {
        message.error("API 类型需要填写接口地址");
        return;
      }
      connectionInfo.url = values.api_url.trim();
    }

    createMutation.mutate({
      name: values.name.trim(),
      source_type: normalizedSourceType,
      description: values.description?.trim(),
      connection_info: connectionInfo
    });
  };

  return (
    <div className="page-shell">
      <PageIntro
        title="数据源管理"
        subtitle="维护 CSV / Excel / Parquet / API / 数据库接入信息。当前支持列表、创建与 schema 预览。"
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
              loading={dataSourceQuery.isFetching && !dataSourceQuery.data}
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

      <Drawer title="创建数据源" width={560} open={drawerOpen} onClose={() => setDrawerOpen(false)} destroyOnHidden>
        <Form<DataSourceFormValues>
          form={form}
          layout="vertical"
          initialValues={{
            source_type: "csv"
          }}
          onFinish={handleCreate}
        >
          <Form.Item label="名称" name="name" rules={[{ required: true, message: "请输入数据源名称" }]}>
            <Input placeholder="客户主数据" />
          </Form.Item>
          <Form.Item label="类型" name="source_type" rules={[{ required: true, message: "请选择数据源类型" }]}>
            <Select
              options={sourceTypeOptions}
              onChange={() => {
                form.setFieldsValue({
                  source_path: undefined,
                  connection_host: undefined,
                  connection_port: undefined,
                  database: undefined,
                  table_name: undefined,
                  api_url: undefined
                });
              }}
            />
          </Form.Item>
          <Form.Item label="描述" name="description">
            <Input.TextArea rows={3} placeholder="描述数据来源、用途、更新周期" />
          </Form.Item>

          {fileSourceTypes.has(sourceType) ? (
            <>
              <Form.Item
                label="文件路径"
                name="source_path"
                rules={[{ required: true, message: "请输入本地文件路径" }]}
                extra="浏览器不能直接读取完整本地路径，请手动填写可被后端进程访问的绝对路径。"
              >
                <Input placeholder="E:/DataAgent/runtime/inputs/example.csv" />
              </Form.Item>
            </>
          ) : null}

          {sourceType === "database" ? (
            <>
              <Form.Item label="连接主机" name="connection_host" rules={[{ required: true, message: "请输入数据库主机" }]}>
                <Input placeholder="127.0.0.1 / postgres / mysql.example.com" />
              </Form.Item>
              <Form.Item label="连接端口" name="connection_port">
                <InputNumber style={{ width: "100%" }} min={1} max={65535} placeholder="5432" />
              </Form.Item>
              <Form.Item label="数据库名" name="database" rules={[{ required: true, message: "请输入数据库名" }]}>
                <Input placeholder="dataclean" />
              </Form.Item>
              <Form.Item label="表名" name="table_name">
                <Input placeholder="customer_profile" />
              </Form.Item>
            </>
          ) : null}

          {sourceType === "api" ? (
            <Form.Item label="API 地址" name="api_url" rules={[{ required: true, message: "请输入 API 地址" }]}>
              <Input placeholder="https://api.example.com/data" />
            </Form.Item>
          ) : null}

          <Button type="primary" htmlType="submit" block loading={createMutation.isPending}>
            保存数据源
          </Button>
        </Form>
      </Drawer>
    </div>
  );
}
