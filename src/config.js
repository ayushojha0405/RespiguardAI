export const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:5000";

export const getAuthHeaders = (extra = {}) => {
  const token = localStorage.getItem("token");
  return token
    ? { ...extra, Authorization: `Bearer ${token}` }
    : { ...extra };
};

export const stripDoctorPrefix = (name = "") =>
  String(name).replace(/^Dr\.\s*/i, "").trim();

export const getCachedDoctorName = () => {
  const cached = localStorage.getItem("doctorFullName");
  const fallback = localStorage.getItem("doctorUsername") || "Doctor";
  return stripDoctorPrefix(cached || fallback) || "Doctor";
};

export const setCachedDoctorName = (fullname) => {
  if (fullname) {
    localStorage.setItem("doctorFullName", fullname);
  }
};

export const clearSession = () => {
  localStorage.removeItem("token");
  localStorage.removeItem("doctorUsername");
  localStorage.removeItem("doctorFullName");
  localStorage.removeItem("userRole");
  localStorage.removeItem("finalReport");
  localStorage.removeItem("finalReportPdfUrl");
  localStorage.removeItem("finalReportTimestamp");
  localStorage.removeItem("finalReportPatientId");
  localStorage.removeItem("finalReportScanId");
  localStorage.removeItem("finalReportComposite");
  localStorage.removeItem("finalReportAnnotated");
  localStorage.removeItem("finalReportHeatmap");
  localStorage.removeItem("finalReportMeta");
};

export const apiFetch = async (pathOrUrl, options = {}) => {
  const url = pathOrUrl.startsWith("http") ? pathOrUrl : `${API_BASE}${pathOrUrl}`;
  const headers = getAuthHeaders(options.headers || {});
  const res = await fetch(url, { ...options, headers });

  if (res.status === 401 && !options.skipAuthRedirect) {
    clearSession();
    if (window.location.pathname !== "/login") {
      window.location.assign("/login");
    }
    throw new Error("Session expired. Please sign in again.");
  }

  return res;
};

export const fetchBlobUrl = async (pathOrUrl) => {
  const res = await apiFetch(pathOrUrl);
  if (!res.ok) {
    throw new Error(`Failed to fetch artifact (${res.status})`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
};
