import React, { useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { API_BASE, getAuthHeaders } from "../config";
import Footer from "./Footer";
import Sidebar from "./Sidebar";
import "../styles/Dashboard.css";

const COLORS = ["#105c70", "#1ca6c9", "#36bfe3", "#64b4c8", "#bceaf6", "#0ea5e9", "#0369a1", "#155e75"];

const Analytics = () => {
  const [analytics, setAnalytics] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetch(`${API_BASE}/api/analytics`, { headers: getAuthHeaders() })
      .then((res) => {
        if (!res.ok) throw new Error("Could not fetch analytics.");
        return res.json();
      })
      .then(setAnalytics)
      .catch((err) => setError(err.message));
  }, []);

  const monthlyVolume = analytics?.monthlyVolume || [];
  const demographics = analytics?.demographics || [];
  const diseaseDistribution = analytics?.diseaseDistribution || [];
  const modelUsage = analytics?.modelUsage || [];

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "24px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Live Analytics</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          {error && (
            <div style={{ padding: "12px 16px", background: "#fee2e2", color: "#991b1b", borderRadius: "8px", marginBottom: "16px" }}>
              {error}
            </div>
          )}

          <div className="charts-section">
            <div className="chart-card" style={{ width: "100%" }}>
              <h3>Scan Volume Trend (SQLite Records)</h3>
              {monthlyVolume.length > 0 ? (
                <ResponsiveContainer width="100%" height={280}>
                  <AreaChart data={monthlyVolume} margin={{ top: 10, right: 30, left: 0, bottom: 0 }}>
                    <defs>
                      <linearGradient id="colorScans" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="5%" stopColor="#1ca6c9" stopOpacity={0.8} />
                        <stop offset="95%" stopColor="#1ca6c9" stopOpacity={0} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="month" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Area type="monotone" dataKey="scans" stroke="#105c70" fillOpacity={1} fill="url(#colorScans)" />
                  </AreaChart>
                </ResponsiveContainer>
              ) : (
                <p style={{ color: "#64748b", padding: "50px 0", textAlign: "center" }}>No scan history recorded yet.</p>
              )}
            </div>
          </div>

          <div className="charts-section" style={{ marginTop: "24px" }}>
            <div className="chart-card">
              <h3>Patient Demographics (Age & Gender)</h3>
              {demographics.length > 0 ? (
                <ResponsiveContainer width="100%" height={280}>
                  <BarChart data={demographics} margin={{ top: 20, right: 20, left: 0, bottom: 5 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="ageGroup" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Legend />
                    <Bar dataKey="male" name="Male" stackId="a" fill="#105c70" />
                    <Bar dataKey="female" name="Female" stackId="a" fill="#1ca6c9" />
                    <Bar dataKey="other" name="Other / Unrecorded" stackId="a" fill="#94a3b8" />
                  </BarChart>
                </ResponsiveContainer>
              ) : (
                <p style={{ color: "#64748b", padding: "50px 0", textAlign: "center" }}>No patient records available.</p>
              )}
            </div>

            <div className="chart-card">
              <h3>Top Detected Abnormalities</h3>
              {diseaseDistribution.length > 0 ? (
                <ResponsiveContainer width="100%" height={280}>
                  <PieChart>
                    <Pie
                      data={diseaseDistribution}
                      cx="50%"
                      cy="50%"
                      innerRadius={55}
                      outerRadius={95}
                      paddingAngle={4}
                      dataKey="value"
                      label={({ name, percent }) => `${name} ${(percent * 100).toFixed(0)}%`}
                    >
                      {diseaseDistribution.map((_, index) => (
                        <Cell key={`cell-${index}`} fill={COLORS[index % COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip />
                  </PieChart>
                </ResponsiveContainer>
              ) : (
                <p style={{ color: "#64748b", padding: "50px 0", textAlign: "center" }}>No detected abnormalities yet.</p>
              )}
            </div>
          </div>

          {modelUsage.length > 0 && (
            <div className="charts-section" style={{ marginTop: "24px" }}>
              <div className="chart-card" style={{ width: "100%" }}>
                <h3>Model Mode Usage Breakdown</h3>
                <ResponsiveContainer width="100%" height={240}>
                  <BarChart data={modelUsage}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="model" />
                    <YAxis allowDecimals={false} />
                    <Tooltip />
                    <Bar dataKey="count" name="Completed Scans" fill="#105c70" />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default Analytics;
