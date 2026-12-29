import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiFetch, fetchBlobUrl } from "../config";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import XRayViewer from "./XRayViewer";

const FinalReport = () => {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const scanIdParam = searchParams.get("scanId") || localStorage.getItem("finalReportScanId");

  const [scan, setScan] = useState(null);
  const [viewTab, setViewTab] = useState("composite");
  const [selectedSlug, setSelectedSlug] = useState(null);
  const [blobUrls, setBlobUrls] = useState({ composite: null, annotated: null, heatmap: null, pdf: null });
  const [pathologyBlobs, setPathologyBlobs] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [reviewStatus, setReviewStatus] = useState("pending");
  const [reviewNotes, setReviewNotes] = useState("");
  const [savingReview, setSavingReview] = useState(false);
  const [reviewFeedback, setReviewFeedback] = useState(null);

  useEffect(() => {
    let active = true;
    const created = [];

    const load = async () => {
      setLoading(true);
      setError(null);
      setSelectedSlug(null);
      try {
        if (scanIdParam) {
          const res = await apiFetch(`/api/scans/${scanIdParam}`);
          if (!res.ok) throw new Error("Could not load scan report.");
          const data = await res.json();
          if (!active) return;
          setScan(data);
          setReviewStatus(data.reviewStatus || "pending");
          setReviewNotes(data.reviewerNotes || "");

          const nextUrls = { composite: null, annotated: null, heatmap: null, pdf: null };
          const pairs = [
            ["composite", data.compositeUrl],
            ["annotated", data.annotatedUrl],
            ["heatmap", data.heatmapUrl],
            ["pdf", data.pdfUrl],
          ];
          const nextPathBlobs = {};
          const tasks = pairs.map(async ([key, url]) => {
            if (!url) return;
            try {
              const bUrl = await fetchBlobUrl(url);
              created.push(bUrl);
              nextUrls[key] = bUrl;
            } catch {
              // artifact may be missing for legacy scans
            }
          });

          (data.detections || []).forEach((det) => {
            if (!det.slug) return;
            nextPathBlobs[det.slug] = { heatmap: null, annotated: null };
            ["heatmap", "annotated"].forEach((kind) => {
              const url = kind === "heatmap" ? det.heatmapUrl : det.annotatedUrl;
              if (!url) return;
              tasks.push(
                fetchBlobUrl(url)
                  .then((bUrl) => {
                    created.push(bUrl);
                    nextPathBlobs[det.slug][kind] = bUrl;
                  })
                  .catch(() => {})
              );
            });
          });

          await Promise.all(tasks);
          if (active) {
            setBlobUrls(nextUrls);
            setPathologyBlobs(nextPathBlobs);
          }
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

  const handleSelectFinding = (slug) => {
    setSelectedSlug((prev) => {
      const next = prev === slug ? null : slug;
      if (next && viewTab === "composite") {
        setViewTab("heatmap");
      }
      return next;
    });
  };

  const handleSaveReview = async (e) => {
    e.preventDefault();
    if (!scan?.id) return;
    setSavingReview(true);
    setReviewFeedback(null);
    try {
      const res = await apiFetch(`/api/scans/${scan.id}/review`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: reviewStatus, notes: reviewNotes }),
      });
      const updated = await res.json();
      if (!res.ok) throw new Error(updated.error || "Failed to save review.");
      setScan(updated);
      setReviewStatus(updated.reviewStatus || "pending");
      setReviewNotes(updated.reviewerNotes || "");
      if (updated.pdfUrl) {
        const refreshedPdf = await fetchBlobUrl(`${updated.pdfUrl}?t=${Date.now()}`);
        setBlobUrls((prev) => {
          if (prev.pdf) URL.revokeObjectURL(prev.pdf);
          return { ...prev, pdf: refreshedPdf };
        });
      }
      setReviewFeedback({ type: "success", message: "Physician review saved and PDF report updated." });
    } catch (err) {
      setReviewFeedback({ type: "error", message: err.message });
    } finally {
      setSavingReview(false);
    }
  };

  const reviewBadgeMeta = {
    confirmed: { label: "Confirmed", bg: "#dcfce7", color: "#166534" },
    false_positive: { label: "False Positive", bg: "#fee2e2", color: "#991b1b" },
    follow_up: { label: "Follow-Up / CT", bg: "#fef3c7", color: "#92400e" },
    pending: { label: "Pending Review", bg: "#f1f5f9", color: "#475569" },
  };
  const badge = reviewBadgeMeta[scan?.reviewStatus || "pending"] || reviewBadgeMeta.pending;

  const selectedDet = (scan?.detections || []).find((d) => d.slug === selectedSlug);
  const isolatedBlobs = selectedSlug ? pathologyBlobs[selectedSlug] || {} : null;
  const activeImageUrl = selectedSlug
    ? (viewTab === "annotated" ? isolatedBlobs?.annotated : isolatedBlobs?.heatmap) ||
      isolatedBlobs?.heatmap ||
      isolatedBlobs?.annotated ||
      blobUrls[viewTab] ||
      blobUrls.composite
    : blobUrls[viewTab] || blobUrls.composite || blobUrls.annotated || blobUrls.heatmap;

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
                <span style={{ background: badge.bg, color: badge.color, padding: "6px 12px", borderRadius: "999px", fontSize: "0.85rem", fontWeight: 600 }}>
                  Review: {badge.label}
                </span>
                {scan.patientId && scan.patientScanCount >= 2 && (
                  <button
                    type="button"
                    onClick={() => navigate(`/compare?patientId=${scan.patientId}`)}
                    style={{
                      background: "#0284c7",
                      color: "#fff",
                      border: "none",
                      padding: "6px 12px",
                      borderRadius: "999px",
                      fontSize: "0.82rem",
                      fontWeight: 600,
                      cursor: "pointer",
                    }}
                  >
                    Compare Prior ({scan.patientScanCount} scans)
                  </button>
                )}
              </div>

              {activeImageUrl && (
                <div style={{ background: "#fff", border: "1px solid #e2e8f0", borderRadius: "12px", padding: "16px", marginBottom: "24px" }}>
                  <div style={{ display: "flex", gap: "8px", marginBottom: "12px", flexWrap: "wrap" }}>
                    {[
                      ["composite", "Side-by-Side (Boxes + Heatmap)"],
                      ["annotated", "Bounding Boxes Only"],
                      ["heatmap", "Grad-CAM++ Heatmap Only"],
                    ].map(([key, label]) => {
                      const disabled = selectedSlug
                        ? key === "composite" || !isolatedBlobs?.[key]
                        : !blobUrls[key];
                      return (
                        <button
                          key={key}
                          type="button"
                          onClick={() => setViewTab(key)}
                          disabled={disabled}
                          style={{
                            padding: "7px 14px",
                            borderRadius: "6px",
                            border: "1px solid #105c70",
                            background: viewTab === key ? "#105c70" : "#ffffff",
                            color: viewTab === key ? "#ffffff" : "#105c70",
                            cursor: disabled ? "not-allowed" : "pointer",
                            opacity: disabled ? 0.45 : 1,
                            fontWeight: 500,
                          }}
                        >
                          {label}
                        </button>
                      );
                    })}
                  </div>

                  {scan.detections && scan.detections.some((d) => d.slug && pathologyBlobs[d.slug]?.heatmap) && (
                    <div style={{ display: "flex", alignItems: "center", gap: "8px", marginBottom: "12px", flexWrap: "wrap" }}>
                      <span style={{ fontSize: "0.82rem", fontWeight: 600, color: "#475569" }}>
                        Isolate Finding:
                      </span>
                      <button
                        type="button"
                        onClick={() => {
                          setSelectedSlug(null);
                          setViewTab("composite");
                        }}
                        style={{
                          padding: "4px 10px",
                          borderRadius: "999px",
                          border: "1px solid #0284c7",
                          background: !selectedSlug ? "#0284c7" : "#f0f9ff",
                          color: !selectedSlug ? "#ffffff" : "#0369a1",
                          cursor: "pointer",
                          fontSize: "0.8rem",
                          fontWeight: 600,
                        }}
                      >
                        All Findings
                      </button>
                      {scan.detections.map((det, idx) => {
                        const isActive = selectedSlug === det.slug;
                        const hasIso = Boolean(det.slug && pathologyBlobs[det.slug]?.heatmap);
                        if (!hasIso) return null;
                        return (
                          <button
                            key={det.slug || idx}
                            type="button"
                            onClick={() => handleSelectFinding(det.slug)}
                            style={{
                              padding: "4px 10px",
                              borderRadius: "999px",
                              border: "1px solid #0f766e",
                              background: isActive ? "#0f766e" : "#f0fdfa",
                              color: isActive ? "#ffffff" : "#0f766e",
                              cursor: "pointer",
                              fontSize: "0.8rem",
                              fontWeight: 600,
                            }}
                          >
                            {det.disease} ({(det.confidence * 100).toFixed(1)}%)
                          </button>
                        );
                      })}
                    </div>
                  )}

                  {selectedDet && (
                    <p style={{ margin: "0 0 10px 0", fontSize: "0.85rem", color: "#0f766e" }}>
                      Showing isolated Grad-CAM++ localization for <strong>{selectedDet.disease}</strong> ({selectedDet.location}).
                    </p>
                  )}

                  <XRayViewer src={activeImageUrl} alt="AI Localization Output" />
                </div>
              )}

              {scan.detections && scan.detections.length > 0 && (
                <div style={{ marginBottom: "24px", overflowX: "auto" }}>
                  <h2 style={{ color: "#105c70", fontSize: "1.1rem", marginBottom: "10px" }}>
                    Detected Pathologies & Bounding Boxes
                    <span style={{ fontSize: "0.82rem", fontWeight: 400, color: "#64748b", marginLeft: "10px" }}>
                      (click a row to isolate its heatmap)
                    </span>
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
                      {scan.detections.map((det, i) => {
                        const isActive = det.slug && selectedSlug === det.slug;
                        const canIsolate = Boolean(det.slug && pathologyBlobs[det.slug]?.heatmap);
                        return (
                          <tr
                            key={i}
                            onClick={() => canIsolate && handleSelectFinding(det.slug)}
                            style={{
                              cursor: canIsolate ? "pointer" : "default",
                              backgroundColor: isActive ? "#e0f2fe" : undefined,
                            }}
                          >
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
                        );
                      })}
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

              {scan.id && (
                <div style={{ background: "#fff", border: "1px solid #cbd5e1", borderRadius: "12px", padding: "20px", marginBottom: "24px" }}>
                  <h2 style={{ color: "#105c70", fontSize: "1.1rem", marginTop: 0, marginBottom: "12px" }}>
                    Physician Review & Sign-Off
                  </h2>
                  {scan.reviewedBy && (
                    <p style={{ margin: "0 0 12px 0", fontSize: "0.85rem", color: "#475569" }}>
                      Last signed by <strong>{scan.reviewedBy}</strong> on {scan.reviewedAt}.
                    </p>
                  )}
                  {reviewFeedback && (
                    <div
                      style={{
                        padding: "10px 12px",
                        borderRadius: "6px",
                        marginBottom: "12px",
                        background: reviewFeedback.type === "success" ? "#dcfce7" : "#fee2e2",
                        color: reviewFeedback.type === "success" ? "#166534" : "#991b1b",
                        fontSize: "0.88rem",
                      }}
                    >
                      {reviewFeedback.message}
                    </div>
                  )}
                  <form onSubmit={handleSaveReview} style={{ display: "flex", flexDirection: "column", gap: "12px" }}>
                    <div>
                      <label htmlFor="review-status-select" style={{ display: "block", fontWeight: 600, fontSize: "0.88rem", color: "#334155", marginBottom: "6px" }}>
                        Clinical Disposition
                      </label>
                      <select
                        id="review-status-select"
                        value={reviewStatus}
                        onChange={(e) => setReviewStatus(e.target.value)}
                        style={{ padding: "8px 12px", borderRadius: "6px", border: "1px solid #cbd5e1", minWidth: "240px" }}
                      >
                        <option value="pending">Pending Review</option>
                        <option value="confirmed">Confirmed Finding</option>
                        <option value="follow_up">Follow-Up / CT Recommended</option>
                        <option value="false_positive">False Positive / Override AI</option>
                      </select>
                    </div>
                    <div>
                      <label htmlFor="review-notes" style={{ display: "block", fontWeight: 600, fontSize: "0.88rem", color: "#334155", marginBottom: "6px" }}>
                        Physician Notes
                      </label>
                      <textarea
                        id="review-notes"
                        rows={3}
                        value={reviewNotes}
                        onChange={(e) => setReviewNotes(e.target.value)}
                        placeholder="Add clinical correlation, comparison with prior studies, or next-step orders..."
                        style={{ width: "100%", padding: "10px", borderRadius: "6px", border: "1px solid #cbd5e1", fontFamily: "inherit", fontSize: "0.9rem" }}
                      />
                    </div>
                    <button
                      type="submit"
                      disabled={savingReview}
                      style={{
                        alignSelf: "flex-start",
                        backgroundColor: "#105c70",
                        color: "white",
                        border: "none",
                        padding: "10px 18px",
                        borderRadius: "6px",
                        cursor: savingReview ? "not-allowed" : "pointer",
                        fontWeight: 600,
                      }}
                    >
                      {savingReview ? "Saving & Updating PDF..." : "Save Sign-Off & Update PDF"}
                    </button>
                  </form>
                </div>
              )}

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
