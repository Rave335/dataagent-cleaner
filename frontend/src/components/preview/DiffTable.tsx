import { Alert, Card, Col, Empty, Row, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";

import { stringifyValue } from "@/utils/format";

type TableRow = Record<string, unknown> & { __rowKey: string };

interface DiffTableProps {
  beforeRows: Array<Record<string, unknown>>;
  afterRows?: Array<Record<string, unknown>>;
}

function buildRows(rows: Array<Record<string, unknown>>): TableRow[] {
  return rows.map((item, index) => ({
    __rowKey: `row-${index}`,
    ...item
  }));
}

function buildColumns(rows: TableRow[], compareRows?: TableRow[]): ColumnsType<TableRow> {
  const keys = new Set<string>();
  rows.forEach((row) => Object.keys(row).forEach((key) => key !== "__rowKey" && keys.add(key)));
  compareRows?.forEach((row) => Object.keys(row).forEach((key) => key !== "__rowKey" && keys.add(key)));

  return Array.from(keys).map((key) => ({
    title: key,
    dataIndex: key,
    key,
    ellipsis: true,
    render: (value: unknown, _record, index) => {
      const changed = compareRows ? compareRows[index]?.[key] !== value : false;
      return (
        <div className={changed ? "diff-cell" : undefined}>
          <Typography.Text>{stringifyValue(value)}</Typography.Text>
        </div>
      );
    }
  }));
}

export function DiffTable({ beforeRows, afterRows }: DiffTableProps) {
  const beforeData = buildRows(beforeRows);
  const afterData = buildRows(afterRows || []);
  const beforeColumns = buildColumns(beforeData, afterData);
  const afterColumns = buildColumns(afterData, beforeData);

  return (
    <Row gutter={[16, 16]}>
      <Col xs={24} xl={12}>
        <Card title="原始样本" bordered={false}>
          <Table<TableRow>
            rowKey="__rowKey"
            size="small"
            columns={beforeColumns}
            dataSource={beforeData}
            pagination={false}
            scroll={{ x: "max-content", y: 360 }}
          />
        </Card>
      </Col>
      <Col xs={24} xl={12}>
        <Card title="清洗后样本" bordered={false}>
          {afterRows && afterRows.length > 0 ? (
            <Table<TableRow>
              rowKey="__rowKey"
              size="small"
              columns={afterColumns}
              dataSource={afterData}
              pagination={false}
              scroll={{ x: "max-content", y: 360 }}
            />
          ) : (
            <>
              <Alert
                type="info"
                showIcon
                message="当前后端 preview 接口尚未返回清洗后样本"
                description="页面已预留真 diff 视图，后端补充 sample_output 后可直接高亮变更单元格。"
              />
              <Empty style={{ marginTop: 32 }} description="等待后端返回 preview diff 数据" />
            </>
          )}
        </Card>
      </Col>
    </Row>
  );
}
