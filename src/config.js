export const API_BASE = process.env.REACT_APP_API_BASE || "http://localhost:5000";

export const getAuthHeaders = (extra = {}) => {
  const token = localStorage.getItem("token");
  return token
    ? { ...extra, Authorization: `Bearer ${token}` }
    : { ...extra };
};

export const clearSession = () => {
  localStorage.removeItem("token");
  localStorage.removeItem("doctorUsername");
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

export const fetchBlobUrl = async (pathOrUrl) => {
  const url = pathOrUrl.startsWith("http") ? pathOrUrl : `${API_BASE}${pathOrUrl}`;
  const res = await fetch(url, { headers: getAuthHeaders() });
  if (!res.ok) {
    throw new Error(`Failed to fetch artifact (${res.status})`);
  }
  const blob = await res.blob();
  return URL.createObjectURL(blob);
};
