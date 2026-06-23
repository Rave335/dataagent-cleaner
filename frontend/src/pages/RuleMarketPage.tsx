import { CopyOutlined, ImportOutlined } from "@ant-design/icons";
import { Button, Card, Col, Row, Space, Tag, Typography, message } from "antd";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { PageIntro } from "@/components/common/PageIntro";
import { RULE_TEMPLATES } from "@/constants/ruleTemplates";
import { importRuleYaml } from "@/services/api/rules";
import { getErrorMessage } from "@/utils/errors";

export function RuleMarketPage() {
  const queryClient = useQueryClient();

  const importMutation = useMutation({
    mutationFn: (yaml: string) => importRuleYaml(yaml),
    onSuccess: () => {
      message.success("模板已导入规则库");
      queryClient.invalidateQueries({ queryKey: ["rules"] });
    },
    onError: (error) => {
      message.error(getErrorMessage(error));
    }
  });

  return (
    <div className="page-shell">
      <PageIntro title="规则模板市场" subtitle="预置常用规则模板，支持复制 YAML 或一键导入后端规则版本库。" />
      <Row gutter={[16, 16]}>
        {RULE_TEMPLATES.map((template) => (
          <Col xs={24} md={12} xl={6} key={template.key}>
            <Card bordered={false} title={template.name}>
              <Space direction="vertical" size={12} style={{ width: "100%" }}>
                <Tag color="blue">{template.category}</Tag>
                <Typography.Paragraph type="secondary">{template.description}</Typography.Paragraph>
                <Typography.Paragraph className="code-preview">
                  <pre>{template.yaml}</pre>
                </Typography.Paragraph>
                <Space>
                  <Button
                    icon={<CopyOutlined />}
                    onClick={async () => {
                      await navigator.clipboard.writeText(template.yaml);
                      message.success("YAML 已复制");
                    }}
                  >
                    复制
                  </Button>
                  <Button
                    type="primary"
                    icon={<ImportOutlined />}
                    loading={importMutation.isPending}
                    onClick={() => importMutation.mutate(template.yaml)}
                  >
                    导入
                  </Button>
                </Space>
              </Space>
            </Card>
          </Col>
        ))}
      </Row>
    </div>
  );
}
