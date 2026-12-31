import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch, fetchBlobUrl } from "../config";
import { useToast } from "../context/ToastContext";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import "./../styles/Check.css";

const ScanPreview = ({ scanId }) => {
  const [src, setSrc] = useState(null);

  useEffect(() => {
    let active = true;
    let objectUrl = null;
    fetchBlobUrl(`/api/scans/${scanId}/artifact/original`)
      .then((url) => {
        if (active) {
          objectUrl = url;
          setSrc(url);
        } else {
          URL.revokeObjectURL(url);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [scanId]);

  if (!src) return null;
  return <img src={src} alt="Scan Preview" style={{ width: "160px", borderRadius: "8px", marginTop: "10px" }} />;
};

const Check = () => {
  const { addToast } = useToast();
  const [reports, setReports] = useState([]);
  const [modelMode, setModelMode] = useState("ensemble");
  const [runningId, setRunningId] = useState(null);
  const [error, setError] = useState(null);
  const navigate = useNavigate();

  const fetchPendingScans = async () => {
    try {
      const response = await apiFetch("/api/pending-scans");
      if (response.ok) {
        const data = await response.json();
        setReports(data);
      }
    } catch (err) {
      console.error("Failed to fetch pending scans", err);
      setError("Could not load pending scans from backend.");
    }
  };

  useEffect(() => {
    fetchPendingScans();
  }, []);

  const handleDelete = async (scanId) => {
    setError(null);
    try {
      const response = await apiFetch(`/api/scans/${scanId}`, {
        method: "DELETE",
      });
      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        setError(errData.error || "Failed to delete scan.");
        return;
      }
      setReports((prev) => prev.filter((r) => r.id !== scanId));
      addToast(`Scan #${scanId} deleted.`, "success");
    } catch (err) {
      setError("Failed to delete scan: " + err.message);
      addToast("Failed to delete scan.", "error");
    }
  };

  const handleTest = async (report) => {
    setRunningId(report.id);
    setError(null);
    try {
      const response = await apiFetch("/run-test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ scanId: report.id, modelMode }),
      });

      const result = await response.json();
      if (!response.ok || result.error) {
        setError(result.error || "Inference failed.");
        return;
      }

      localStorage.setItem("finalReportScanId", String(result.scanId));
      localStorage.setItem("finalReport", result.output || "");
      localStorage.setItem("finalReportPdfUrl", result.pdfUrl || "");
      localStorage.setItem("finalReportTimestamp", result.timestamp || "");
      localStorage.setItem("finalReportPatientId", String(report.patientId));
      navigate(`/final-report?scanId=${result.scanId}`);
    } catch (err) {
      setError("Failed to connect to backend: " + err.message);
    } finally {
      setRunningId(null);
    }
  };

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Pending Scan Queue</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: "12px", marginBottom: "20px", flexWrap: "wrap" }}>
            <label htmlFor="queue-model-select" style={{ fontWeight: 600, color: "#105c70" }}>
              AI Detection Pipeline:
            </label>
            <select
              id="queue-model-select"
              value={modelMode}
              onChange={(e) => setModelMode(e.target.value)}
              disabled={runningId !== null}
              style={{
                padding: "8px 12px",
                borderRadius: "8px",
                border: "1px solid #cbd5e1",
                minWidth: "280px",
              }}
            >
              <option value="ensemble">Ensemble: ResNet-50 (512px) + DenseNet-121 (224px)</option>
              <option value="resnet50">ResNet-50 (512x512, high-res)</option>
              <option value="densenet121">DenseNet-121 (224x224, baseline)</option>
            </select>
          </div>

          {error && (
            <div style={{ padding: "12px 16px", background: "#fee2e2", color: "#991b1b", borderRadius: "8px", marginBottom: "16px" }}>
              {error}
            </div>
          )}

          {reports.length === 0 ? (
            <p>No pending scans in queue. Upload a scan in Report Scan.</p>
          ) : (
            reports.map((report) => (
              <div key={report.id} className="report-card">
                <div style={{ display: "flex", justifyContent: "space-between", gap: "16px", flexWrap: "wrap" }}>
                  <div>
                    <p><strong>Scan #:</strong> {report.id} &nbsp;|&nbsp; <strong>Patient ID:</strong> {report.patientId}</p>
                    <p><strong>Name:</strong> {report.patientName}</p>
                    <p><strong>Age / Gender:</strong> {report.age ?? "N/A"} / {report.gender}</p>
                    <p><strong>Exam Date:</strong> {report.examDate}</p>
                    <p><strong>Doctor:</strong> {report.doctorName}</p>
                    <p><strong>File:</strong> {report.scanFile}</p>
                  </div>
                  <ScanPreview scanId={report.id} />
                </div>

                <div style={{ marginTop: "12px" }}>
                  <button
                    className="delete-btn"
                    onClick={() => handleDelete(report.id)}
                    disabled={runningId !== null}
                  >
                    Delete Report
                  </button>
                  <button
                    className="test-btn"
                    onClick={() => handleTest(report)}
                    disabled={runningId !== null}
                  >
                    {runningId === report.id ? "Running Grad-CAM++ Analysis..." : "Start Testing"}
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default Check;
