import React from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { clearSession } from "../config";
import "./../styles/Sidebar.css";

const Sidebar = () => {
  const navigate = useNavigate();

  const handleLogout = (e) => {
    e.preventDefault();
    clearSession();
    navigate("/login");
  };

  return (
    <div className="sidebar">
      <div className="logo">RespiGuard AI</div>
      <nav className="nav-links">
        <NavLink to="/dashboard">Dashboard</NavLink>
        <NavLink to="/reportscan">Report Scan</NavLink>
        <NavLink to="/Check">Pending Queue</NavLink>
        <NavLink to="/history">History</NavLink>
        <NavLink to="/analytics">Analytics</NavLink>
        <NavLink to="/testlab">Test Lab</NavLink>
        <NavLink to="/helpdocs">Help & Docs</NavLink>
        <NavLink to="/feedback">Feedback</NavLink>
      </nav>
      <div className="bottom-links">
        <NavLink to="/myprofile">My Profile</NavLink>
        <a href="/login" onClick={handleLogout}>Logout</a>
      </div>
    </div>
  );
};

export default Sidebar;
