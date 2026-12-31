import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { API_BASE } from "../config";
import "./../styles/LoginPage.css";
import Header from "./Header";
import Footer from "./Footer";

const LoginPage = () => {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");
    setSubmitting(true);

    try {
      const response = await fetch(`${API_BASE}/api/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });

      const data = await response.json().catch(() => ({}));

      if (response.ok) {
        localStorage.setItem("doctorUsername", data.doctorUsername);
        localStorage.setItem("userRole", data.role || "doctor");
        localStorage.setItem("token", data.token);
        navigate("/dashboard", { state: { doctorUsername: data.doctorUsername } });
      } else if (response.status === 429) {
        setError(data.error || "Too many login attempts. Please wait a minute and try again.");
      } else {
        setError(data.error || "Invalid credentials");
      }
    } catch (err) {
      console.error(err);
      setError("Error connecting to server. Is the Flask backend running?");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <>
      <Header />
      <div className="login-container">
        <h2>Staff Login</h2>
        <form onSubmit={handleSubmit}>
          <input
            type="text"
            placeholder="Username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            required
          />
          <input
            type="password"
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />

          <button type="submit" disabled={submitting}>
            {submitting ? "Signing in..." : "Login"}
          </button>
        </form>

        <p style={{ fontSize: "0.78rem", color: "#64748b", marginTop: "12px", textAlign: "center" }}>
          Protected by JWT authentication &amp; server-side rate limiting.
        </p>

        {error && <p className="error">{error}</p>}
      </div>
      <Footer />
    </>
  );
};

export default LoginPage;
