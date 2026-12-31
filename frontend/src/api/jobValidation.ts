import { useMutation } from "@tanstack/react-query";
import { api } from "./queries";
import { ENDPOINTS } from "./constants";
import type { JobValidationResult } from "@/types";

export interface ValidateJobRequestPayload {
  jobRecordId?: string;
  jobUrl?: string;
  portalApplyLink?: string;
  websiteApplyLink?: string;
  jobId?: string;
  externalJobId?: string;
  company?: string;
  role?: string;
  sourceName?: string;
  jdText?: string;
  employmentType?: string;
  salary?: string;
  requireLiveCheck?: boolean;
  runAiEvaluation?: boolean;
  deterministicOnly?: boolean;
}

export async function validateJobRequest(
  payload: ValidateJobRequestPayload
): Promise<JobValidationResult> {
  const response = await api.post<JobValidationResult>(ENDPOINTS.JOB_VALIDATE, payload);
  return response.data;
}

export function useValidateJob() {
  return useMutation<JobValidationResult, Error, ValidateJobRequestPayload>({
    mutationFn: validateJobRequest,
  });
}
