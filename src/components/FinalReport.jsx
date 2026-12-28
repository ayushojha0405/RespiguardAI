import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { API_BASE, fetchBlobUrl, getAuthHeaders } from "../config";
import Footer from "./Footer";
import Sidebar from "./Sidebar";

const FinalReport = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const scanIdParam = searchParams.get("scanId") || localStorage.getItem("finalReportScanId");

  const [scan, setScan] = useState(null);
  const [viewTab, setViewTab] = useState("composite");
  const [blobUrls, setBlobUrls] = useState({ composite: null, annotated: null, heatmap: null, pdf: null });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    let active = true;
    const created = [];

    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        if (scanIdParam) {
          const res = await fetch(`${API_BASE}/api/scans/${scanIdParam}`, {
            headers: getAuthHeaders(),
          });
          if (!res.ok) throw new Error("Could not load scan report.");
          const data = await res.json();
          if (!active) return;
          setScan(data);

          const nextUrls = { composite: null, annotated: null, heatmap: null, pdf: null };
          const pairs = [
            ["composite", data.compositeUrl],
            ["annotated", data.annotatedUrl],
            ["heatmap", data.heatmapUrl],
            ["pdf", data.pdfUrl],
          ];
          await Promise.all(
            pairs.map(async ([key, url]) => {
              if (!url) return;
              try {
                const bUrl = await fetchBlobUrl(url);
                created.push(bUrl);
                nextUrls[key] = bUrl;
              } catch {
                // artifact may be missing for legacy scans
              }
            })
          );
          if (active) setBlobUrls(nextUrls);
        } else {
          // Fallback to legacy localStorage state
          setScan({
            patientId: localStorage.getItem("finalReportPatientId") || "Unknown",
            timestamp: localStorage.getItem("finalReportTimestamp") || "",
            output: localStorage.getItem("finalReport") || "No report found.",
            detections: [],
          });
        }
      } catch (err) {
        if (active) setError(err.message);
      } finally {
        if (active) setLoading(false);
      }
    };

    load();
    return () => {
      active = false;
      created.forEach((u) => URL.revokeObjectURL(u));
    };
  }, [scanIdParam]);

  const activeImageUrl = blobUrls[viewTab] || blobUrls.composite || blobUrls.annotated || blobUrls.heatmap;

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>
              Final Report {scan?.patientId ? `— Patient ID: ${scan.patientId}` : ""}
            </h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          {loading && <p>Loading diagnostic report and localization heatmaps...</p>}
          {error && <p style={{ color: "#991b1b" }}>{error}</p>}

          {!loading && scan && (
            <>
              <div style={{ display: "flex", flexWrap: "wrap", gap: "10px", marginBottom: "20px" }}>
                <span style={{ background: "#e0f2fe", color: "#0369a1", padding: "6px 12px", borderRadius: "999px", fontSize: "0.85rem", fontWeight: 600 }}>
                  Primary: {scan.primaryDiagnosis || "Recorded"}
                </span>
                {typeof scan.confidenceScore === "number" && scan.confidenceScore > 0 && (
                  <span style={{ background: "#fef3c7", color: "#92400e", padding: "6px 12px", borderRadius: "999px", fontSize: "0.85rem", fontWeight: 600 }}>
                    Confidence: {(scan.confidenceScore * 100).toFixed(1)}%
                  </span>
                )}
                {scan.modelMode && (
                  <span style={{ background: "#dcfce7", color: "#166534", padding: "6px 12px", borderRadius: "999px", fontSize: "0.85rem", fontWeight: 600 }}>
                    Model: {scan.modelMode}
                  </span>
                )}
                {scan.device && (
                  <span style={{ background: "#ede9fe", color: "#5b21b6", padding: "6px 12px", borderRadius: "999px", fontSize: "0.85rem", fontWeight: 600 }}>
                    {scan.device} {scan.inferenceMs ? `· ${scan.inferenceMs} ms` : ""}
                  </span>
                )}
                {scan.timestamp && (
                  <span style={{ background: "#f1f5f9", color: "#334155", padding: "6px 12px", borderRadius: "999px", fontSize: "0.85rem" }}>
                    Generated: {scan.timestamp}
                  </span>
                )}
              </div>

              {activeImageUrl && (
                <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: "12px", padding: "16px", marginBottom: "24px" }}>
                  <div style={{ display: "flex", gap: "8px", marginBottom: "12px", flexWrap: "wrap" }}>
                    {[
                      ["composite", "Side-by-Side (Boxes + Heatmap)"],
                      ["annotated", "Bounding Boxes Only"],
                      ["heatmap", "Grad-CAM++ Heatmap Only"],
                    ].map(([key, label]) => (
                      <button
                        key={key}
                        type="button"
                        onClick={() => setViewTab(key)}
                        disabled={!blobUrls[key]}
                        style={{
                          padding: "7px 14px",
                          borderRadius: "6px",
                          border: "1px solid #105c70",
                          background: viewTab === key ? "#105c70" : "#ffffff",
                          color: viewTab === key ? "#ffffff" : "#105c70",
                          cursor: blobUrls[key] ? "pointer" : "not-allowed",
                          opacity: blobUrls[key] ? 1 : 0.45,
                          fontWeight: 500,
                        }}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                  <img
                    src={activeImageUrl}
                    alt="AI Localization Output"
                    style={{ width: "100%", height: "auto", borderRadius: "8px", display: "block" }}
                  />
                </div>
              )}

              {scan.detections && scan.detections.length > 0 && (
                <div style={{ marginBottom: "24px", overflowX: "auto" }}>
                  <h2 style={{ color: "#105c70", fontSize: "1.1rem", marginBottom: "10px" }}>
                    Detected Pathologies & Bounding Boxes
                  </h2>
                  <table className="history-table" style={{ marginTop: 0 }}>
                    <thead>
                      <tr>
                        <th>Pathology</th>
                        <th>Confidence</th>
                        <th>Model Scores</th>
                        <th>Region</th>
                        <th>Grad-CAM++ Boxes [x1,y1,x2,y2]</th>
                      </tr>
                    </thead>
                    <tbody>
                      {scan.detections.map((det, i) => (
                        <tr key={i}>
                          <td><strong>{det.disease}</strong>{det.borderline ? " *" : ""}</td>
                          <td>{(det.confidence * 100).toFixed(1)}%</td>
                          <td style={{ fontSize: "0.85rem" }}>
                            {det.modelScores
                              ? Object.entries(det.modelScores).map(([k, v]) => `${k}: ${(v * 100).toFixed(1)}%`).join(" | ")
                              : "—"}
                          </td>
                          <td>{det.location || "—"}</td>
                          <td style={{ fontSize: "0.85rem" }}>
                            {det.bboxes && det.bboxes.length > 0
                              ? det.bboxes.map((b) => `[${b.x1},${b.y1},${b.x2},${b.y2}] (${b.areaPct}%)`).join(" ; ")
                              : "Diffuse"}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              <pre
                style={{
                  background: "#f4f9fb",
                  border: "1px solid #cbd5e1",
                  padding: "1rem",
                  borderRadius: "8px",
                  whiteSpace: "pre-wrap",
                  wordWrap: "break-word",
                  marginBottom: "1.5rem",
                  fontSize: "0.88rem",
                }}
              >
                {scan.output}
              </pre>

              {blobUrls.pdf && (
                <div style={{ marginBottom: "24px" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "12px", flexWrap: "wrap", gap: "10px" }}>
                    <h2 style={{ margin: 0, color: "#105c70" }}>Attached PDF Report</h2>
                    <div style={{ display: "flex", gap: "10px" }}>
                      <a
                        href={blobUrls.pdf}
                        download={`RespiGuard_Report_${scan.patientId}_scan${scan.id || ""}.pdf`}
                        style={{
                          display: "inline-block",
                          backgroundColor: "#16a34a",
                          color: "white",
                          padding: "10px 16px",
                          borderRadius: "6px",
                          textDecoration: "none",
                          fontWeight: 600,
                        }}
                      >
                        Download PDF
                      </a>
                      <button
                        type="button"
                        onClick={() => navigate("/history")}
                        style={{
                          backgroundColor: "#105c70",
                          color: "white",
                          border: "none",
                          padding: "10px 16px",
                          borderRadius: "6px",
                          cursor: "pointer",
                          fontWeight: 600,
                        }}
                      >
                        Back to History
                      </button>
                    </div>
                  </div>
                  <iframe
                    src={blobUrls.pdf}
                    title="AI Medical Report"
                    width="100%"
                    height="620px"
                    style={{ border: "1px solid #cbd5e1", borderRadius: "8px" }}
                  />
                </div>
              )}
            </>
          )}
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default FinalReport;
