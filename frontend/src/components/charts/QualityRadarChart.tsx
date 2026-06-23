import { Card, Empty } from "antd";
import ReactECharts from "echarts-for-react";

import type { QualityReportRead } from "@/types/api";

interface QualityRadarChartProps {
  report?: QualityReportRead | null;
}

export function QualityRadarChart({ report }: QualityRadarChartProps) {
  if (!report) {
    return (
      <Card title="质量雷达" bordered={false}>
        <Empty description="暂无质量报告" />
      </Card>
    );
  }

  const option = {
    tooltip: {},
    radar: {
      indicator: [
        { name: "综合", max: 100 },
        { name: "完整性", max: 100 },
        { name: "一致性", max: 100 },
        { name: "准确性", max: 100 }
      ],
      radius: 80
    },
    series: [
      {
        type: "radar",
        data: [
          {
            value: [
              report.overall_score || 0,
              report.completeness_score || 0,
              report.consistency_score || 0,
              report.accuracy_score || 0
            ],
            areaStyle: {
              color: "rgba(37, 99, 235, 0.2)"
            },
            lineStyle: {
              color: "#2563eb"
            }
          }
        ]
      }
    ]
  };

  return (
    <Card title="质量雷达" bordered={false}>
      <ReactECharts option={option} style={{ height: 240 }} />
    </Card>
  );
}
