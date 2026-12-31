import React, { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch, fetchBlobUrl } from "../config";
import { useToast } from "../context/ToastContext";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import "./../styles/History.css";

const History = () => {
  const { addToast } = useToast();
  const [reports, setReports] = useState([]);
  const [query, setQuery] = useState("");
  const [modelFilter, setModelFilter] = useState("all");
  const [rerunningId, setRerunningId] = useState(null);
  const [error, setError] = useState(null);
  const navigate = useNavigate();

  const fetchHistory = useCallback(async () => {
    try {
      const params = new URLSearchParams();
      if (query.trim()) params.set("q", query.trim());
      if (modelFilter !== "all") params.set("modelMode", modelFilter);
      const qs = params.toString() ? `?${params.toString()}` : "";

      const response = await apiFetch(`/api/history${qs}`);
      if (response.ok) {
        setReports(await response.json());
        setError(null);
      } else {
        setError("Failed to fetch report history.");
      }
    } catch (err) {
      console.error("Failed to fetch history", err);
      setError("Error connecting to backend.");
    }
  }, [query, modelFilter]);

  useEffect(() => {
    const timer = setTimeout(fetchHistory, 180);
    return () => clearTimeout(timer);
  }, [fetchHistory]);

  const handleDownloadPdf = async (report) => {
    try {
      const blobUrl = await fetchBlobUrl(report.pdfUrl);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = `RespiGuard_Report_${report.patientId}_scan${report.id}.pdf`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
    } catch (err) {
      setError("Could not download PDF: " + err.message);
    }
  };

  const handleRerun = async (report) => {
    setRerunningId(report.id);
    setError(null);
    try {
      const res = await apiFetch("/run-test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scanId: report.id, modelMode: "ensemble" }),
      });
      const data = await res.json();
      if (!res.ok || data.error) {
        setError(data.error || "Re-analysis failed.");
        return;
      }
      navigate(`/final-report?scanId=${report.id}`);
    } catch (err) {
      setError("Re-analysis failed: " + err.message);
    } finally {
      setRerunningId(null);
    }
  };

  const handleDelete = async (scanId) => {
    try {
      const res = await apiFetch(`/api/scans/${scanId}`, {
        method: "DELETE",
      });
      if (res.ok) {
        setReports((prev) => prev.filter((r) => r.id !== scanId));
        addToast(`Scan #${scanId} deleted.`, "success");
      } else {
        setError("Failed to delete scan record.");
        addToast("Failed to delete scan.", "error");
      }
    } catch (err) {
      setError("Error deleting scan: " + err.message);
    }
  };

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "20px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Report History</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          <div style={{ display: "flex", gap: "12px", marginBottom: "16px", flexWrap: "wrap" }}>
            <input
              type="text"
              placeholder="Search patient ID, name, finding, or doctor..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              style={{
                flex: 1,
                minWidth: "240px",
                padding: "10px 14px",
                borderRadius: "8px",
                border: "1px solid #cbd5e1",
                fontSize: "14px",
              }}
            />
            <select
              value={modelFilter}
              onChange={(e) => setModelFilter(e.target.value)}
              style={{
                padding: "10px 14px",
                borderRadius: "8px",
                border: "1px solid #cbd5e1",
                fontSize: "14px",
              }}
            >
              <option value="all">All Models</option>
              <option value="ensemble">Ensemble (ResNet-50 + DenseNet-121)</option>
              <option value="resnet50">ResNet-50 (512px)</option>
              <option value="densenet121">DenseNet-121 (224px)</option>
              <option value="legacy">Legacy</option>
            </select>
          </div>

          {error && (
            <div style={{ padding: "12px 16px", background: "#fee2e2", color: "#991b1b", borderRadius: "8px", marginBottom: "16px" }}>
              {error}
            </div>
          )}

          <div style={{ overflowX: "auto" }}>
            <table className="history-table">
              <thead>
                <tr>
                  <th>Patient ID</th>
                  <th>Name</th>
                  <th>Age / Gender</th>
                  <th>Date</th>
                  <th>Primary Finding</th>
                  <th>Confidence</th>
                  <th>Model / Boxes</th>
                  <th>Review</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {reports.length === 0 ? (
                  <tr>
                    <td colSpan="9" style={{ textAlign: "center" }}>No matching completed reports found</td>
                  </tr>
                ) : (
                  reports.map((report) => {
                    const rvMap = {
                      confirmed: ["Confirmed", "#dcfce7", "#166534"],
                      false_positive: ["False Pos.", "#fee2e2", "#991b1b"],
                      follow_up: ["Follow-Up", "#fef3c7", "#92400e"],
                      pending: ["Pending", "#f1f5f9", "#475569"],
                    };
                    const [rvLabel, rvBg, rvFg] = rvMap[report.reviewStatus || "pending"] || rvMap.pending;
                    return (
                    <tr key={report.id}>
                      <td>{report.patientId}</td>
                      <td>{report.patientName}</td>
                      <td>{report.age ?? "N/A"} / {report.gender}</td>
                      <td>{report.examDate}</td>
                      <td><strong>{report.primaryDiagnosis || "—"}</strong></td>
                      <td>
                        {typeof report.confidenceScore === "number" && report.confidenceScore > 0
                          ? `${(report.confidenceScore * 100).toFixed(1)}%`
                          : "—"}
                      </td>
                      <td style={{ fontSize: "0.85rem" }}>
                        {report.modelMode}
                        {report.boxCount > 0 ? ` · ${report.boxCount} boxes` : ""}
                      </td>
                      <td>
                        <span
                          style={{
                            background: rvBg,
                            color: rvFg,
                            padding: "3px 8px",
                            borderRadius: "999px",
                            fontSize: "0.78rem",
                            fontWeight: 600,
                            whiteSpace: "nowrap",
                          }}
                        >
                          {rvLabel}
                        </span>
                      </td>
                      <td>
                        <div style={{ display: "flex", gap: "6px", justifyContent: "center", flexWrap: "wrap" }}>
                          <button
                            type="button"
                            onClick={() => navigate(`/final-report?scanId=${report.id}`)}
                            style={{ background: "#105c70", color: "#fff", border: "none", padding: "6px 10px", borderRadius: "6px", cursor: "pointer", fontSize: "0.8rem" }}
                          >
                            View
                          </button>
                          {report.patientScanCount >= 2 && (
                            <button
                              type="button"
                              onClick={() => navigate(`/compare?patientId=${report.patientId}`)}
                              style={{ background: "#0f766e", color: "#fff", border: "none", padding: "6px 10px", borderRadius: "6px", cursor: "pointer", fontSize: "0.8rem" }}
                            >
                              Compare
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleRerun(report)}
                            disabled={rerunningId !== null}
                            style={{ background: "#0284c7", color: "#fff", border: "none", padding: "6px 10px", borderRadius: "6px", cursor: "pointer", fontSize: "0.8rem" }}
                          >
                            {rerunningId === report.id ? "Running..." : "Re-run"}
                          </button>
                          {report.hasPdf && (
                            <button
                              type="button"
                              onClick={() => handleDownloadPdf(report)}
                              style={{ background: "#16a34a", color: "#fff", border: "none", padding: "6px 10px", borderRadius: "6px", cursor: "pointer", fontSize: "0.8rem" }}
                            >
                              PDF
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => handleDelete(report.id)}
                            disabled={rerunningId !== null}
                            style={{ background: "#dc2626", color: "#fff", border: "none", padding: "6px 10px", borderRadius: "6px", cursor: "pointer", fontSize: "0.8rem" }}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default History;
