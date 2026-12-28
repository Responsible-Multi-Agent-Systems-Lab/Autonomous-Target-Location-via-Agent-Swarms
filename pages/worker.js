// GitHub Pages serves files only, so the Python simulation runs here, in the visitor's browser.
const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/";
const FILES = ["__init__", "agent", "failures", "field", "grid", "simulation", "web"];
let current = 0;

// One dropped download must not end the demo for a visitor on a weak network.
async function retry(load, left = 3) {
  try { return await load(); } catch (e) {
    if (!left) throw new Error("the simulator did not load. Check the network and reload the page.");
    await new Promise(r => setTimeout(r, 700));
    return retry(load, left - 1);
  }
}

const ready = (async () => {
  await retry(() => importScripts(PYODIDE + "pyodide.js"));
  const [py, ...sources] = await Promise.all([retry(() => loadPyodide({ indexURL: PYODIDE })), ...FILES.map(f => retry(async () => {
    const res = await fetch(`swarm/${f}.py`);
    if (!res.ok) throw new Error(res.status);
    return res.text();
  }))]);
  py.FS.mkdirTree("/app/swarm");
  FILES.forEach((f, i) => py.FS.writeFile(`/app/swarm/${f}.py`, sources[i]));
  return py.runPython(`
import sys, json
sys.path.insert(0, "/app")
from swarm.web import check_request, stream

def open_run(body):
    try:
        messages = stream(check_request(json.loads(body)))
        first = next(messages)
    except (ValueError, TypeError):
        return None
    def lines():
        yield json.dumps(first)
        for m in messages:
            yield json.dumps(m)
    it = lines()
    return lambda: next(it, None)
open_run`);
})();
ready.then(() => postMessage({ ready: true }), () => {});

onmessage = async ({ data: { id, body } }) => {
  current = id;
  let next;
  try {
    const open = await ready;
    if (id !== current || !body) return;
    next = open(body);
    if (!next) return postMessage({ id, bad: true });
    for (let pause = performance.now(); ;) {
      const line = next();
      if (line == null) return postMessage({ id, end: true });
      postMessage({ id, line });
      // Let a newer request in, so an old run never holds it up.
      if (performance.now() - pause > 40) {
        await new Promise(r => setTimeout(r));
        if (id !== current) return;
        pause = performance.now();
      }
    }
  } catch (e) {
    postMessage({ id, error: String(e.message || e) });
  } finally {
    next?.destroy();
  }
};
