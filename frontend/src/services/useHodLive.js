import { useStaffLive } from "./useAdminLive.js";

export function useHodLive(onChange) {
  return useStaffLive("hod", onChange);
}
