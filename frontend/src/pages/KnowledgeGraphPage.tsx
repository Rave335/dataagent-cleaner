import { Alert, Card, Col, Empty, Input, Row, Space, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { SearchOutlined, NodeIndexOutlined, ApartmentOutlined } from "@ant-design/icons";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { SimpleGraphCanvas, type GraphEdge, type GraphNode } from "@/components/graph/SimpleGraphCanvas";
import { PageIntro } from "@/components/common/PageIntro";
import { searchKnowledge, listGraphFields, listGraphRules, listGraphCases } from "@/services/api/knowledge";
import type { GraphNodeItem, KnowledgeContextItem } from "@/types/api";

const { Text } = Typography;

export function KnowledgeGraphPage() {
  const [keyword, setKeyword] = useState("");
  const [searchKeyword, setSearchKeyword] = useState("");

  const searchQuery = useQuery({
    queryKey: ["knowledge", "search", searchKeyword],
    queryFn: () => searchKnowledge(searchKeyword || "数据清洗"),
    enabled: Boolean(searchKeyword.trim()),
    staleTime: 30_000
  });

  const fieldsQuery = useQuery({
    queryKey: ["knowledge", "graph-fields"],
    queryFn: () => listGraphFields(),
    staleTime: 30_000,
    placeholderData: []
  });

  const rulesQuery = useQuery({
    queryKey: ["knowledge", "graph-rules"],
    queryFn: () => listGraphRules(),
    staleTime: 30_000,
    placeholderData: []
  });

  const casesQuery = useQuery({
    queryKey: ["knowledge", "graph-cases"],
    queryFn: () => listGraphCases(),
    staleTime: 30_000,
    placeholderData: []
  });

  const searchResult = searchQuery.data;
  const fieldNodes = fieldsQuery.data || [];
  const ruleNodes = rulesQuery.data || [];
  const caseNodes = casesQuery.data || [];

  const filteredFields = fieldNodes.filter(
    (item) =>
      !keyword ||
      String(item.properties?.name || "").toLowerCase().includes(keyword.toLowerCase()),
  );
  const filteredRules = ruleNodes.filter(
    (item) =>
      !keyword ||
      String(item.properties?.name || "").toLowerCase().includes(keyword.toLowerCase()),
  );
  const filteredCases = caseNodes.filter(
    (item) =>
      !keyword ||
      String(item.properties?.summary || item.properties?.task_id || "")
        .toLowerCase()
        .includes(keyword.toLowerCase()),
  );

  const graphNodes = useMemo<GraphNode[]>(() => {
    const nodes: GraphNode[] = [
      {
        id: "graph-core",
        label: "GraphRAG / Neo4j",
        type: "system",
        x: 470,
        y: 210,
        description: "规则、字段、清洗案例的统一知识中枢",
      },
    ];

    filteredFields.slice(0, 5).forEach((item, index) => {
      nodes.push({
        id: `field-${item.properties?.id || index}`,
        label: String(item.properties?.name || item.properties?.id || `字段${index + 1}`),
        type: "dataset",
        x: 140,
        y: 70 + index * 90,
        description: item.properties?.semantic_type
          ? `语义类型: ${item.properties.semantic_type}`
          : "数据字段",
      });
    });

    filteredRules.slice(0, 5).forEach((item, index) => {
      nodes.push({
        id: `rule-${item.properties?.id || index}`,
        label: String(item.properties?.name || item.properties?.id || `规则${index + 1}`),
        type: "rule",
        x: 470,
        y: 50 + index * 70,
        description: `类型: ${item.properties?.type || "未知"}`,
      });
    });

    filteredCases.slice(0, 5).forEach((item, index) => {
      nodes.push({
        id: `case-${item.properties?.id || index}`,
        label: String(item.properties?.task_id || item.properties?.id || `案例${index + 1}`).slice(
          0,
          12,
        ),
        type: "task",
        x: 800,
        y: 70 + index * 90,
        description: String(item.properties?.summary || "").slice(0, 60),
      });
    });

    return nodes;
  }, [filteredFields, filteredRules, filteredCases]);

  const graphEdges = useMemo<GraphEdge[]>(() => {
    const edges: GraphEdge[] = [];
    filteredFields.slice(0, 5).forEach((_item, index) => {
      edges.push({ source: `field-${index}`, target: "graph-core", label: "HAS_FIELD" });
    });
    filteredRules.slice(0, 5).forEach((_item, index) => {
      edges.push({ source: `rule-${index}`, target: "graph-core", label: "APPLIES_TO" });
    });
    filteredCases.slice(0, 5).forEach((_item, index) => {
      edges.push({ source: `case-${index}`, target: "graph-core", label: "TOUCHED" });
    });
    return edges;
  }, [filteredFields, filteredRules, filteredCases]);

  const contextColumns: ColumnsType<KnowledgeContextItem> = [
    { title: "来源", dataIndex: "source", key: "source", width: 80, render: (s: string) => <Tag>{s}</Tag> },
    { title: "内容", dataIndex: "content", key: "content", ellipsis: true },
    {
      title: "相关度",
      dataIndex: "score",
      key: "score",
      width: 80,
      render: (v: number) => (v != null ? v.toFixed(2) : "-"),
    },
  ];

  const nodeColumns: ColumnsType<GraphNodeItem> = [
    {
      title: "标签",
      dataIndex: "labels",
      key: "labels",
      width: 120,
      render: (labels: string[]) => labels?.map((l) => <Tag key={l}>{l}</Tag>),
    },
    {
      title: "名称",
      key: "name",
      render: (_: unknown, record: GraphNodeItem) =>
        String(record.properties?.name || record.properties?.id || record.properties?.summary || "-"),
    },
    {
      title: "类型",
      key: "type",
      width: 100,
      render: (_: unknown, record: GraphNodeItem) =>
        record.properties?.type || record.properties?.semantic_type || "-",
    },
  ];

  const totalNodeCount = fieldNodes.length + ruleNodes.length + caseNodes.length;
  const degraded = searchResult?.degraded || false;

  return (
    <div className="page-shell">
      <PageIntro
        title="知识图谱浏览"
        subtitle="基于 Neo4j + Chroma 的 GraphRAG 混合检索，探索字段、规则与清洗案例之间的关联关系。"
      />

      {degraded && (
        <Alert
          showIcon
          type="warning"
          style={{ marginBottom: 16 }}
          message="基础设施不可用"
          description="Neo4j 和 Chroma 当前未运行，图谱数据为空。启动 Docker 基础设施后将展示真实图数据。"
        />
      )}

      <Row gutter={[16, 16]}>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <div style={{ textAlign: "center" }}>
              <NodeIndexOutlined style={{ fontSize: 28, color: "#1677ff" }} />
              <div style={{ fontSize: 24, fontWeight: 600, marginTop: 8 }}>{totalNodeCount}</div>
              <Text type="secondary">图谱节点总数</Text>
            </div>
          </Card>
        </Col>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <div style={{ textAlign: "center" }}>
              <div style={{ fontSize: 24, fontWeight: 600, color: "#52c41a" }}>
                {fieldNodes.length}
              </div>
              <Text type="secondary">Field 节点</Text>
            </div>
          </Card>
        </Col>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <div style={{ textAlign: "center" }}>
              <div style={{ fontSize: 24, fontWeight: 600, color: "#fa8c16" }}>
                {ruleNodes.length}
              </div>
              <Text type="secondary">Rule 节点</Text>
            </div>
          </Card>
        </Col>
        <Col xs={24} md={6}>
          <Card bordered={false}>
            <div style={{ textAlign: "center" }}>
              <div style={{ fontSize: 24, fontWeight: 600, color: "#722ed1" }}>
                {caseNodes.length}
              </div>
              <Text type="secondary">Case 节点</Text>
            </div>
          </Card>
        </Col>
      </Row>

      <Card bordered={false} style={{ marginTop: 16 }}>
        <Space direction="vertical" size={16} style={{ width: "100%" }}>
          <Input.Search
            prefix={<SearchOutlined />}
            placeholder="GraphRAG 语义搜索 — 输入「邮箱去重」「手机号脱敏」等关键词"
            allowClear
            enterButton="检索"
            size="large"
            loading={searchQuery.isFetching}
            onSearch={(value) => setSearchKeyword(value)}
            onChange={(event) => {
              if (!event.target.value) setSearchKeyword("");
            }}
          />

          {searchResult ? (
            <>
              <Row gutter={12}>
                <Col>
                  <Text type="secondary">
                    查询扩展:{" "}
                    {searchResult.generated_queries.map((q, i) => (
                      <Tag key={i} style={{ marginBottom: 4 }}>
                        {q}
                      </Tag>
                    ))}
                  </Text>
                </Col>
              </Row>

              <Card
                size="small"
                title={`检索结果 (${searchResult.reranked_context.length} 条)`}
                style={{ background: "#fafafa" }}
              >
                {searchResult.reranked_context.length > 0 ? (
                  <Table<KnowledgeContextItem>
                    rowKey={(record, index) => `${record.source}-${index}`}
                    columns={contextColumns}
                    dataSource={searchResult.reranked_context}
                    pagination={false}
                    size="small"
                  />
                ) : (
                  <Empty description="未检索到相关知识（Neo4j / Chroma 未启动或知识库为空）" />
                )}
              </Card>
            </>
          ) : (
            <Card size="small" style={{ background: "#fafafa" }}>
              <Empty description="输入关键词开始 GraphRAG 语义检索" />
            </Card>
          )}
        </Space>
      </Card>

      <Row gutter={[16, 16]} style={{ marginTop: 16 }}>
        <Col xs={24} xl={12}>
          <Card bordered={false} title={<><ApartmentOutlined /> 知识图谱</>}>
            <Space direction="vertical" size={12} style={{ width: "100%" }}>
              <Input
                placeholder="过滤节点名称..."
                allowClear
                value={keyword}
                onChange={(event) => setKeyword(event.target.value)}
              />
              {graphNodes.length > 1 ? (
                <SimpleGraphCanvas nodes={graphNodes} edges={graphEdges} />
              ) : (
                <Empty description="图谱数据为空，启动 Neo4j 后将展示实体关系图" />
              )}
            </Space>
          </Card>
        </Col>

        <Col xs={24} xl={12}>
          <Row gutter={[0, 16]}>
            <Col span={24}>
              <Card
                bordered={false}
                size="small"
                title={`Field 字段 (${filteredFields.length})`}
                extra={
                  <Text type="secondary">
                    {fieldsQuery.isFetching ? "加载中..." : fieldsQuery.isError ? "加载失败" : ""}
                  </Text>
                }
              >
                <Table<GraphNodeItem>
                  rowKey={(record) => String(record.properties?.id || Math.random())}
                  columns={nodeColumns}
                  dataSource={filteredFields.slice(0, 8)}
                  pagination={false}
                  size="small"
                  locale={{ emptyText: "无字段数据" }}
                />
              </Card>
            </Col>
            <Col span={24}>
              <Card
                bordered={false}
                size="small"
                title={`Rule 规则 (${filteredRules.length})`}
                extra={
                  <Text type="secondary">
                    {rulesQuery.isFetching ? "加载中..." : rulesQuery.isError ? "加载失败" : ""}
                  </Text>
                }
              >
                <Table<GraphNodeItem>
                  rowKey={(record) => String(record.properties?.id || Math.random())}
                  columns={nodeColumns}
                  dataSource={filteredRules.slice(0, 8)}
                  pagination={false}
                  size="small"
                  locale={{ emptyText: "无规则数据" }}
                />
              </Card>
            </Col>
            <Col span={24}>
              <Card
                bordered={false}
                size="small"
                title={`Case 案例 (${filteredCases.length})`}
                extra={
                  <Text type="secondary">
                    {casesQuery.isFetching ? "加载中..." : casesQuery.isError ? "加载失败" : ""}
                  </Text>
                }
              >
                <Table<GraphNodeItem>
                  rowKey={(record) => String(record.properties?.id || Math.random())}
                  columns={nodeColumns}
                  dataSource={filteredCases.slice(0, 8)}
                  pagination={false}
                  size="small"
                  locale={{ emptyText: "无案例数据" }}
                />
              </Card>
            </Col>
          </Row>
        </Col>
      </Row>
    </div>
  );
}
