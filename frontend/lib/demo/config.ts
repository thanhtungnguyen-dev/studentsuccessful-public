/** Public portfolio edition: the fictional browser-local workspace is enabled by default.
 * An explicitly configured local backend can opt out with NEXT_PUBLIC_DEMO_MODE=false.
 */
export function isDemoModeEnabled(): boolean {
  const flag = process.env.NEXT_PUBLIC_DEMO_MODE;
  return flag !== "false" && flag !== "0";
}

export const DEMO_STORAGE_KEY = "studentsuccessful_demo_workspace_v2";
export const DEMO_API_STORAGE_KEY = "studentsuccessful_demo_api_state_v2";
export const DEMO_SESSION_STORAGE_KEY = "studentsuccessful_demo_authenticated_v1";
