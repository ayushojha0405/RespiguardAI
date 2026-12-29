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

  const [patientId, setPatientId] = useState("");
  const [patientName, setPatientName] = useState("");
  const [age, setAge] = useState("");
  const [gender, setGender] = useState("");
  const [examDate, setExamDate] = useState(new Date().toISOString().substr(0, 10));
  const [scanFile, setScanFile] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [status, setStatus] = useState(null);

  const handleSubmit = async (e) => {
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

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "32px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Report Scan - Dr. {doctorUsername}</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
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

          <form className="report-form" onSubmit={handleSubmit}>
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
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default ReportScan;
