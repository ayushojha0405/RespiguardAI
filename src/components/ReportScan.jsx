import React, { useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "../config";
import { useDoctorName } from "../hooks/useDoctorName";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import "./../styles/ReportScan.css";

const ReportScan = () => {
  const doctorUsername = useDoctorName();
  const navigate = useNavigate();
  const fileInputRef = useRef(null);
  const batchFilesRef = useRef(null);
  const batchZipRef = useRef(null);

  const [mode, setMode] = useState("single"); // "single" | "batch"

  // Single patient state
  const [patientId, setPatientId] = useState("");
  const [patientName, setPatientName] = useState("");
  const [age, setAge] = useState("");
  const [gender, setGender] = useState("");
  const [examDate, setExamDate] = useState(new Date().toISOString().substr(0, 10));
  const [scanFile, setScanFile] = useState(null);

  // Batch camp screening state
  const [campLabel, setCampLabel] = useState("NALCO Camp");
  const [patientIdStart, setPatientIdStart] = useState("");
  const [batchFiles, setBatchFiles] = useState([]);
  const [zipFile, setZipFile] = useState(null);
  const [batchSummary, setBatchSummary] = useState(null);

  const [submitting, setSubmitting] = useState(false);
  const [status, setStatus] = useState(null);

  const handleSubmitSingle = async (e) => {
    e.preventDefault();
    if (!scanFile) {
      setStatus({ type: "error", message: "Please select a chest X-ray image (.jpg, .jpeg, .png, or .dcm)." });
      return;
    }

    const formData = new FormData();
    formData.append("patientId", patientId.trim());
    formData.append("patientName", patientName.trim());
    formData.append("age", age);
    formData.append("gender", gender);
    formData.append("examDate", examDate);
    formData.append("scanFile", scanFile);

    setSubmitting(true);
    setStatus(null);

    try {
      const response = await apiFetch("/api/submit-scan", {
        method: "POST",
        body: formData,
      });
      const data = await response.json();

      if (response.ok) {
        const dcmNote = data.dicomMetadata
          ? ` | DICOM ${data.dicomMetadata.modality}${data.dicomMetadata.viewPosition ? ` (${data.dicomMetadata.viewPosition})` : ""}${data.dicomMetadata.invertedFromMonochrome1 ? " [MONOCHROME1 inverted]" : ""}`
          : "";
        const warnNote =
          data.qualityWarnings && data.qualityWarnings.length > 0
            ? ` | Note: ${data.qualityWarnings.join(" ")}`
            : "";
        setStatus({
          type: "success",
          message: `Scan queued for Patient ID ${patientId} (Scan #${data.scanId}).${dcmNote}${warnNote}`,
        });
        setPatientId("");
        setPatientName("");
        setAge("");
        setGender("");
        setExamDate(new Date().toISOString().substr(0, 10));
        setScanFile(null);
        if (fileInputRef.current) fileInputRef.current.value = "";
      } else {
        setStatus({ type: "error", message: data.error || "Failed to submit scan." });
      }
    } catch (err) {
      console.error(err);
      setStatus({ type: "error", message: "Error connecting to backend server." });
    } finally {
      setSubmitting(false);
    }
  };

  const handleSubmitBatch = async (e) => {
    e.preventDefault();
    if (!zipFile && batchFiles.length === 0) {
      setStatus({ type: "error", message: "Select one or more X-ray images OR a .zip archive." });
      return;
    }

    const formData = new FormData();
    formData.append("examDate", examDate);
    formData.append("campLabel", campLabel.trim() || "Screening");
    if (patientIdStart.trim()) formData.append("patientIdStart", patientIdStart.trim());
    if (zipFile) {
      formData.append("zipFile", zipFile);
    } else {
      batchFiles.forEach((f) => formData.append("scanFiles", f));
    }

    setSubmitting(true);
    setStatus(null);
    setBatchSummary(null);

    try {
      const response = await apiFetch("/api/submit-batch", {
        method: "POST",
        body: formData,
      });
      const data = await response.json();
      setBatchSummary(data);

      if (response.ok) {
        setStatus({
          type: "success",
          message: data.message || `Queued ${data.queuedCount} scan(s).`,
        });
        setBatchFiles([]);
        setZipFile(null);
        if (batchFilesRef.current) batchFilesRef.current.value = "";
        if (batchZipRef.current) batchZipRef.current.value = "";
      } else {
        setStatus({ type: "error", message: data.error || data.message || "Batch upload failed." });
      }
    } catch (err) {
      console.error(err);
      setStatus({ type: "error", message: "Error connecting to backend server." });
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "20px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Report Scan - Dr. {doctorUsername}</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          <div style={{ display: "flex", gap: "10px", marginBottom: "20px", flexWrap: "wrap" }}>
            <button
              type="button"
              onClick={() => {
                setMode("single");
                setStatus(null);
              }}
              style={{
                padding: "9px 16px",
                borderRadius: "8px",
                border: "1px solid #105c70",
                background: mode === "single" ? "#105c70" : "#ffffff",
                color: mode === "single" ? "#ffffff" : "#105c70",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Single Patient Scan
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("batch");
                setStatus(null);
              }}
              style={{
                padding: "9px 16px",
                borderRadius: "8px",
                border: "1px solid #105c70",
                background: mode === "batch" ? "#105c70" : "#ffffff",
                color: mode === "batch" ? "#ffffff" : "#105c70",
                fontWeight: 600,
                cursor: "pointer",
              }}
            >
              Batch Camp Screening (Multi / ZIP)
            </button>
          </div>

          {status && (
            <div
              style={{
                padding: "12px 16px",
                marginBottom: "20px",
                borderRadius: "8px",
                backgroundColor: status.type === "success" ? "#dcfce7" : "#fee2e2",
                color: status.type === "success" ? "#166534" : "#991b1b",
                border: `1px solid ${status.type === "success" ? "#86efac" : "#fca5a5"}`,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                gap: "12px",
                flexWrap: "wrap",
              }}
            >
              <span>{status.message}</span>
              {status.type === "success" && (
                <button
                  type="button"
                  onClick={() => navigate("/Check")}
                  style={{
                    background: "#105c70",
                    color: "#fff",
                    border: "none",
                    borderRadius: "6px",
                    padding: "6px 12px",
                    cursor: "pointer",
                  }}
                >
                  Open Pending Queue
                </button>
              )}
            </div>
          )}

          {mode === "single" ? (
            <form className="report-form" onSubmit={handleSubmitSingle}>
              <div className="form-section">
                <h3>Patient Information</h3>

                <input
                  type="number"
                  placeholder="Patient ID (numeric)"
                  value={patientId}
                  onChange={(e) => setPatientId(e.target.value)}
                  required
                />
                <input
                  type="text"
                  placeholder="Patient Name"
                  value={patientName}
                  onChange={(e) => setPatientName(e.target.value)}
                  required
                />
                <input
                  type="number"
                  placeholder="Age"
                  min="0"
                  max="130"
                  value={age}
                  onChange={(e) => setAge(e.target.value)}
                  required
                />
                <select value={gender} onChange={(e) => setGender(e.target.value)} required>
                  <option value="">Select Gender</option>
                  <option value="Male">Male</option>
                  <option value="Female">Female</option>
                  <option value="Other">Other</option>
                </select>
                <input
                  type="date"
                  value={examDate}
                  onChange={(e) => setExamDate(e.target.value)}
                  required
                />
                <input type="text" value={`Dr. ${doctorUsername}`} readOnly />
              </div>

              <div className="form-section">
                <h3>Upload Chest X-Ray Image (JPG, JPEG, PNG, DICOM .dcm)</h3>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".jpg,.jpeg,.png,.dcm,.dicom,image/jpeg,image/png,application/dicom"
                  onChange={(e) => setScanFile(e.target.files[0] || null)}
                  required
                />
                {scanFile && <p>Selected File: {scanFile.name}</p>}
              </div>

              <button type="submit" className="submit-btn" disabled={submitting}>
                {submitting ? "Uploading Scan..." : "Submit Report"}
              </button>
            </form>
          ) : (
            <>
              <form className="report-form" onSubmit={handleSubmitBatch}>
                <div className="form-section">
                  <h3>Screening Batch Metadata</h3>
                  <input
                    type="text"
                    placeholder="Camp / Cohort Label (e.g., Damanjodi Shift A)"
                    value={campLabel}
                    onChange={(e) => setCampLabel(e.target.value)}
                  />
                  <input
                    type="number"
                    placeholder="Starting Patient ID (optional — auto-increments)"
                    value={patientIdStart}
                    onChange={(e) => setPatientIdStart(e.target.value)}
                  />
                  <input
                    type="date"
                    value={examDate}
                    onChange={(e) => setExamDate(e.target.value)}
                    required
                  />
                </div>

                <div className="form-section">
                  <h3>Option A: Select Multiple X-Ray Files (max 50)</h3>
                  <input
                    ref={batchFilesRef}
                    type="file"
                    multiple
                    accept=".jpg,.jpeg,.png,.dcm,.dicom,image/jpeg,image/png,application/dicom"
                    onChange={(e) => {
                      setBatchFiles(Array.from(e.target.files || []));
                      if (e.target.files?.length) {
                        setZipFile(null);
                        if (batchZipRef.current) batchZipRef.current.value = "";
                      }
                    }}
                  />
                  {batchFiles.length > 0 && <p>{batchFiles.length} file(s) selected.</p>}

                  <h3 style={{ marginTop: "16px" }}>Option B: Upload a ZIP Archive (.zip)</h3>
                  <input
                    ref={batchZipRef}
                    type="file"
                    accept=".zip,application/zip"
                    onChange={(e) => {
                      const f = e.target.files?.[0] || null;
                      setZipFile(f);
                      if (f) {
                        setBatchFiles([]);
                        if (batchFilesRef.current) batchFilesRef.current.value = "";
                      }
                    }}
                  />
                  {zipFile && <p>Archive selected: {zipFile.name}</p>}
                </div>

                <button type="submit" className="submit-btn" disabled={submitting}>
                  {submitting ? "Validating & Queuing Batch..." : "Upload & Validate Batch"}
                </button>
              </form>

              {batchSummary && (batchSummary.queued?.length > 0 || batchSummary.rejected?.length > 0) && (
                <div style={{ marginTop: "24px", background: "#fff", border: "1px solid #cbd5e1", borderRadius: "12px", padding: "18px" }}>
                  <h3 style={{ marginTop: 0, color: "#105c70" }}>
                    Batch Summary — Queued: {batchSummary.queuedCount} &nbsp;|&nbsp; Rejected: {batchSummary.rejectedCount}
                  </h3>
                  {batchSummary.rejected?.length > 0 && (
                    <div style={{ overflowX: "auto" }}>
                      <table className="history-table" style={{ marginTop: "10px" }}>
                        <thead>
                          <tr>
                            <th>Rejected File</th>
                            <th>Reason</th>
                          </tr>
                        </thead>
                        <tbody>
                          {batchSummary.rejected.map((r, i) => (
                            <tr key={i}>
                              <td><strong>{r.filename}</strong></td>
                              <td style={{ color: "#991b1b" }}>{r.reason}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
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

export default ReportScan;
