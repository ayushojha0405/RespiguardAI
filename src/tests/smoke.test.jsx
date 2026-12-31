import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, test, vi } from "vitest";
import App from "../App";
import Sidebar from "../components/Sidebar";
import XRayViewer from "../components/XRayViewer";
import { ToastProvider, useToast } from "../context/ToastContext";

// Recharts ResponsiveContainer relies on ResizeObserver in jsdom
beforeEach(() => {
  global.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  };
  localStorage.clear();
  window.history.pushState({}, "", "/");
});

afterEach(() => {
  vi.restoreAllMocks();
});

describe("RespiguardAI frontend smoke tests", () => {
  test("renders landing page with accurate pathology metric", () => {
    render(<App />);
    expect(screen.getAllByText(/RespiGuard AI/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Pathologies Screened/i)).toBeInTheDocument();
  });

  test("redirects unauthenticated users from protected route to login", () => {
    window.history.pushState({}, "", "/dashboard");
    render(<App />);
    expect(screen.getByText(/Doctor Login/i)).toBeInTheDocument();
  });

  test("XRayViewer supports zoom, invert, and reset controls", () => {
    render(<XRayViewer src="data:image/png;base64,AAAA" alt="Test CXR" />);
    expect(screen.getByText("100%")).toBeInTheDocument();

    fireEvent.click(screen.getByTitle("Zoom in"));
    expect(screen.getByText("125%")).toBeInTheDocument();

    const invertBtn = screen.getByRole("button", { name: /Invert/i });
    fireEvent.click(invertBtn);
    expect(invertBtn.className).toContain("active");

    fireEvent.click(screen.getByRole("button", { name: /Reset/i }));
    expect(screen.getByText("100%")).toBeInTheDocument();
    expect(invertBtn.className).not.toContain("active");
  });

  test("Sidebar renders Compare link and toggles mobile drawer", () => {
    render(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>
    );
    expect(screen.getByRole("link", { name: /Compare/i })).toHaveAttribute("href", "/compare");
    const toggle = screen.getByRole("button", { name: /Toggle navigation menu/i });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });

  test("ToastProvider shows and dismisses toast messages", () => {
    const Trigger = () => {
      const { addToast } = useToast();
      return (
        <button type="button" onClick={() => addToast("Saved scan!", "success", 0)}>
          Notify
        </button>
      );
    };
    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>
    );
    fireEvent.click(screen.getByRole("button", { name: "Notify" }));
    expect(screen.getByText("Saved scan!")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Dismiss notification/i }));
    expect(screen.queryByText("Saved scan!")).not.toBeInTheDocument();
  });
});
