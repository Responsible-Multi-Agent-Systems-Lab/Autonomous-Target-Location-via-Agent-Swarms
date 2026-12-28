// Answers the page's request to the server from the worker, so web.html is the same file everywhere.
{
  const worker = new Worker("worker.js"), runs = new Map(), encoder = new TextEncoder();
  let last = 0, ready = false;
  worker.onmessage = ({ data }) => {
    if (data.ready) { ready = true; onstate(); return; }
    runs.get(data.id)?.(data);
  };
  worker.onerror = e => runs.get(last)?.({ error: e.message || "the simulator did not load" });

  window.fetch = (url, { body, signal }) => new Promise((resolve, reject) => {
    const id = ++last;
    let out = null, answered = false;
    const stream = new ReadableStream({ start(c) { out = c; } });
    const fail = e => { runs.delete(id); reject(e); try { out.error(e); } catch {} };
    signal.addEventListener("abort", () => { if (runs.has(id)) { fail(new DOMException("Aborted", "AbortError")); worker.postMessage({ id: 0 }); } });
    runs.set(id, m => {
      if (m.error) return fail(new Error(m.error));
      if (m.bad) { runs.delete(id); return resolve(new Response(null, { status: 400 })); }
      if (m.end) { runs.delete(id); return out.close(); }
      out.enqueue(encoder.encode(m.line + "\n"));
      if (!answered) { answered = true; resolve(new Response(stream)); }
    });
    if (!ready) document.querySelector("#now").textContent = "Loading the simulator. The first visit takes a few seconds.";
    worker.postMessage({ id, body });
  });
}
