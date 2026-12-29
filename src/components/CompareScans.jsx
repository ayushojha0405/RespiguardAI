import React, { useEffect, useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { apiFetch, fetchBlobUrl } from "../config";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import XRayViewer from "./XRayViewer";

const VIEW_OPTIONS = [
  ["composite", "Side-by-Side"],
  ["annotated", "Bounding Boxes"],
  ["heatmap", "Heatmap"],
  ["original", "Original X-Ray"],
];

const getViewUrl = (scan, viewKey) => {
  if (!scan) return null;
  if (viewKey === "annotated") return scan.annotatedUrl || scan.originalUrl;
  if (viewKey === "heatmap") return scan.heatmapUrl || scan.originalUrl;
  if (viewKey === "original") return scan.originalUrl;
  return scan.compositeUrl || scan.annotatedUrl || scan.heatmapUrl || scan.originalUrl;
};

const ComparePane = ({ title, scan, viewMode, scans, selectedId, onChangeId, onOpenReport }) => {
  const [imgUrl, setImgUrl] = useState(null);
  const targetUrl = getViewUrl(scan, viewMode);

  useEffect(() => {
    let active = true;
    let objUrl = null;
    setImgUrl(null);
    if (!targetUrl) return undefined;
    fetchBlobUrl(targetUrl)
      .then((url) => {
        if (active) {
          objUrl = url;
          setImgUrl(url);
        } else {
          URL.revokeObjectURL(url);
        }
      })
      .catch(() => {});
    return () => {
      active = false;
      if (objUrl) URL.revokeObjectURL(objUrl);
    };
  }, [targetUrl]);

  return (
    <div style={{ background: "#fff", border: "1px solid #cbd5e1", borderRadius: "12px", padding: "16px", minWidth: 0 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "8px", marginBottom: "10px", flexWrap: "wrap" }}>
        <h3 style={{ margin: 0, color: "#105c70", fontSize: "1rem" }}>{title}</h3>
        {scan && (
          <button
            type="button"
            onClick={() => onOpenReport(scan.id)}
            style={{ background: "#105c70", color: "#fff", border: "none", padding: "5px 10px", borderRadius: "6px", cursor: "pointer", fontSize: "0.78rem" }}
          >
            Open Report
          </button>
        )}
      </div>

      <select
        value={selectedId ?? ""}
        onChange={(e) => onChangeId(Number(e.target.value))}
        style={{ width: "100%", padding: "8px 10px", borderRadius: "6px", border: "1px solid #cbd5e1", marginBottom: "10px", fontSize: "0.86rem" }}
      >
        {scans.map((s) => (
          <option key={s.id} value={s.id}>
            Scan #{s.id} — {s.examDate || s.timestamp} — {s.primaryDiagnosis} ({s.modelMode})
          </option>
        ))}
      </select>

      {scan && (
        <div style={{ display: "flex", flexWrap: "wrap", gap: "6px", marginBottom: "10px" }}>
          <span style={{ background: "#e0f2fe", color: "#0369a1", padding: "3px 9px", borderRadius: "999px", fontSize: "0.76rem", fontWeight: 600 }}>
            {scan.primaryDiagnosis || "—"}
          </span>
          {scan.confidenceScore > 0 && (
            <span style={{ background: "#fef3c7", color: "#92400e", padding: "3px 9px", borderRadius: "999px", fontSize: "0.76rem", fontWeight: 600 }}>
              {(scan.confidenceScore * 100).toFixed(1)}%
            </span>
          )}
          <span style={{ background: "#f1f5f9", color: "#334155", padding: "3px 9px", borderRadius: "999px", fontSize: "0.76rem" }}>
            {scan.boxCount || 0} boxes · {scan.reviewStatus || "pending"}
          </span>
        </div>
      )}

      {imgUrl ? (
        <XRayViewer src={imgUrl} alt={`${title} Scan`} />
      ) : (
        <div style={{ padding: "80px 20px", textAlign: "center", background: "#f8fafc", borderRadius: "8px", color: "#64748b" }}>
          {targetUrl ? "Loading radiograph..." : "No image available for this scan."}
        </div>
      )}
    </div>
  );
};

const CompareScans = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const navigate = useNavigate();
  const patientIdParam = searchParams.get("patientId") || "";

  const [lookupInput, setLookupInput] = useState(patientIdParam);
  const [data, setData] = useState(null);
  const [priorId, setPriorId] = useState(null);
  const [currentId, setCurrentId] = useState(null);
  const [viewMode, setViewMode] = useState("composite");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    if (!patientIdParam) {
      setData(null);
      return;
    }
    let active = true;
    setLoading(true);
    setError(null);
    setLookupInput(patientIdParam);

    apiFetch(`/api/patients/${encodeURIComponent(patientIdParam)}/scans`)
      .then(async (res) => {
        const json = await res.json();
        if (!res.ok) throw new Error(json.error || "Failed to load patient scans.");
        return json;
      })
      .then((json) => {
        if (!active) return;
        setData(json);
        const list = json.scans || [];
        if (list.length >= 2) {
          setPriorId(list[list.length - 2].id);
          setCurrentId(list[list.length - 1].id);
        } else if (list.length === 1) {
          setPriorId(list[0].id);
          setCurrentId(list[0].id);
        }
      })
      .catch((err) => {
        if (active) setError(err.message);
      })
      .finally(() => {
        if (active) setLoading(false);
      });

    return () => {
      active = false;
    };
  }, [patientIdParam]);

  const scans = data?.scans || [];
  const priorScan = scans.find((s) => s.id === priorId) || null;
  const currentScan = scans.find((s) => s.id === currentId) || null;

  const deltaRows = useMemo(() => {
    if (!priorScan || !currentScan) return [];
    const pMap = {};
    const cMap = {};
    (priorScan.detections || []).forEach((d) => {
      pMap[d.disease] = d;
    });
    (currentScan.detections || []).forEach((d) => {
      cMap[d.disease] = d;
    });
    const diseases = Array.from(new Set([...Object.keys(pMap), ...Object.keys(cMap)])).sort();
    return diseases.map((disease) => {
      const pConf = pMap[disease]?.confidence ?? null;
      const cConf = cMap[disease]?.confidence ?? null;
      const pBoxes = pMap[disease]?.bboxes?.length ?? 0;
      const cBoxes = cMap[disease]?.bboxes?.length ?? 0;
      const deltaPp = ((cConf ?? 0) - (pConf ?? 0)) * 100;

      let status = "Stable";
      let color = "#475569";
      let bg = "#f1f5f9";
      if (pConf === null && cConf !== null) {
        status = "New Finding";
        color = "#991b1b";
        bg = "#fee2e2";
      } else if (pConf !== null && cConf === null) {
        status = "Resolved";
        color = "#166534";
        bg = "#dcfce7";
      } else if (deltaPp >= 5) {
        status = "Increased";
        color = "#991b1b";
        bg = "#fee2e2";
      } else if (deltaPp <= -5) {
        status = "Decreased";
        color = "#166534";
        bg = "#dcfce7";
      }
      return { disease, pConf, cConf, deltaPp, pBoxes, cBoxes, status, color, bg };
    });
  }, [priorScan, currentScan]);

  const handleLookup = (e) => {
    e.preventDefault();
    const cleaned = lookupInput.trim();
    if (cleaned) setSearchParams({ patientId: cleaned });
  };

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "20px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>
              Longitudinal Scan Comparison
            </h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          <form onSubmit={handleLookup} style={{ display: "flex", gap: "10px", marginBottom: "18px", flexWrap: "wrap", alignItems: "center" }}>
            <input
              type="number"
              placeholder="Enter Patient ID..."
              value={lookupInput}
              onChange={(e) => setLookupInput(e.target.value)}
              style={{ padding: "9px 12px", borderRadius: "8px", border: "1px solid #cbd5e1", minWidth: "200px" }}
            />
            <button
              type="submit"
              style={{ background: "#105c70", color: "#fff", border: "none", padding: "9px 16px", borderRadius: "8px", cursor: "pointer", fontWeight: 600 }}
            >
              Load Patient
            </button>
            <div style={{ display: "flex", gap: "6px", marginLeft: "auto", flexWrap: "wrap" }}>
              {VIEW_OPTIONS.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setViewMode(key)}
                  style={{
                    padding: "6px 12px",
                    borderRadius: "6px",
                    border: "1px solid #105c70",
                    background: viewMode === key ? "#105c70" : "#ffffff",
                    color: viewMode === key ? "#ffffff" : "#105c70",
                    cursor: "pointer",
                    fontSize: "0.82rem",
                    fontWeight: 500,
                  }}
                >
                  {label}
                </button>
              ))}
            </div>
          </form>

          {loading && <p>Loading patient scan history...</p>}
          {error && (
            <div style={{ padding: "12px 16px", background: "#fee2e2", color: "#991b1b", borderRadius: "8px", marginBottom: "16px" }}>
              {error}
            </div>
          )}

          {data && (
            <>
              <p style={{ color: "#334155", marginBottom: "16px", fontSize: "0.95rem" }}>
                <strong>Patient:</strong> {data.patient.fullName} (ID: {data.patient.id}) &nbsp;·&nbsp;
                <strong>Age / Gender:</strong> {data.patient.age ?? "N/A"} / {data.patient.gender} &nbsp;·&nbsp;
                <strong>Completed Scans:</strong> {data.totalScans}
              </p>

              {scans.length === 0 ? (
                <p>No completed scans found for this patient yet.</p>
              ) : (
                <>
                  <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))", gap: "18px", marginBottom: "24px" }}>
                    <ComparePane
                      title="Prior Scan"
                      scan={priorScan}
                      viewMode={viewMode}
                      scans={scans}
                      selectedId={priorId}
                      onChangeId={setPriorId}
                      onOpenReport={(id) => navigate(`/final-report?scanId=${id}`)}
                    />
                    <ComparePane
                      title="Current Scan"
                      scan={currentScan}
                      viewMode={viewMode}
                      scans={scans}
                      selectedId={currentId}
                      onChangeId={setCurrentId}
                      onOpenReport={(id) => navigate(`/final-report?scanId=${id}`)}
                    />
                  </div>

                  <div style={{ background: "#fff", border: "1px solid #cbd5e1", borderRadius: "12px", padding: "18px", overflowX: "auto" }}>
                    <h2 style={{ color: "#105c70", fontSize: "1.1rem", marginTop: 0, marginBottom: "12px" }}>
                      Pathology Progression Delta (Prior → Current)
                    </h2>
                    {deltaRows.length === 0 ? (
                      <p style={{ color: "#475569", margin: 0 }}>
                        No structured detections recorded on either selected scan (legacy text-only scans can be upgraded via <strong>Re-run</strong> in History).
                      </p>
                    ) : (
                      <table className="history-table" style={{ marginTop: 0 }}>
                        <thead>
                          <tr>
                            <th>Pathology</th>
                            <th>Prior Conf.</th>
                            <th>Current Conf.</th>
                            <th>Delta (pp)</th>
                            <th>Boxes (Prior → Current)</th>
                            <th>Status</th>
                          </tr>
                        </thead>
                        <tbody>
                          {deltaRows.map((row) => (
                            <tr key={row.disease}>
                              <td><strong>{row.disease}</strong></td>
                              <td>{row.pConf !== null ? `${(row.pConf * 100).toFixed(1)}%` : "—"}</td>
                              <td>{row.cConf !== null ? `${(row.cConf * 100).toFixed(1)}%` : "—"}</td>
                              <td style={{ fontWeight: 600, color: row.color }}>
                                {row.deltaPp > 0 ? `+${row.deltaPp.toFixed(1)}` : row.deltaPp.toFixed(1)} pp
                              </td>
                              <td>{row.pBoxes} → {row.cBoxes}</td>
                              <td>
                                <span style={{ background: row.bg, color: row.color, padding: "3px 9px", borderRadius: "999px", fontSize: "0.78rem", fontWeight: 600 }}>
                                  {row.status}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                </>
              )}
            </>
          )}
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default CompareScans;
