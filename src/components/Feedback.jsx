import React, { useEffect, useState } from "react";
import doctorData from "../DoctorData.json";
import { API_BASE, getAuthHeaders } from "../config";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import "../styles/Dashboard.css";

const Feedback = () => {
  const _username = localStorage.getItem("doctorUsername");
  let doctorUsername =
    doctorData.find((d) => d.username === _username)?.fullname || _username || "Doctor";
  doctorUsername = doctorUsername.replace(/^Dr\.\s*/i, "");

  const [rating, setRating] = useState(5);
  const [comments, setComments] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState(null);
  const [recentFeedback, setRecentFeedback] = useState([]);

  const loadFeedback = async () => {
    try {
      const res = await fetch(`${API_BASE}/api/feedback`, { headers: getAuthHeaders() });
      if (res.ok) setRecentFeedback(await res.json());
    } catch {
      // non-fatal
    }
  };

  useEffect(() => {
    loadFeedback();
  }, []);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const res = await fetch(`${API_BASE}/api/feedback`, {
        method: "POST",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify({ rating, comments }),
      });
      const data = await res.json();
      if (!res.ok) {
        setError(data.error || "Failed to save feedback.");
        return;
      }
      setSubmitted(true);
      setComments("");
      setRating(5);
      loadFeedback();
    } catch (err) {
      setError("Failed to connect to backend: " + err.message);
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
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>System Feedback</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          <div className="card" style={{ maxWidth: "640px", margin: "0 auto 24px auto" }}>
            <h3 style={{ marginBottom: "20px", color: "#105c70", borderBottom: "1px solid #eee", paddingBottom: "10px" }}>
              Help Us Improve RespiGuard AI
            </h3>

            {error && (
              <div style={{ padding: "10px 14px", background: "#fee2e2", color: "#991b1b", borderRadius: "6px", marginBottom: "16px" }}>
                {error}
              </div>
            )}

            {submitted ? (
              <div style={{ textAlign: "center", padding: "32px 16px" }}>
                <div style={{ fontSize: "40px", marginBottom: "10px" }}>✓</div>
                <h2 style={{ color: "#105c70", margin: "0 0 10px 0" }}>Thank You, Dr. {doctorUsername}!</h2>
                <p style={{ color: "#666" }}>Your feedback has been saved to the database.</p>
                <button
                  onClick={() => setSubmitted(false)}
                  style={{
                    marginTop: "16px",
                    padding: "10px 20px",
                    backgroundColor: "#1ca6c9",
                    color: "white",
                    border: "none",
                    borderRadius: "6px",
                    cursor: "pointer",
                  }}
                >
                  Submit Another
                </button>
              </div>
            ) : (
              <form onSubmit={handleSubmit} style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
                <div>
                  <label style={{ display: "block", marginBottom: "8px", fontWeight: "500", color: "#333" }}>
                    AI Localization & Accuracy Rating
                  </label>
                  <div style={{ display: "flex", gap: "10px" }}>
                    {[1, 2, 3, 4, 5].map((star) => (
                      <span
                        key={star}
                        onClick={() => setRating(star)}
                        style={{
                          fontSize: "24px",
                          cursor: "pointer",
                          color: star <= rating ? "#f59e0b" : "#cbd5e1",
                        }}
                      >
                        ★
                      </span>
                    ))}
                  </div>
                </div>

                <div>
                  <label style={{ display: "block", marginBottom: "8px", fontWeight: "500", color: "#333" }}>
                    Comments / Suggestions
                  </label>
                  <textarea
                    value={comments}
                    onChange={(e) => setComments(e.target.value)}
                    required
                    placeholder="Did the Grad-CAM++ bounding boxes highlight the right region? Any UI or model notes?"
                    style={{
                      width: "100%",
                      minHeight: "120px",
                      padding: "12px",
                      borderRadius: "6px",
                      border: "1px solid #cbd5e1",
                      fontSize: "14px",
                      resize: "vertical",
                      fontFamily: "inherit",
                    }}
                  />
                </div>

                <button
                  type="submit"
                  disabled={submitting}
                  style={{
                    padding: "12px 24px",
                    backgroundColor: "#105c70",
                    color: "white",
                    border: "none",
                    borderRadius: "6px",
                    cursor: "pointer",
                    fontWeight: "bold",
                    fontSize: "15px",
                    alignSelf: "flex-start",
                  }}
                >
                  {submitting ? "Saving..." : "Submit Feedback"}
                </button>
              </form>
            )}
          </div>

          {recentFeedback.length > 0 && (
            <div className="card" style={{ maxWidth: "640px", margin: "0 auto" }}>
              <h3 style={{ marginBottom: "14px", color: "#105c70" }}>Recent Saved Feedback</h3>
              {recentFeedback.map((fb) => (
                <div key={fb.id} style={{ padding: "10px 0", borderBottom: "1px solid #e2e8f0" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", fontSize: "0.85rem", color: "#475569" }}>
                    <strong>{fb.doctorName}</strong>
                    <span>{"★".repeat(fb.rating)} · {fb.createdAt}</span>
                  </div>
                  <p style={{ margin: "6px 0 0 0", color: "#1e293b", fontSize: "0.92rem" }}>{fb.comments}</p>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default Feedback;
