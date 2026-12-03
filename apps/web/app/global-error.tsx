"use client";

export default function GlobalError({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <html lang="en">
      <body style={{ background: "#0b0e14", color: "#e8ecf4", fontFamily: "system-ui", display: "flex", minHeight: "100vh", alignItems: "center", justifyContent: "center" }}>
        <div style={{ textAlign: "center" }}>
          <p style={{ fontFamily: "monospace", color: "#f5b04c", letterSpacing: "0.2em", fontSize: 12 }}>SCHEMADRIFT</p>
          <h1 style={{ marginTop: 8 }}>Something broke</h1>
          <button onClick={reset} style={{ marginTop: 16, padding: "10px 20px", borderRadius: 8, border: "1px solid #2b3446", background: "#171c28", color: "inherit", cursor: "pointer" }}>
            Try again
          </button>
        </div>
      </body>
    </html>
  );
}
