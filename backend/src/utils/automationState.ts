import { EventEmitter } from "node:events";

export interface ProcessState {
  jobsScraped: number;
  jobsAutoApplied: number;
  isRunning: boolean;
}

const processStateEvents = new EventEmitter();
processStateEvents.setMaxListeners(100);

let totalJobsScraped = 0;
let totalJobsAutoApplied = 0;
let isProcessStarted = false;

function emitProcessState() {
  processStateEvents.emit("change", getProcessState());
}

export function onProcessStateChange(listener: (state: ProcessState) => void): () => void {
  processStateEvents.on("change", listener);
  return () => {
    processStateEvents.off("change", listener);
  };
}

export function incrementJobsScraped(count: number = 1) {
  totalJobsScraped += count;
  emitProcessState();
}

export function incrementJobsAutoApplied(count: number = 1) {
  totalJobsAutoApplied += count;
  emitProcessState();
}

export function setProcessStarted(status: boolean) {
  if (isProcessStarted === status) return;
  isProcessStarted = status;
  emitProcessState();
}

export function resetProcessState() {
  totalJobsScraped = 0;
  totalJobsAutoApplied = 0;
  isProcessStarted = true;
  emitProcessState();
}

export function getProcessState(): ProcessState {
  return {
    jobsScraped: totalJobsScraped,
    jobsAutoApplied: totalJobsAutoApplied,
    isRunning: isProcessStarted,
  };
}
