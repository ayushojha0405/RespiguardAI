import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { API_BASE } from "../config";
import "./../styles/LoginPage.css";
import Header from "./Header";
import Footer from "./Footer";

const LoginPage = () => {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [captcha, setCaptcha] = useState("");
  const [captchaInput, setCaptchaInput] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const navigate = useNavigate();

  useEffect(() => {
    generateCaptcha();
  }, []);

  const generateCaptcha = () => {
    const random = Math.floor(10000 + Math.random() * 90000).toString();
    setCaptcha(random);
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError("");

    if (captchaInput !== captcha) {
      setError("Incorrect CAPTCHA");
      generateCaptcha();
      setCaptchaInput("");
      return;
    }

    setSubmitting(true);
    try {
      const response = await fetch(`${API_BASE}/api/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username, password }),
      });

      const data = await response.json();

      if (response.ok) {
        localStorage.setItem("doctorUsername", data.doctorUsername);
        localStorage.setItem("token", data.token);
        navigate("/dashboard", { state: { doctorUsername: data.doctorUsername } });
      } else {
        setError(data.error || "Invalid credentials");
        generateCaptcha();
        setCaptchaInput("");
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
        <h2>Doctor Login</h2>
        <form onSubmit={handleSubmit}>
          <input
            type="text"
            placeholder="Username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
          />
          <input
            type="password"
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />

          <div className="captcha-container">
            <div className="captcha-display">{captcha}</div>
            <input
              type="text"
              placeholder="Enter Captcha"
              value={captchaInput}
              onChange={(e) => setCaptchaInput(e.target.value)}
              required
            />
          </div>

          <button type="submit" disabled={submitting}>
            {submitting ? "Signing in..." : "Login"}
          </button>
        </form>

        {error && <p className="error">{error}</p>}
      </div>
      <Footer />
    </>
  );
};

export default LoginPage;
