import React, { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { apiFetch } from "../config";
import { useDoctorName } from "../hooks/useDoctorName";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import { SkeletonCard } from "./Skeleton";
import "./../styles/Dashboard.css";

const COLORS = ["#1ca6c9", "#36bfe3", "#105c70"];

const Dashboard = () => {
  const doctorUsername = useDoctorName();

  const [analytics, setAnalytics] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    apiFetch("/api/analytics")
      .then((res) => {
        if (!res.ok) throw new Error("Failed to load live analytics.");
        return res.json();
      })
      .then(setAnalytics)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  const summary = analytics?.summary || {};
  const modelInfo = analytics?.modelInfo || {};
  const statusData = (analytics?.statusDistribution || []).filter((d) => d.value > 0);
  const monthlyVolume = analytics?.monthlyVolume || [];
  const diseaseDist = analytics?.diseaseDistribution || [];

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Hello, Dr. {doctorUsername}</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          {error && (
            <div style={{ padding: "12px 16px", background: "#fee2e2", color: "#991b1b", borderRadius: "8px", marginBottom: "16px" }}>
              {error}
            </div>
          )}

          <div className="summary-cards">
            {loading ? (
              <>
                <div style={{ flex: 1, minWidth: 160 }}><SkeletonCard lines={1} /></div>
                <div style={{ flex: 1, minWidth: 160 }}><SkeletonCard lines={1} /></div>
                <div style={{ flex: 1, minWidth: 160 }}><SkeletonCard lines={1} /></div>
                <div style={{ flex: 1, minWidth: 160 }}><SkeletonCard lines={1} /></div>
              </>
            ) : (
              <>
                <div className="card">
                  <h3>Total Patients</h3>
                  <p>{summary.totalPatients ?? "—"}</p>
                </div>
                <div className="card">
                  <h3>Completed Scans</h3>
                  <p>{summary.completedScans ?? "—"}</p>
                </div>
                <div className="card">
                  <h3>Pending Queue</h3>
                  <p>{summary.pendingScans ?? "—"}</p>
                </div>
                <div className="card">
                  <h3>Avg Inference</h3>
                  <p>{summary.avgInferenceMs != null ? `${summary.avgInferenceMs} ms` : "—"}</p>
                </div>
              </>
            )}
          </div>

          <div className="charts-section">
            <div className="chart-card">
              <h3>Monthly Completed Scans (Live DB)</h3>
              {monthlyVolume.length > 0 ? (
                <ResponsiveContainer width="100%" height={280}>
                  <LineChart data={monthlyVolume}>
                    <Line type="monotone" dataKey="scans" name="Scans" stroke="#16819c" strokeWidth={3} />
                    <CartesianGrid stroke="#e2e8f0" />
                    <XAxis dataKey="month" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                  </LineChart>
                </ResponsiveContainer>
              ) : (
                <p style={{ color: "#64748b", padding: "60px 0", textAlign: "center" }}>
                  Run scans from Pending Queue to populate live trends.
                </p>
              )}
            </div>

            <div className="chart-card">
              <h3>Screening Status Distribution (Live DB)</h3>
              {statusData.length > 0 ? (
                <ResponsiveContainer width="100%" height={280}>
                  <PieChart>
                    <Pie
                      data={statusData}
                      cx="50%"
                      cy="50%"
                      outerRadius={95}
                      dataKey="value"
                      label={({ name, percent }) => `${name} ${(percent * 100).toFixed(0)}%`}
                    >
                      {statusData.map((_, index) => (
                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <p style={{ color: "#64748b", padding: "60px 0", textAlign: "center" }}>
                  No completed scans recorded yet.
                </p>
              )}
            </div>
          </div>

          <div className="charts-section" style={{ marginTop: "20px" }}>
            <div className="chart-card" style={{ width: "100%" }}>
              <h3>Detected Pathology Counts & Active AI Pipeline</h3>
              <p style={{ color: "#475569", marginBottom: "15px", fontSize: "14px" }}>
                <strong>Pipeline:</strong> {modelInfo.defaultMode || "ensemble"} &nbsp;|&nbsp;{" "}
                <strong>Hardware:</strong> {modelInfo.deviceName || "—"} &nbsp;|&nbsp;{" "}
                <strong>Localization:</strong> {modelInfo.localizationMethod || "Grad-CAM++"}
              </p>
              {diseaseDist.length > 0 ? (
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={diseaseDist} margin={{ top: 5, right: 20, left: 0, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="name" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="value" name="Detected Scans" fill="#1ca6c9" />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <p style={{ color: "#64748b", padding: "40px 0", textAlign: "center" }}>
                  Live pathology breakdown will appear after completed scans are recorded.
                </p>
              )}
            </div>
          </div>
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default Dashboard;
