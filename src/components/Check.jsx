import React, { useEffect, useRef, useState } from "react";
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

const STATUS_BADGE = {
  queued: { label: "Queued", bg: "#e0f2fe", color: "#0369a1" },
  running: { label: "Running on GPU...", bg: "#fef3c7", color: "#92400e" },
  completed: { label: "Complete", bg: "#dcfce7", color: "#166534" },
  failed: { label: "Failed", bg: "#fee2e2", color: "#991b1b" },
};

const Check = () => {
  const { addToast } = useToast();
  const [reports, setReports] = useState([]);
  const [modelMode, setModelMode] = useState("ensemble");
  const [jobStates, setJobStates] = useState({}); // { [scanId]: { jobId, status, error } }
  const [error, setError] = useState(null);
  const navigate = useNavigate();
  const timersRef = useRef({});
  const isMountedRef = useRef(true);

  const fetchPendingScans = async () => {
    try {
      const response = await apiFetch("/api/pending-scans");
      if (response.ok) {
        setReports(await response.json());
      }
    } catch (err) {
      console.error("Failed to fetch pending scans", err);
      setError("Could not load pending scans from backend.");
    }
  };

  useEffect(() => {
    isMountedRef.current = true;
    const timers = timersRef.current;
    fetchPendingScans();
    return () => {
      isMountedRef.current = false;
      Object.values(timers).forEach((t) => clearInterval(t));
    };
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

  const enqueueOne = async (report, autoNavigate = true) => {
    setError(null);
    try {
      const res = await apiFetch(`/api/scans/${report.id}/enqueue`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ modelMode }),
      });
      const job = await res.json();
      if (!res.ok) {
        setError(job.error || "Could not enqueue scan.");
        addToast(job.error || "Failed to queue scan.", "error");
        return;
      }

      setJobStates((prev) => ({
        ...prev,
        [report.id]: { jobId: job.jobId, status: job.status },
      }));

      if (timersRef.current[report.id]) clearInterval(timersRef.current[report.id]);
      timersRef.current[report.id] = setInterval(async () => {
        try {
          const poll = await apiFetch(`/api/jobs/${job.jobId}`);
          if (!poll.ok) return;
          const statusData = await poll.json();
          if (!isMountedRef.current) return;

          setJobStates((prev) => ({
            ...prev,
            [report.id]: {
              jobId: statusData.jobId,
              status: statusData.status,
              error: statusData.error,
            },
          }));

          if (statusData.status === "completed") {
            clearInterval(timersRef.current[report.id]);
            delete timersRef.current[report.id];
            addToast(`Scan #${report.id} analyzed (${statusData.result?.primaryDiagnosis || "done"}).`, "success");
            setReports((prev) => prev.filter((r) => r.id !== report.id));
            if (autoNavigate) {
              localStorage.setItem("finalReportScanId", String(report.id));
              navigate(`/final-report?scanId=${report.id}`);
            }
          } else if (statusData.status === "failed") {
            clearInterval(timersRef.current[report.id]);
            delete timersRef.current[report.id];
            setError(statusData.error || `Scan #${report.id} failed.`);
            addToast(`Scan #${report.id} failed.`, "error");
          }
        } catch {
          // transient poll failure; retry on next interval
        }
      }, 650);
    } catch (err) {
      setError("Failed to connect to backend: " + err.message);
    }
  };

  const handleAnalyzeAll = async () => {
    const idleScans = reports.filter((r) => {
      const st = jobStates[r.id]?.status;
      return st !== "queued" && st !== "running";
    });
    if (idleScans.length === 0) return;
    addToast(`Enqueuing ${idleScans.length} scan(s) for background analysis...`, "info");
    for (const report of idleScans) {
      await enqueueOne(report, false);
    }
  };

  const anyActive = Object.values(jobStates).some(
    (j) => j.status === "queued" || j.status === "running"
  );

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
            {reports.length > 1 && (
              <button
                type="button"
                className="test-btn"
                onClick={handleAnalyzeAll}
                disabled={anyActive}
                style={{ marginLeft: 0, backgroundColor: "#0f766e" }}
              >
                Analyze All Pending ({reports.length})
              </button>
            )}
          </div>

          {error && (
            <div style={{ padding: "12px 16px", background: "#fee2e2", color: "#991b1b", borderRadius: "8px", marginBottom: "16px" }}>
              {error}
            </div>
          )}

          {reports.length === 0 ? (
            <p>No pending scans in queue. Upload a scan in Report Scan.</p>
          ) : (
            reports.map((report) => {
              const job = jobStates[report.id];
              const isBusy = job?.status === "queued" || job?.status === "running";
              const badge = job ? STATUS_BADGE[job.status] : null;
              return (
                <div key={report.id} className="report-card">
                  <div style={{ display: "flex", justifyContent: "space-between", gap: "16px", flexWrap: "wrap" }}>
                    <div>
                      <p>
                        <strong>Scan #:</strong> {report.id} &nbsp;|&nbsp; <strong>Patient ID:</strong> {report.patientId}{" "}
                        {badge && (
                          <span
                            style={{
                              marginLeft: "8px",
                              padding: "2px 9px",
                              borderRadius: "999px",
                              fontSize: "0.76rem",
                              fontWeight: 600,
                              background: badge.bg,
                              color: badge.color,
                            }}
                          >
                            {badge.label}
                          </span>
                        )}
                      </p>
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
                      disabled={isBusy}
                    >
                      Delete Report
                    </button>
                    <button
                      className="test-btn"
                      onClick={() => enqueueOne(report, true)}
                      disabled={isBusy}
                    >
                      {isBusy ? badge?.label || "Processing..." : "Start Testing"}
                    </button>
                  </div>
                </div>
              );
            })
          )}
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default Check;
