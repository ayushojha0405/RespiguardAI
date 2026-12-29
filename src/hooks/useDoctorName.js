import { useEffect, useState } from "react";
import {
  apiFetch,
  getCachedDoctorName,
  setCachedDoctorName,
  stripDoctorPrefix,
} from "../config";

export const useDoctorName = () => {
  const [doctorName, setDoctorName] = useState(getCachedDoctorName);

  useEffect(() => {
    let active = true;
    const token = localStorage.getItem("token");
    if (!token) return undefined;

    apiFetch("/api/profile")
      .then((res) => (res.ok ? res.json() : null))
      .then((data) => {
        if (!active || !data?.fullname) return;
        setCachedDoctorName(data.fullname);
        setDoctorName(stripDoctorPrefix(data.fullname) || "Doctor");
      })
      .catch(() => {
        // Keep cached/fallback username if offline
      });

    return () => {
      active = false;
    };
  }, []);

  return doctorName;
};
