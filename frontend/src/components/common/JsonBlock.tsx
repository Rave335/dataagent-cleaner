import { Typography } from "antd";

interface JsonBlockProps {
  value: unknown;
  minHeight?: number;
}

export function JsonBlock({ value, minHeight = 160 }: JsonBlockProps) {
  return (
    <Typography.Paragraph
      className="json-block"
      style={{ minHeight }}
      copyable={{
        text: JSON.stringify(value, null, 2)
      }}
    >
      <pre>{JSON.stringify(value, null, 2)}</pre>
    </Typography.Paragraph>
  );
}
