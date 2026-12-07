export function createApi(signal) {
  async function json(response) {
    const type = response.headers.get("content-type") || "";
    if (!type.toLowerCase().includes("application/json")) {
      const body = await response.text();
      if (
        /<\s*!doctype\s+html|<html/i.test(body) ||
        type.toLowerCase().includes("text/html")
      )
        throw new Error(
          "This SIGNA page is connected to an older server that does not include microphone support. Stop the old server with Ctrl+C, then restart the SIGNA server from the current Application/web_app folder.",
        );
      throw new Error(
        `SIGNA server returned ${type || "an unknown response"} instead of JSON.`,
      );
    }
    const data = await response.json();
    if (!response.ok)
      throw new Error(data.error || "Local SIGNA service error");
    return data;
  }
  return {
    initial: async (path) => (await fetch(path, { signal })).json(),
    get: async (path) => json(await fetch(path, { signal, cache: "no-store" })),
    post: async (path, body = {}) =>
      json(
        await fetch(path, {
          signal,
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        }),
      ),
  };
}
