import { useQuery } from "@tanstack/react-query";
import { getAnalytics } from "@/lib/api/analytics";

/** Dashboard, Analytics and the segment filters share this one request. */
export function useAnalytics() {
  return useQuery({
    queryKey: ["analytics"],
    queryFn: getAnalytics,
    retry: false,
    staleTime: 30_000,
  });
}

/** The segment labels that really exist in the customer data. */
export function useSegments(): string[] {
  const { data } = useAnalytics();
  return (data?.charts.segment_distribution ?? []).map((s) => s.name.toLowerCase()).sort();
}
