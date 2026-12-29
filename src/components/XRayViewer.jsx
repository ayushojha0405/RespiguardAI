import React, { useCallback, useEffect, useRef, useState } from "react";
import "../styles/XRayViewer.css";

const MIN_ZOOM = 1;
const MAX_ZOOM = 5;

const XRayViewer = ({ src, alt = "Chest X-Ray Viewer" }) => {
  const containerRef = useRef(null);
  const viewportRef = useRef(null);
  const dragRef = useRef({ dragging: false, startX: 0, startY: 0, originX: 0, originY: 0 });

  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [brightness, setBrightness] = useState(100);
  const [contrast, setContrast] = useState(100);
  const [inverted, setInverted] = useState(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [dragging, setDragging] = useState(false);

  const clampZoom = (z) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, Number(z.toFixed(2))));

  const handleReset = useCallback(() => {
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setBrightness(100);
    setContrast(100);
    setInverted(false);
  }, []);

  const adjustZoom = (delta) => {
    setZoom((prev) => {
      const next = clampZoom(prev + delta);
      if (next === 1) setPan({ x: 0, y: 0 });
      return next;
    });
  };

  useEffect(() => {
    const vp = viewportRef.current;
    if (!vp) return undefined;
    const onWheel = (e) => {
      e.preventDefault();
      const delta = e.deltaY < 0 ? 0.25 : -0.25;
      setZoom((prev) => {
        const next = clampZoom(prev + delta);
        if (next === 1) setPan({ x: 0, y: 0 });
        return next;
      });
    };
    vp.addEventListener("wheel", onWheel, { passive: false });
    return () => vp.removeEventListener("wheel", onWheel);
  }, []);

  useEffect(() => {
    const onFsChange = () => {
      setIsFullscreen(Boolean(document.fullscreenElement === containerRef.current));
    };
    document.addEventListener("fullscreenchange", onFsChange);
    return () => document.removeEventListener("fullscreenchange", onFsChange);
  }, []);

  const handlePointerDown = (e) => {
    if (zoom <= 1) return;
    dragRef.current = {
      dragging: true,
      startX: e.clientX,
      startY: e.clientY,
      originX: pan.x,
      originY: pan.y,
    };
    setDragging(true);
    if (e.currentTarget.setPointerCapture) {
      e.currentTarget.setPointerCapture(e.pointerId);
    }
  };

  const handlePointerMove = (e) => {
    if (!dragRef.current.dragging) return;
    const dx = e.clientX - dragRef.current.startX;
    const dy = e.clientY - dragRef.current.startY;
    setPan({ x: dragRef.current.originX + dx, y: dragRef.current.originY + dy });
  };

  const handlePointerUp = () => {
    dragRef.current.dragging = false;
    setDragging(false);
  };

  const handleDoubleClick = () => {
    if (zoom > 1) {
      setZoom(1);
      setPan({ x: 0, y: 0 });
    } else {
      setZoom(2);
    }
  };

  const toggleFullscreen = async () => {
    if (!containerRef.current) return;
    try {
      if (document.fullscreenElement === containerRef.current) {
        await document.exitFullscreen();
      } else if (containerRef.current.requestFullscreen) {
        await containerRef.current.requestFullscreen();
      }
    } catch {
      // Browser may block fullscreen outside user gesture
    }
  };

  const cursorStyle = zoom <= 1 ? "zoom-in" : dragging ? "grabbing" : "grab";
  const filterCss = `brightness(${brightness}%) contrast(${contrast}%) ${inverted ? "invert(1)" : ""}`.trim();

  return (
    <div className="xray-viewer" ref={containerRef}>
      <div className="xray-toolbar">
        <div className="xray-tool-group">
          <button type="button" className="xray-tool-btn" onClick={() => adjustZoom(-0.25)} title="Zoom out">
            −
          </button>
          <span className="xray-zoom-readout">{Math.round(zoom * 100)}%</span>
          <button type="button" className="xray-tool-btn" onClick={() => adjustZoom(0.25)} title="Zoom in">
            +
          </button>
        </div>

        <div className="xray-tool-group">
          <label className="xray-slider-label">
            <span>Bright</span>
            <input
              type="range"
              min="50"
              max="200"
              value={brightness}
              onChange={(e) => setBrightness(Number(e.target.value))}
            />
          </label>
          <label className="xray-slider-label">
            <span>Contrast</span>
            <input
              type="range"
              min="50"
              max="250"
              value={contrast}
              onChange={(e) => setContrast(Number(e.target.value))}
            />
          </label>
        </div>

        <div className="xray-tool-group">
          <button
            type="button"
            className={`xray-tool-btn ${inverted ? "active" : ""}`}
            onClick={() => setInverted((v) => !v)}
          >
            Invert
          </button>
          <button type="button" className="xray-tool-btn" onClick={handleReset}>
            Reset
          </button>
          <button type="button" className="xray-tool-btn" onClick={toggleFullscreen}>
            {isFullscreen ? "Exit Full" : "Fullscreen"}
          </button>
        </div>
      </div>

      <div
        ref={viewportRef}
        className="xray-viewport"
        style={{ cursor: cursorStyle }}
        onPointerDown={handlePointerDown}
        onPointerMove={handlePointerMove}
        onPointerUp={handlePointerUp}
        onPointerCancel={handlePointerUp}
        onPointerLeave={handlePointerUp}
        onDoubleClick={handleDoubleClick}
      >
        <img
          src={src}
          alt={alt}
          draggable={false}
          style={{
            transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom})`,
            filter: filterCss,
          }}
        />
        <span className="xray-hint">Scroll to zoom · Double-click 2× · Drag to pan</span>
      </div>
    </div>
  );
};

export default XRayViewer;
