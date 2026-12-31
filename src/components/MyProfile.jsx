import React, { useEffect, useState } from "react";
import { apiFetch, setCachedDoctorName } from "../config";
import { useToast } from "../context/ToastContext";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import "../styles/MyProfile.css";

const EDIT_FIELDS = [
  ["fullname", "Full Name"],
  ["email", "Email"],
  ["phone", "Phone"],
  ["qualification", "Qualification"],
  ["specialization", "Specialization"],
  ["experience", "Experience"],
  ["hospital", "Hospital"],
  ["availability", "Availability"],
  ["address", "Address"],
];

const MyProfile = () => {
  const { addToast } = useToast();
  const [profile, setProfile] = useState(null);
  const [draft, setDraft] = useState({});
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState(null);
  const [pwForm, setPwForm] = useState({ currentPassword: "", newPassword: "", confirmPassword: "" });
  const [savingPw, setSavingPw] = useState(false);

  useEffect(() => {
    apiFetch("/api/profile")
      .then((res) => {
        if (!res.ok) throw new Error("Failed to load profile.");
        return res.json();
      })
      .then((data) => {
        setProfile(data);
        setDraft(data);
        setCachedDoctorName(data.fullname);
      })
      .catch((err) => setStatus({ type: "error", message: err.message }));
  }, []);

  const handleSave = async (e) => {
    e.preventDefault();
    setSaving(true);
    setStatus(null);
    try {
      const res = await apiFetch("/api/profile", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(draft),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to update profile.");
      setProfile(data);
      setDraft(data);
      setCachedDoctorName(data.fullname);
      setEditing(false);
      setStatus({ type: "success", message: "Profile updated successfully." });
      addToast("Profile saved.", "success");
    } catch (err) {
      setStatus({ type: "error", message: err.message });
      addToast(err.message, "error");
    } finally {
      setSaving(false);
    }
  };

  const handleChangePassword = async (e) => {
    e.preventDefault();
    if (pwForm.newPassword.length < 8) {
      addToast("New password must be at least 8 characters.", "error");
      return;
    }
    if (pwForm.newPassword !== pwForm.confirmPassword) {
      addToast("New passwords do not match.", "error");
      return;
    }
    setSavingPw(true);
    try {
      const res = await apiFetch("/api/change-password", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          currentPassword: pwForm.currentPassword,
          newPassword: pwForm.newPassword,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to update password.");
      setPwForm({ currentPassword: "", newPassword: "", confirmPassword: "" });
      addToast("Password updated successfully.", "success");
    } catch (err) {
      addToast(err.message, "error");
    } finally {
      setSavingPw(false);
    }
  };

  const display = profile || {
    fullname: `Dr. ${localStorage.getItem("doctorUsername") || "Doctor"}`,
    qualification: "Loading...",
    specialization: "",
    experience: "—",
    scansHandled: 0,
    role: "doctor",
  };

  const initial = (display.fullname || "D").replace(/^Dr\.\s*/i, "").charAt(0).toUpperCase() || "D";

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content profile-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>My Profile</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          {status && (
            <div
              style={{
                maxWidth: "800px",
                margin: "0 auto 16px auto",
                padding: "10px 14px",
                borderRadius: "8px",
                background: status.type === "success" ? "#dcfce7" : "#fee2e2",
                color: status.type === "success" ? "#166534" : "#991b1b",
              }}
            >
              {status.message}
            </div>
          )}

          <div className="profile-id-card">
            <div className="profile-header-banner"></div>
            <div className="profile-body">
              <div className="profile-avatar-wrapper">
                <div className="profile-avatar">{initial}</div>
              </div>

              <div className="profile-details">
                <h2 className="profile-name">{display.fullname}</h2>
                <p className="profile-title">
                  {display.qualification} {display.specialization ? `- ${display.specialization}` : ""}
                </p>

                <div className="profile-stats">
                  <div className="stat-box">
                    <h4>Experience</h4>
                    <p>{display.experience || "N/A"}</p>
                  </div>
                  <div className="stat-box">
                    <h4>Scans Handled</h4>
                    <p>{display.scansHandled ?? 0}</p>
                  </div>
                  <div className="stat-box">
                    <h4>Role</h4>
                    <p style={{ textTransform: "capitalize" }}>{display.role || "Doctor"}</p>
                  </div>
                </div>

                {editing ? (
                  <form onSubmit={handleSave}>
                    <div className="profile-info-grid">
                      {EDIT_FIELDS.map(([key, label]) => (
                        <div className="info-item" key={key}>
                          <label className="info-label" htmlFor={`prof-${key}`}>{label}</label>
                          <input
                            id={`prof-${key}`}
                            type="text"
                            value={draft[key] || ""}
                            onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                            style={{
                              padding: "8px 10px",
                              borderRadius: "6px",
                              border: "1px solid #cbd5e1",
                              fontSize: "14px",
                            }}
                          />
                        </div>
                      ))}
                    </div>
                    <div style={{ display: "flex", gap: "10px" }}>
                      <button type="submit" className="edit-profile-btn" disabled={saving}>
                        {saving ? "Saving..." : "Save Changes"}
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setDraft(profile || {});
                          setEditing(false);
                        }}
                        style={{
                          padding: "12px 24px",
                          borderRadius: "8px",
                          border: "1px solid #cbd5e1",
                          background: "#ffffff",
                          cursor: "pointer",
                          fontWeight: 600,
                        }}
                      >
                        Cancel
                      </button>
                    </div>
                  </form>
                ) : (
                  <>
                    <div className="profile-info-grid">
                      <div className="info-item">
                        <span className="info-label">Email</span>
                        <span className="info-value">{display.email || "—"}</span>
                      </div>
                      <div className="info-item">
                        <span className="info-label">Phone</span>
                        <span className="info-value">{display.phone || "—"}</span>
                      </div>
                      <div className="info-item">
                        <span className="info-label">Hospital</span>
                        <span className="info-value">{display.hospital || "—"}</span>
                      </div>
                      <div className="info-item">
                        <span className="info-label">Availability</span>
                        <span className="info-value">{display.availability || "—"}</span>
                      </div>
                      <div className="info-item" style={{ gridColumn: "1 / -1" }}>
                        <span className="info-label">Address</span>
                        <span className="info-value">{display.address || "—"}</span>
                      </div>
                    </div>

                    <button
                      type="button"
                      className="edit-profile-btn"
                      onClick={() => setEditing(true)}
                      disabled={!profile}
                    >
                      Edit Profile
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>

          <div className="profile-id-card" style={{ marginTop: "24px", padding: "24px" }}>
            <h3 style={{ marginTop: 0, color: "#105c70" }}>Change Password</h3>
            <form onSubmit={handleChangePassword} style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(180px, 1fr))", gap: "12px", alignItems: "end" }}>
              <input
                type="password"
                placeholder="Current password"
                value={pwForm.currentPassword}
                onChange={(e) => setPwForm({ ...pwForm, currentPassword: e.target.value })}
                required
                style={{ padding: "10px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              />
              <input
                type="password"
                placeholder="New password (min 8 chars)"
                value={pwForm.newPassword}
                onChange={(e) => setPwForm({ ...pwForm, newPassword: e.target.value })}
                minLength={8}
                required
                style={{ padding: "10px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              />
              <input
                type="password"
                placeholder="Confirm new password"
                value={pwForm.confirmPassword}
                onChange={(e) => setPwForm({ ...pwForm, confirmPassword: e.target.value })}
                minLength={8}
                required
                style={{ padding: "10px 12px", borderRadius: "6px", border: "1px solid #cbd5e1" }}
              />
              <button type="submit" className="edit-profile-btn" disabled={savingPw}>
                {savingPw ? "Updating..." : "Update Password"}
              </button>
            </form>
          </div>
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default MyProfile;
