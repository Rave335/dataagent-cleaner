import type { ReactNode } from "react";

interface PageIntroProps {
  title: string;
  subtitle?: string;
  extra?: ReactNode;
}

export function PageIntro({ title, subtitle, extra }: PageIntroProps) {
  return (
    <div className="page-header">
      <div>
        <div className="page-title">{title}</div>
        {subtitle ? <div className="page-subtitle">{subtitle}</div> : null}
      </div>
      {extra ? <div>{extra}</div> : null}
    </div>
  );
}
