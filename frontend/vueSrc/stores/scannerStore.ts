/**
 * Scanner Store
 *
 * Manages scanner job state, triggering, and monitoring.
 */

import { defineStore } from "pinia";
import { ref, computed } from "vue";

export interface ScannerJob {
  name: string;
  status: string;
  type: string;
  created_at: string;
  completed_at?: string;
  duration?: string;
}

export interface ScannerStatus {
  is_running: boolean;
  running_jobs: ScannerJob[];
  total_scanner_jobs: number;
}

export interface JobDetails extends ScannerJob {
  namespace?: string;
  image?: string;
  active_pods?: number;
  succeeded_pods?: number;
  failed_pods?: number;
}

export interface JobLogs {
  [podName: string]: string;
}

const API_BASE = "/api/scanner";

/** The gateway refused the request. The message is ready for the user. */
export class ScannerAccessError extends Error {}

const RELOAD_FLAG = "scanner-login-reload";

/**
 * Call the scanner API.
 *
 * The gateway does the login (SecurityPolicy in enack8s-app-config) and keeps
 * the session in a cookie, so this code handles no token. With the
 * X-Requested-With header, the gateway answers 401 when there is no session,
 * and does not redirect to a login page that fetch() cannot show. A full
 * reload of the page then starts the login.
 */
async function scannerFetch(path: string, init: RequestInit = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { ...init.headers, "X-Requested-With": "XMLHttpRequest" },
  });

  if (response.status === 401) {
    // Reload one time only. A second 401 means that the login did not work.
    if (!sessionStorage.getItem(RELOAD_FLAG)) {
      sessionStorage.setItem(RELOAD_FLAG, "1");
      window.location.reload();
      await new Promise(() => {}); // the page is going away
    }
    throw new ScannerAccessError("The login failed. Reload the page.");
  }
  if (response.status === 403) {
    throw new ScannerAccessError(
      "Your account is not allowed to use the scanner.",
    );
  }
  sessionStorage.removeItem(RELOAD_FLAG);
  return response;
}

export const useScannerStore = defineStore("scanner", () => {
  const username = ref<string | null>(null);
  const status = ref<ScannerStatus | null>(null);
  const jobs = ref<ScannerJob[]>([]);
  const selectedJob = ref<JobDetails | null>(null);
  const selectedJobLogs = ref<JobLogs>({});
  const loading = ref(false);
  const error = ref<string | null>(null);

  const isRunning = computed(() => status.value?.is_running ?? false);
  const hasJobs = computed(() => jobs.value.length > 0);

  /**
   * Fetch the name of the logged-in user. It also starts the login when
   * there is no session, so call it first.
   */
  async function fetchUser() {
    const response = await scannerFetch("/me");
    if (!response.ok) {
      throw new Error(`Failed to fetch user: ${response.statusText}`);
    }
    username.value = (await response.json()).username;
  }

  /**
   * Trigger a new scanner job
   */
  async function triggerScanner() {
    loading.value = true;
    error.value = null;

    try {
      const response = await scannerFetch("/trigger", { method: "POST" });

      if (!response.ok) {
        throw new Error(`Failed to trigger scanner: ${response.statusText}`);
      }

      const data = await response.json();

      // Refresh status after triggering
      await fetchStatus();

      return data;
    } catch (err) {
      error.value = err instanceof Error ? err.message : "Unknown error";
      throw err;
    } finally {
      loading.value = false;
    }
  }

  /**
   * Fetch scanner status
   */
  async function fetchStatus() {
    loading.value = true;
    error.value = null;

    try {
      const response = await scannerFetch("/status");

      if (!response.ok) {
        throw new Error(`Failed to fetch status: ${response.statusText}`);
      }

      status.value = await response.json();
    } catch (err) {
      error.value = err instanceof Error ? err.message : "Unknown error";
      throw err;
    } finally {
      loading.value = false;
    }
  }

  /**
   * Fetch list of jobs
   */
  async function fetchJobs(jobType?: string, limit = 50) {
    loading.value = true;
    error.value = null;

    try {
      const params = new URLSearchParams();
      if (jobType) params.append("job_type", jobType);
      params.append("limit", limit.toString());

      const response = await scannerFetch(`/jobs?${params}`);

      if (!response.ok) {
        throw new Error(`Failed to fetch jobs: ${response.statusText}`);
      }

      const data = await response.json();
      jobs.value = data.jobs || [];
    } catch (err) {
      error.value = err instanceof Error ? err.message : "Unknown error";
      throw err;
    } finally {
      loading.value = false;
    }
  }

  /**
   * Fetch job details
   */
  async function fetchJobDetails(jobName: string) {
    loading.value = true;
    error.value = null;

    try {
      const response = await scannerFetch(`/jobs/${jobName}`);

      if (!response.ok) {
        throw new Error(`Failed to fetch job details: ${response.statusText}`);
      }

      const data = await response.json();
      selectedJob.value = data.job;
    } catch (err) {
      error.value = err instanceof Error ? err.message : "Unknown error";
      throw err;
    } finally {
      loading.value = false;
    }
  }

  /**
   * Fetch job logs
   */
  async function fetchJobLogs(jobName: string, tailLines = 100) {
    loading.value = true;
    error.value = null;

    try {
      const response = await scannerFetch(
        `/jobs/${jobName}/logs?tail_lines=${tailLines}`,
      );

      if (!response.ok) {
        throw new Error(`Failed to fetch job logs: ${response.statusText}`);
      }

      const data = await response.json();
      selectedJobLogs.value = data.logs || {};
    } catch (err) {
      error.value = err instanceof Error ? err.message : "Unknown error";
      throw err;
    } finally {
      loading.value = false;
    }
  }

  /**
   * Clear selected job
   */
  function clearSelectedJob() {
    selectedJob.value = null;
    selectedJobLogs.value = {};
  }

  /**
   * Clear error
   */
  function clearError() {
    error.value = null;
  }

  return {
    // State
    username,
    status,
    jobs,
    selectedJob,
    selectedJobLogs,
    loading,
    error,

    // Computed
    isRunning,
    hasJobs,

    // Actions
    fetchUser,
    triggerScanner,
    fetchStatus,
    fetchJobs,
    fetchJobDetails,
    fetchJobLogs,
    clearSelectedJob,
    clearError,
  };
});
