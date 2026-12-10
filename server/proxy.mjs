/** Same-origin Vercel bridge to the persistent Python service. */
export function proxy(path, method) {
  return async (req, res) => {
    res.setHeader("Cache-Control", "no-store");
    if (req.method !== method) {
      res.setHeader("Allow", method);
      return res.status(405).json({error: "method_not_allowed"});
    }
    if (req.url.includes("?") || (method === "POST" &&
        req.headers["content-type"]?.split(";")[0] !== "application/json")) {
      return res.status(422).json({error: "invalid_request"});
    }
    let origin;
    try {
      origin = new URL(process.env.BACKEND_URL);
      if (!["https:", "http:"].includes(origin.protocol) || origin.username || origin.password) throw Error();
    } catch {
      return res.status(503).json({error: "backend_not_configured"});
    }
    const body = method === "POST" ? JSON.stringify(req.body) : undefined;
    if (body && Buffer.byteLength(body) > 4096) return res.status(413).json({error: "request_too_large"});
    try {
      const response = await fetch(new URL(path, origin), {
        method, headers: {"Content-Type": "application/json"}, body,
        signal: AbortSignal.timeout(110000), redirect: "error",
      });
      const data = await response.json();
      if (!response.ok) return res.status(response.status).json({error: response.status === 422 ? "invalid_request" : "request_failed"});
      return res.status(200).json(data);
    } catch {
      return res.status(503).json({error: "backend_unavailable"});
    }
  };
}
