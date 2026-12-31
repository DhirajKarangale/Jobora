import { BarChart3 } from "lucide-react";
import { PageHeader } from "@/components/PageLayout";

export function AnalyticsHeader() {
  return (
    <PageHeader
      title="Analytics"
      description="Track job discovery volume, pipeline conversion, portal performance, and application trends."
      icon={BarChart3}
    />
  );
}
