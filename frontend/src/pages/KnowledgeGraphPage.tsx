import { Alert, Card, Col, Input, Row, Space, Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { SimpleGraphCanvas, type GraphEdge, type GraphNode } from "@/components/graph/SimpleGraphCanvas";
import { MetricCard } from "@/components/common/MetricCard";
import { PageIntro } from "@/components/common/PageIntro";
import { listCleaningTasks } from "@/services/api/cleaning";
import { listDataSources } from "@/services/api/dataSources";
import { listRules } from "@/services/api/rules";
import type { CleaningTaskSummary, DataSourceRead, RuleVersionRead } from "@/types/api";
import { formatDateTime } from "@/utils/format";

export function KnowledgeGraphPage() {
  const [keyword, setKeyword] = useState("");

  const dataSourceQuery = useQuery({
    queryKey: ["data-sources"],
    queryFn: listDataSources
  });
  const ruleQuery = useQuery({
    queryKey: ["rules"],
    queryFn: listRules
  });
  const taskQuery = useQuery({
    queryKey: ["cleaning", "tasks"],
    queryFn: listCleaningTasks
  });

  const dataSources = dataSourceQuery.data || [];
  const activeRules = (ruleQuery.data || []).filter((item) => item.is_active);
  const tasks = taskQuery.data || [];

  const visibleDataSources = dataSources.filter((item) =>
    item.name.toLowerCase().includes(keyword.toLowerCase())
  );
  const visibleRules = activeRules.filter((item) =>
    item.rule_name.toLowerCase().includes(keyword.toLowerCase())
  );
  const visibleTasks = tasks.filter((item) => item.id.toLowerCase().includes(keyword.toLowerCase()));

  const graphNodes = useMemo<GraphNode[]>(() => {
    const nodes: GraphNode[] = [
      {
        id: "graph-core",
        label: "GraphRAG / Neo4j",
        type: "system",
        x: 470,
        y: 210,
        description: "规则、数据源、任务案例的统一知识中枢"
      }
    ];

    visibleDataSources.slice(0, 4).forEach((item, index) => {
      nodes.push({
        id: `ds-${item.id}`,
        label: item.name,
        type: "dataset",
        x: 140,
        y: 90 + index * 90,
        description: item.source_type
      });
    });

    visibleRules.slice(0, 4).forEach((item, index) => {
      nodes.push({
        id: `rule-${item.id}`,
        label: `${item.rule_name} v${item.version}`,
        type: "rule",
        x: 470,
        y: 50 + index * 70,
        description: item.rule_type
      });
    });

    visibleTasks.slice(0, 4).forEach((item, index) => {
      nodes.push({
        id: `task-${item.id}`,
        label: item.id.slice(0, 8),
        type: "task",
        x: 800,
        y: 90 + index * 90,
        description: item.workflow_name
      });
    });

    return nodes;
  }, [visibleDataSources, visibleRules, visibleTasks]);

  const graphEdges = useMemo<GraphEdge[]>(() => {
    const edges: GraphEdge[] = [];
    visibleDataSources.slice(0, 4).forEach((item) => {
      edges.push({
        source: `ds-${item.id}`,
        target: "graph-core",
        label: "schema"
      });
    });
    visibleRules.slice(0, 4).forEach((item) => {
      edges.push({
        source: `rule-${item.id}`,
        target: "graph-core",
        label: "rule"
      });
    });
    visibleTasks.slice(0, 4).forEach((item) => {
      edges.push({
        source: `task-${item.id}`,
        target: "graph-core",
        label: "case"
      });
    });
    return edges;
  }, [visibleDataSources, visibleRules, visibleTasks]);

  const columns: ColumnsType<DataSourceRead | RuleVersionRead | CleaningTaskSummary> = [
    {
      title: "名称 / 标识",
      key: "name",
      render: (_value, record) =>
        "name" in record ? record.name : "rule_name" in record ? record.rule_name : record.id
    },
    {
      title: "类型",
      key: "type",
      render: (_value, record) =>
        "source_type" in record ? record.source_type : "rule_type" in record ? record.rule_type : record.workflow_name
    },
    {
      title: "时间",
      key: "time",
      render: (_value, record) => ("updated_at" in record ? formatDateTime(record.updated_at) : formatDateTime(record.created_at))
    }
  ];

  return (
    <div className="page-shell">
      <PageIntro title="知识图谱浏览" subtitle="前端先用业务实体拼出图谱视图，后续可无缝切换为 Neo4j 查询结果。" />

      <Alert
        showIcon
        type="info"
        style={{ marginBottom: 16 }}
        message="当前为图谱前端组合视图"
        description="现阶段后端尚未开放 Neo4j 图查询 API，因此页面先基于数据源、活跃规则和任务案例组合出知识结构；待后端补接口后可直接替换数据源。"
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} md={8}>
          <MetricCard title="数据源节点" value={visibleDataSources.length} />
        </Col>
        <Col xs={24} md={8}>
          <MetricCard title="活跃规则节点" value={visibleRules.length} />
        </Col>
        <Col xs={24} md={8}>
          <MetricCard title="任务案例节点" value={visibleTasks.length} />
        </Col>
      </Row>

      <Card bordered={false} style={{ marginTop: 16 }}>
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Input.Search
            placeholder="搜索数据源 / 规则 / 任务"
            allowClear
            onSearch={(value) => setKeyword(value)}
            onChange={(event) => setKeyword(event.target.value)}
          />
          <SimpleGraphCanvas nodes={graphNodes} edges={graphEdges} />
        </Space>
      </Card>

      <Row gutter={[16, 16]} style={{ marginTop: 4 }}>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="数据源实体">
            <Table<DataSourceRead> rowKey="id" columns={columns as ColumnsType<DataSourceRead>} dataSource={visibleDataSources.slice(0, 6)} pagination={false} size="small" />
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="活跃规则实体">
            <Table<RuleVersionRead> rowKey="id" columns={columns as ColumnsType<RuleVersionRead>} dataSource={visibleRules.slice(0, 6)} pagination={false} size="small" />
          </Card>
        </Col>
        <Col xs={24} xl={8}>
          <Card bordered={false} title="任务案例实体">
            <Table<CleaningTaskSummary> rowKey="id" columns={columns as ColumnsType<CleaningTaskSummary>} dataSource={visibleTasks.slice(0, 6)} pagination={false} size="small" />
          </Card>
        </Col>
      </Row>
    </div>
  );
}
