import React, { useState } from "react";
import Sidebar from "./Sidebar";
import Footer from "./Footer";
import "../styles/HelpDocs.css";

const faqs = [
  {
    question: "What image formats does the AI accept?",
    answer: "The upload workflow accepts standard .jpg, .jpeg, and .png chest X-ray images (up to 20 MB).",
  },
  {
    question: "Which AI models power RespiGuard AI?",
    answer:
      "By default, RespiGuard runs a Dual-Model Multi-Resolution Ensemble combining TorchXRayVision ResNet-50 (512x512, trained with the VinDr-CXR cohort) and DenseNet-121 (224x224, multi-cohort). You can also switch between individual models in Pending Queue and Test Lab.",
  },
  {
    question: "How are the heatmaps and bounding boxes generated?",
    answer:
      "Bounding boxes and TURBO heatmaps are produced using Grad-CAM++ computed on pre-sigmoid logits (ResNet-50 layer4 at 16x16 and DenseNet-121 denseblock4 at 7x7), mapped back to the exact center-cropped coordinates of the original X-ray. These are weakly-supervised attention localizations, not radiologist-drawn ground-truth detection boxes.",
  },
  {
    question: "Are patient records and PDFs permanently saved?",
    answer:
      "Yes. Patient metadata (including gender and exam date), structured detections, bounding-box coordinates, model latency, and unique per-scan images/PDFs are saved in SQLite and flask-backend/temp_images/. Deleting a scan removes both its database row and generated artifacts.",
  },
  {
    question: "Why does the Dashboard show live counts instead of a fixed 92.4% accuracy chart?",
    answer:
      "The local VinDr-CXR image dump does not include ground-truth CSV annotation labels, so Dashboard and Analytics now display real metrics computed from SQLite instead of placeholder benchmark numbers.",
  },
];

const HelpDocs = () => {
  const [openIndex, setOpenIndex] = useState(null);

  const toggleFAQ = (index) => {
    setOpenIndex(openIndex === index ? null : index);
  };

  return (
    <div className="dashboard-container">
      <div className="main-section">
        <Sidebar />
        <div className="dashboard-content">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "32px", borderBottom: "1px solid rgba(16, 92, 112, 0.1)", paddingBottom: "16px" }}>
            <h1 style={{ margin: 0, borderBottom: "none", paddingBottom: 0 }}>Help & Documentation</h1>
            <img src="/images/nalco.jpg" alt="NALCO Logo" style={{ height: "40px", objectFit: "contain" }} />
          </div>

          <div className="docs-grid">
            <div className="docs-left">
              <div className="docs-card">
                <h3>Quick Start Guide</h3>
                <ol className="docs-list">
                  <li><strong>Upload Scan:</strong> Go to <em>Report Scan</em>, enter patient details, and upload a chest X-ray (.jpg/.jpeg/.png).</li>
                  <li><strong>Select Model & Run:</strong> Open <em>Pending Queue</em>, pick Ensemble / ResNet-50 (512px) / DenseNet-121 (224px), and click <em>Start Testing</em>.</li>
                  <li><strong>Inspect Localization:</strong> Review the side-by-side <em>Bounding Boxes</em> + <em>Grad-CAM++ Heatmap</em>, agreement scores, and PDF report.</li>
                  <li><strong>Benchmark:</strong> Use <em>Test Lab</em> to compare model modes on random VinDr-CXR test images.</li>
                </ol>
              </div>

              <div className="docs-card support-card">
                <h3>System Workflow</h3>
                <p>React (JWT Auth) → Flask API → Multi-Res Ensemble (ResNet-50-512 + DenseNet-121-224) → Grad-CAM++ Heatmaps & Bounding Boxes → ReportLab PDF + SQLite.</p>
              </div>
            </div>

            <div className="docs-right">
              <div className="docs-card">
                <h3 style={{ marginBottom: "20px" }}>Frequently Asked Questions</h3>
                <div className="faq-container">
                  {faqs.map((faq, index) => (
                    <div key={index} className={`faq-item ${openIndex === index ? "active" : ""}`}>
                      <button className="faq-question" onClick={() => toggleFAQ(index)}>
                        {faq.question}
                        <span className="arrow">{openIndex === index ? "−" : "+"}</span>
                      </button>
                      <div className="faq-answer-wrapper" style={{ maxHeight: openIndex === index ? "240px" : "0" }}>
                        <div className="faq-answer">{faq.answer}</div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>
      <Footer />
    </div>
  );
};

export default HelpDocs;
