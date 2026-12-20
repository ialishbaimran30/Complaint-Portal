const destinations = { "/dashboard": "Dashboard", "/my-complaints": "My Complaints", "/updates": "Updates" };

export function complaintReturn(from) {
  if (typeof from === "string") {
    const path = from.split("?")[0];
    if (Object.hasOwn(destinations, path)) return { path: from, label: destinations[path] };
  }
  return { path: "/my-complaints", label: "My Complaints" };
}
