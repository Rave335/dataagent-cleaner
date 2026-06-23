import { Card, Statistic, Typography } from "antd";

interface MetricCardProps {
  title: string;
  value: string | number;
  suffix?: string | number;
  helper?: string;
}

export function MetricCard({ title, value, suffix, helper }: MetricCardProps) {
  return (
    <Card className="metric-card" bordered={false}>
      <Statistic title={title} value={value} suffix={suffix} />
      {helper ? (
        <Typography.Text type="secondary" className="metric-card-helper">
          {helper}
        </Typography.Text>
      ) : null}
    </Card>
  );
}
