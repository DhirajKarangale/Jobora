import { BarChart3 } from "lucide-react";
import { PageHeader } from "@/components/PageLayout";

export function AnalyticsHeader() {
  return (
    <PageHeader
      title="Analytics"
      description="Monitor job scraping metrics and your application progress over time."
      icon={BarChart3}
    />
  );
}
