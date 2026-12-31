import React, { useEffect, useState } from "react";
import { API_BASE, apiFetch, fetchBlobUrl } from "../config";
import { useDoctorName } from "../hooks/useDoctorName";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import XRayViewer from "./XRayViewer";
import "./../styles/TestLab.css";

const TestLab = () => {
  const doctorUsername = useDoctorName();

  const [modelMode, setModelMode] = useState("ensemble");
  const [modelStatus, setModelStatus] = useState(null);
  const [viewMode, setViewMode] = useState("composite");
  const [selectedSlug, setSelectedSlug] = useState(null);
  const [loading, setLoading] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetch(`${API_BASE}/api/health`)
      .then((r) => r.json())
      .then((data) => setModelStatus(data.modelStatus))
      .catch(() => {});
  }, []);

  const runTest = async (e) => {
    e.preventDefault();
    setLoading(true);
    setResult(null);
    setError(null);

    try {
      const response = await apiFetch(
        `/api/random-test?modelMode=${encodeURIComponent(modelMode)}`
      );
      const data = await response.json();
      if (!response.ok) {
        throw new Error(data.error || "Failed to run test. Make sure backend is running.");
      }
      setResult(data);
      setSelectedSlug(null);
      setViewMode("composite");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const handleDownloadPdf = async () => {
    if (!result?.pdfUrl) return;
    try {
      const blobUrl = await fetchBlobUrl(result.pdfUrl);
      const a = document.createElement("a");
      a.href = blobUrl;
      a.download = `RespiGuard_${result.reportUid || "testlab"}.pdf`;
      a.click();
      setTimeout(() => URL.revokeObjectURL(blobUrl), 5000);
    } catch (err) {
      setError("Could not download PDF: " + err.message);
    }
  };

  const handleSelectFinding = (slug) => {
    setSelectedSlug((prev) => {
      const next = prev === slug ? null : slug;
      if (next && viewMode === "composite") {
        setViewMode("heatmap");
      }
      return next;
    });
  };

  const selectedDet = (result?.detections || []).find((d) => d.slug === selectedSlug);
  const displayedImage = selectedDet
    ? (viewMode === "annotated" ? selectedDet.annotatedImage : selectedDet.heatmapImage) ||
      selectedDet.heatmapImage ||
      selectedDet.annotatedImage ||
      result?.compositeImage
    : result?.[
        viewMode === "annotated"
          ? "annotatedImage"
          : viewMode === "heatmap"
          ? "heatmapImage"
          : "compositeImage"
      ] || result?.imageData;

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Test Lab - Dr. {doctorUsername}</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          <form className="testlab-form" onSubmit={runTest}>
            <div className="form-section">
              <h3>Explainable AI Detection Pipeline</h3>
              <p style={{ color: "#105c70", marginBottom: "6px" }}>
                Hardware:{" "}
                <strong>
                  {modelStatus ? `${modelStatus.deviceName} (${modelStatus.device.toUpperCase()})` : "Checking backend..."}
                </strong>
              </p>
              <p style={{ color: "#105c70", marginBottom: "14px" }}>
                Localization:{" "}
                <strong>
                  {modelStatus?.supervisedDetector === "active"
                    ? `Supervised Detector (${modelStatus.supervisedDetectorCheckpoint}) + Grad-CAM++`
                    : "Grad-CAM++ Heatmaps + Contour Bounding Boxes"}
                </strong>{" "}
                &nbsp;|&nbsp; Dataset: VinDr-CXR Test Split (3,000 images)
              </p>

              <label htmlFor="model-mode-select" style={{ display: "block", color: "#105c70", fontWeight: 600, marginBottom: "8px" }}>
                Select Model Mode (compare baseline vs upgraded ensemble):
              </label>
              <select
                id="model-mode-select"
                value={modelMode}
                onChange={(e) => setModelMode(e.target.value)}
                disabled={loading}
                style={{
                  width: "100%",
                  padding: "12px",
                  borderRadius: "10px",
                  border: "1px solid #cbd5e1",
                  fontSize: "15px",
                  marginBottom: "16px",
                }}
              >
                <option value="ensemble">Dual-Model Ensemble: ResNet-50 (512px) + DenseNet-121 (224px)</option>
                <option value="resnet50">ResNet-50 (512x512, high-res VinDr cohort)</option>
                <option value="densenet121">DenseNet-121 (224x224, multi-cohort baseline)</option>
                {(() => {
                  const vitMode = (modelStatus?.availableModes || []).find((m) => m.id === "vit");
                  const vitReady = Boolean(vitMode?.available);
                  return (
                    <option value="vit" disabled={!vitReady}>
                      {vitReady
                        ? vitMode.label
                        : "Vision Transformer / Swin (not configured — set VIT_MODEL_NAME)"}
                    </option>
                  );
                })()}
              </select>

              <button type="submit" className="submit-btn" disabled={loading}>
                {loading ? "Running Inference & Grad-CAM++ Localization..." : "Test AI Model on Random VinDr-CXR Scan"}
              </button>
              {error && <p className="error-text">{error}</p>}
            </div>
          </form>

          {result && !loading && (
            <div className="results-container" style={{ gridTemplateColumns: "1.35fr 1fr" }}>
              <div className="result-card">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "10px", flexWrap: "wrap", marginBottom: "12px" }}>
                  <h3 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>
                    Analyzed Scan ({result.imageName})
                  </h3>
                  <div style={{ display: "flex", gap: "6px", flexWrap: "wrap" }}>
                    {[
                      ["composite", "Side-by-Side"],
                      ["annotated", "Bounding Boxes"],
                      ["heatmap", "Heatmap"],
                    ].map(([key, label]) => {
                      const disabled = Boolean(selectedDet && key === "composite");
                      return (
                        <button
                          key={key}
                          type="button"
                          onClick={() => setViewMode(key)}
                          disabled={disabled}
                          style={{
                            padding: "5px 10px",
                            borderRadius: "6px",
                            border: "1px solid #105c70",
                            background: viewMode === key ? "#105c70" : "#ffffff",
                            color: viewMode === key ? "#ffffff" : "#105c70",
                            cursor: disabled ? "not-allowed" : "pointer",
                            opacity: disabled ? 0.45 : 1,
                            fontSize: "0.82rem",
                          }}
                        >
                          {label}
                        </button>
                      );
                    })}
                  </div>
                </div>

                {result.detections && result.detections.some((d) => d.heatmapImage) && (
                  <div style={{ display: "flex", alignItems: "center", gap: "6px", marginBottom: "10px", flexWrap: "wrap" }}>
                    <span style={{ fontSize: "0.78rem", fontWeight: 600, color: "#475569" }}>
                      Isolate:
                    </span>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedSlug(null);
                        setViewMode("composite");
                      }}
                      style={{
                        padding: "3px 9px",
                        borderRadius: "999px",
                        border: "1px solid #0284c7",
                        background: !selectedSlug ? "#0284c7" : "#f0f9ff",
                        color: !selectedSlug ? "#ffffff" : "#0369a1",
                        cursor: "pointer",
                        fontSize: "0.76rem",
                        fontWeight: 600,
                      }}
                    >
                      All Findings
                    </button>
                    {result.detections.map((det, idx) => {
                      if (!det.heatmapImage) return null;
                      const isActive = selectedSlug === det.slug;
                      return (
                        <button
                          key={det.slug || idx}
                          type="button"
                          onClick={() => handleSelectFinding(det.slug)}
                          style={{
                            padding: "3px 9px",
                            borderRadius: "999px",
                            border: "1px solid #0f766e",
                            background: isActive ? "#0f766e" : "#f0fdfa",
                            color: isActive ? "#ffffff" : "#0f766e",
                            cursor: "pointer",
                            fontSize: "0.76rem",
                            fontWeight: 600,
                          }}
                        >
                          {det.disease}
                        </button>
                      );
                    })}
                  </div>
                )}

                <div style={{ display: "flex", flexWrap: "wrap", gap: "8px", marginBottom: "12px" }}>
                  <span style={{ background: "#dcfce7", color: "#166534", padding: "4px 10px", borderRadius: "999px", fontSize: "0.8rem", fontWeight: 600 }}>
                    {result.modelLabel}
                  </span>
                  <span style={{ background: "#e0f2fe", color: "#0369a1", padding: "4px 10px", borderRadius: "999px", fontSize: "0.8rem", fontWeight: 600 }}>
                    {result.device} · {result.inferenceMs} ms
                  </span>
                  <span style={{ background: "#fef3c7", color: "#92400e", padding: "4px 10px", borderRadius: "999px", fontSize: "0.8rem", fontWeight: 600 }}>
                    {result.boxCount} bounding boxes
                  </span>
                </div>

                <div className="image-wrapper">
                  <XRayViewer src={displayedImage} alt="Chest Scan with Grad-CAM++ Localization" />
                </div>

                {result.pdfUrl && (
                  <button
                    type="button"
                    onClick={handleDownloadPdf}
                    className="submit-btn"
                    style={{ marginTop: "14px", backgroundColor: "#16a34a", fontSize: "15px", padding: "10px 16px" }}
                  >
                    Download Structured PDF Report
                  </button>
                )}
              </div>

              <div className="result-card">
                <h3>Detection & Localization Results</h3>
                {result.detections && result.detections.length > 0 ? (
                  <div className="detections-list">
                    {result.detections
                      .slice()
                      .sort((a, b) => b.confidence - a.confidence)
                      .map((det, index) => {
                        const isActive = det.slug && selectedSlug === det.slug;
                        const canIsolate = Boolean(det.slug && det.heatmapImage);
                        return (
                        <div
                          key={index}
                          className="detection-item"
                          onClick={() => canIsolate && handleSelectFinding(det.slug)}
                          style={{
                            cursor: canIsolate ? "pointer" : "default",
                            borderColor: isActive ? "#0f766e" : undefined,
                            backgroundColor: isActive ? "#f0fdfa" : undefined,
                            boxShadow: isActive ? "0 0 0 2px rgba(15, 118, 110, 0.25)" : undefined,
                          }}
                        >
                          <div className="detection-header">
                            <span className="disease-name">
                              {det.disease}
                              {det.borderline ? " (borderline)" : ""}
                            </span>
                            <span className="confidence-score">{(det.confidence * 100).toFixed(1)}%</span>
                          </div>
                          <div className="progress-bar-bg">
                            <div
                              className="progress-bar-fill"
                              style={{
                                width: `${det.confidence * 100}%`,
                                backgroundColor:
                                  det.confidence >= 0.75
                                    ? "#ef4444"
                                    : det.confidence >= 0.5
                                    ? "#f59e0b"
                                    : "#3b82f6",
                              }}
                            />
                          </div>
                          <p style={{ margin: "8px 0 4px 0", fontSize: "0.8rem", color: "#334155" }}>
                            <strong>Region:</strong> {det.location}
                          </p>
                          {det.modelScores && (
                            <p style={{ margin: "2px 0", fontSize: "0.78rem", color: "#475569" }}>
                              <strong>Agreement:</strong>{" "}
                              {Object.entries(det.modelScores)
                                .map(([k, v]) => `${k}: ${(v * 100).toFixed(1)}%`)
                                .join(" · ")}
                            </p>
                          )}
                          {det.bboxes && det.bboxes.length > 0 && (
                            <p style={{ margin: "2px 0 6px 0", fontSize: "0.78rem", color: "#0f766e" }}>
                              <strong>Boxes:</strong>{" "}
                              {det.bboxes.map((b) => `[${b.x1},${b.y1},${b.x2},${b.y2}]`).join(", ")}
                            </p>
                          )}
                          {det.recommendations && det.recommendations.length > 0 && (
                            <ul style={{ margin: "6px 0 0 0", paddingLeft: "18px", color: "#64748b", fontSize: "0.82rem" }}>
                              {det.recommendations.map((rec, i) => (
                                <li key={i}>{rec}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                        );
                      })}
                  </div>
                ) : (
                  <div className="no-findings">
                    <div className="check-icon">✓</div>
                    <p>No abnormalities exceeded the calibrated 50% threshold.</p>
                    <p className="confidence-text">Clear Screening Output</p>
                  </div>
                )}

                <div className="report-summary">
                  <h4>AI Impression</h4>
                  <p className="summary-text">
                    {(result.output.split("IMPRESSION:")[1]?.split("RECOMMENDATIONS:")[0] || "No summary available.")
                      .replace(/=/g, "")
                      .trim()}
                  </p>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default TestLab;
