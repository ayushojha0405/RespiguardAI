import React from "react";
import "../styles/Skeleton.css";

export const SkeletonLine = ({ width = "100%", height = 16 }) => (
  <div className="skeleton-block" style={{ width, height }} />
);

export const SkeletonCard = ({ lines = 2 }) => (
  <div className="skeleton-card" aria-hidden="true">
    <SkeletonLine width="55%" height={14} />
    {Array.from({ length: lines }).map((_, idx) => (
      <SkeletonLine key={idx} width={idx === 0 ? "40%" : "85%"} height={idx === 0 ? 30 : 14} />
    ))}
  </div>
);
