/**
 * Design preview harness for the AI Fix review surface.
 *
 *   npm run dev   ->   http://localhost:3000/preview.html
 *   ?state=loading | ?state=error | ?state=nofix
 *
 * It renders the real <AIFixModal /> against a stubbed API so the layout can be
 * reviewed without running a scan.
 */
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import "@/index.css";
import { AIFixModal } from "@/components/AIFixReview";
import { ScanResultsModal, type ScanResult } from "@/components/ScanFindings";
import Dashboard from "@/pages/dashboard";

const mockDiff = `@@ -86,9 +86,11 @@ public void handleRequest(HttpServletRequest req) {
     String token = req.getParameter("token");
     String b64token = token.replace('-', '+').replace('_', '/');
 
-    try (ObjectInputStream ois =
-        new ObjectInputStream(new ByteArrayInputStream(Base64.getDecoder().decode(b64token)))) {
+    try (SafeObjectInputStream ois =
+        new SafeObjectInputStream(
+            new ByteArrayInputStream(Base64.getDecoder().decode(b64token)))) {
       Object o = ois.readObject();
       if (!(o instanceof VulnerableTaskHolder)) {
         throw new IllegalArgumentException("unexpected payload");
       }
@@ -96,6 +98,24 @@ public void handleRequest(HttpServletRequest req) {
     }
   }
 
+  /**
+   * ObjectInputStream that only resolves allow-listed classes, preventing
+   * deserialization of arbitrary user-supplied classes (CWE-502).
+   */
+  private static class SafeObjectInputStream extends ObjectInputStream {
+    private SafeObjectInputStream(ByteArrayInputStream in) throws IOException {
+      super(in);
+    }
+
+    @Override
+    protected Class<?> resolveClass(ObjectStreamClass desc)
+        throws IOException, ClassNotFoundException {
+      String name = desc.getName();
+      if (!ALLOWED_CLASSES.contains(name)) {
+        throw new InvalidClassException("blocked deserialization target", name);
+      }
+      return super.resolveClass(desc);
+    }
+  }
+
   private static final Set<String> ALLOWED_CLASSES =
       Set.of("java.lang.String", "java.util.HashMap", "org.owasp.webgoat.TaskHolder");
 }`;

const mockResult = {
  success: true,
  status: "verified",
  confidence: "medium",
  attempts: 2,
  model_used: "glm-5.3-flash",
  diff: mockDiff,
  original_code: "// original",
  fixed_code: "// fixed",
  checks: {
    syntax: "skipped",
    finding_removed: "pass",
    no_new_findings: "pass",
  },
  check_details: {
    finding_removed: "The vulnerable constructor call is no longer reachable.",
  },
  guardrails: ["no new dependencies", "minimal diff", "public API preserved"],
  critic: { ok: true, concerns: [] },
  vulnerability_analysis:
    "Line 92 deserializes attacker-controlled bytes with ObjectInputStream, which allows arbitrary class instantiation (CWE-502). A crafted payload can trigger remote code execution.",
  code_analysis:
    "The request parameter is base64-decoded and handed straight to ObjectInputStream.readObject() without an allow-list, so gadget chains in the classpath are reachable.",
  fix_explanation:
    "The stream is replaced with a restricted subclass that rejects any class outside an allow-list, so a malicious payload fails fast with InvalidClassException before any gadget runs.",
  changes_made: [
    "Replaced ObjectInputStream with a restricted SafeObjectInputStream",
    "Added an allow-list of deserializable classes",
    "Kept the existing error-handling path intact",
  ],
  security_improvement:
    "Removes the deserialization gadget-chain path, converting RCE into a rejected request with no side effects.",
};

const mockVulnerability = {
  scanner: "semgrep",
  rule_id: "java.lang.security.audit.active-debug-code-printstacktrace.active-debug-code-printstacktrace",
  severity: "CRITICAL" as const,
  message:
    "The application may convert user-controlled data into an object, which can lead to an insecure deserialization vulnerability. An attacker can create a malicious serialized object, pass it to the application, and take advantage of the deserialization process to perform Denial-of-service (DoS), Remote code execution (RCE), or bypass access control measures.",
  vulnerability_type: "Insecure deserialization of untrusted data",
  location: {
    file: "src/main/java/org/owasp/webgoat/lessons/deserialization/InsecureDeserializationTask.java",
    start_line: 92,
    end_line: 92,
  },
  cwe: ["CWE-502", "CWE-489"],
  owasp: ["A08:2021"],
};

const mockScanResult: ScanResult = {
  scan_id: "scan_9f2b71",
  repo_owner: "Shreeyash188",
  repo_name: "WebGoat",
  status: "completed",
  total_issues: 52,
  scan_duration: 587,
  completed_at: "2026-10-20T12:04:11Z",
  scanner_used: "semgrep",
  severity_summary: { critical: 6, high: 14, medium: 32, low: 0, info: 0, warning: 0 },
  vulnerabilities: [
    {
      scanner: "semgrep",
      rule_id: "java.lang.security.audit.active-debug-code-printstacktrace.active-debug-code-printstacktrace",
      severity: "MEDIUM",
      message:
        "Possible active debug code detected. Deploying an application with debug code can create unintended entry points or expose sensitive information.",
      vulnerability_type: "Security Issue",
      location: {
        file: ".mvn/wrapper/MavenWrapperDownloader.java",
        start_line: 92,
        end_line: 92,
      },
      code_snippet: "            e.printStackTrace();",
      cwe: ["CWE-489: Active Debug Code"],
      owasp: ["A10:2004 - Insecure Configuration Management", "A06:2017 - Security Misconfiguration"],
    },
    {
      scanner: "semgrep",
      rule_id: "java.sqli.security.formatted-sql-query.security.formatted-sql-query",
      severity: "HIGH",
      message:
        "User data flows into this manually-constructed SQL statement. An attacker can modify the statement's meaning and execute arbitrary commands.",
      vulnerability_type: "SQL Injection",
      location: {
        file: "src/main/java/org/owasp/webgoat/challenge5/Assignment5.java",
        start_line: 45,
        end_line: 48,
      },
      code_snippet: [
        "    String query = \"SELECT * FROM accounts WHERE owner = '\" + owner + \"'\";",
        "    try (Statement statement = connection.createStatement()) {",
        "      ResultSet resultSet = statement.executeQuery(query);",
        "      return resultSet.next();",
      ].join("\n"),
      cwe: ["CWE-89: SQL Injection"],
      owasp: ["A03:2021 - Injection"],
    },
    {
      scanner: "codeql",
      rule_id: "java/path-injection",
      severity: "CRITICAL",
      message:
        "Building a file path from user-controlled input can allow reading files outside the intended directory.",
      vulnerability_type: "Path Traversal",
      location: {
        file: "src/main/java/org/owasp/webgoat/challenge4/Assignment4.java",
        start_line: 30,
        end_line: 31,
      },
      code_snippet: [
        "    String fileName = request.getParameter(\"file\");",
        "    File target = new File(\"/var/webgoat/\" + fileName);",
      ].join("\n"),
      cwe: ["CWE-22: Path Traversal", "CWE-23: Relative Path Traversal"],
      owasp: ["A01:2021 - Broken Access Control"],
    },
    {
      scanner: "bandit",
      rule_id: "B105_hardcoded_password_string",
      severity: "LOW",
      message: "A hardcoded password is assigned to a variable in the source code.",
      vulnerability_type: "Hardcoded Credential",
      location: {
        file: "src/main/java/org/owasp/webgoat/integration/CryptoIntegrationTest.java",
        start_line: 41,
        end_line: 41,
      },
      code_snippet: '    String password = "s3cr3t";',
      cwe: ["CWE-798: Use of Hard-coded Credentials"],
      owasp: ["A07:2021 - Identification and Authentication Failures"],
    },
  ],
};

function Preview() {
  const view = new URLSearchParams(window.location.search).get("view");

  if (view === "dashboard") {
    return (
      <div className="min-h-screen bg-background">
        <Dashboard />
      </div>
    );
  }

  if (view === "findings") {
    return (
      <div className="min-h-screen bg-background">
        <ScanResultsModal result={mockScanResult} onClose={() => undefined} />
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-background">
      <AIFixModal
        vulnerability={mockVulnerability}
        scanId="preview-scan"
        repoOwner="Shreeyash188"
        repoName="WebGoat"
        onClose={() => undefined}
      />
    </div>
  );
}

// Stub the network so the preview renders a finished fix.
const originalFetch = window.fetch;
const state = new URLSearchParams(window.location.search).get("state") ?? "result";
window.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
  const url = typeof input === "string" ? input : input.toString();

  /* Dashboard preview payloads */
  if (url.includes("/api/scanning/dashboard/stats")) {
    return Promise.resolve(
      new Response(
        JSON.stringify({
          stats: {
            totalRepos: 12,
            totalScans: 148,
            criticalVulns: 24,
            highVulns: 45,
            mediumVulns: 67,
            lowVulns: 120,
            filesScanned: 14580,
            recentAlerts: 69,
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
  }
  if (url.includes("/api/scanning/dashboard/trends")) {
    return Promise.resolve(
      new Response(
        JSON.stringify({
          trends: [
            { name: "Mon", critical: 4, high: 12, medium: 20 },
            { name: "Tue", critical: 3, high: 15, medium: 18 },
            { name: "Wed", critical: 5, high: 10, medium: 25 },
            { name: "Thu", critical: 2, high: 8, medium: 22 },
            { name: "Fri", critical: 8, high: 18, medium: 30 },
            { name: "Sat", critical: 6, high: 14, medium: 28 },
            { name: "Sun", critical: 4, high: 12, medium: 24 },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
  }
  if (url.includes("/api/scanning/dashboard/recent-scans")) {
    return Promise.resolve(
      new Response(
        JSON.stringify({
          recentActivity: [
            { id: "1", repo: "backend-api", status: "failed", time: "2 min ago", issues: 5 },
            { id: "2", repo: "frontend-ui", status: "completed", time: "15 min ago", issues: 0 },
            { id: "3", repo: "auth-service", status: "completed", time: "1 hour ago", issues: 12 },
            { id: "4", repo: "payment-gateway", status: "scanning", time: "Just now", issues: 0 },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
  }
  if (url.includes("/api/scanning/dashboard/vulnerable-files")) {
    return Promise.resolve(
      new Response(
        JSON.stringify({
          vulnerableFiles: [
            { file: "src/auth/login.ts", type: "SQL Injection", severity: "CRITICAL" },
            { file: "config/database.yml", type: "Exposed Secret", severity: "CRITICAL" },
            { file: "src/api/user.js", type: "XSS", severity: "HIGH" },
            { file: "src/views/profile.tsx", type: "Reflected XSS", severity: "HIGH" },
            { file: "src/utils/cache.ts", type: "Insecure Deserialization", severity: "MEDIUM" },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
  }

  if (url.includes("/api/scanning/scans/history")) {
    return Promise.resolve(
      new Response(
        JSON.stringify({
          total_scans: 4,
          scans: [
            {
              scan_id: "s1",
              repo_owner: "acme",
              repo_name: "payments-api",
              status: "completed",
              total_issues: 41,
              severity_summary: { critical: 9, high: 12, medium: 14, low: 6 },
              completed_at: "2026-10-19T09:12:00Z",
            },
            {
              scan_id: "s2",
              repo_owner: "acme",
              repo_name: "web-client",
              status: "completed",
              total_issues: 17,
              severity_summary: { critical: 2, high: 4, medium: 7, low: 4 },
              completed_at: "2026-10-18T17:40:00Z",
            },
            {
              scan_id: "s3",
              repo_owner: "acme",
              repo_name: "data-pipeline",
              status: "completed",
              total_issues: 63,
              severity_summary: { critical: 4, high: 18, medium: 25, low: 16 },
              completed_at: "2026-10-17T11:05:00Z",
            },
            {
              scan_id: "s4",
              repo_owner: "acme",
              repo_name: "infra",
              status: "completed",
              total_issues: 3,
              severity_summary: { critical: 0, high: 1, medium: 1, low: 1 },
              completed_at: "2026-10-16T08:22:00Z",
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );
  }

  if (url.includes("/api/ai/fix-vulnerability")) {
    if (state === "loading") {
      return new Promise<Response>(() => undefined);
    }
    if (state === "error") {
      return Promise.resolve(
        new Response(JSON.stringify({ detail: "No fix model configured (set FIX_MODELS or FIX_MODEL)" }), {
          status: 500,
          headers: { "Content-Type": "application/json" },
        })
      );
    }
    if (state === "nofix") {
      return Promise.resolve(
        new Response(JSON.stringify({ ...mockResult, status: "no_fix", diff: "", fixed_code: "", success: false }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
    }
    return Promise.resolve(
      new Response(JSON.stringify(mockResult), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );
  }
  return originalFetch(input, init);
}) as typeof window.fetch;

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Preview />
    </BrowserRouter>
  </React.StrictMode>
);
