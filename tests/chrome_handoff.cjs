/* Exercise the shipped DNR redirect with a disposable Chrome profile and a simulated
 * enabled host. The Windows native messaging executable is tested in desktop_smoke. */
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs/promises");
const os = require("node:os");
const path = require("node:path");
const { once } = require("node:events");
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

async function test() {
  const profile = await fs.mkdtemp(path.join(os.tmpdir(), "approute-handoff-"));
  const app = spawn(
    path.join(process.env.ProgramFiles, "Google/Chrome/Application/chrome.exe"),
    [
      "--headless=new",
      "--no-first-run",
      "--disable-background-networking",
      "--remote-debugging-pipe",
      "--enable-unsafe-extension-debugging",
      "--host-resolver-rules=MAP gemini.google.com ~NOTFOUND",
      "--user-data-dir=" + profile,
      "about:blank",
    ],
    {
      stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"],
      windowsHide: true,
    },
  );
  const pending = new Map();
  let seq = 0,
    buffer = "";
  app.stdio[4].setEncoding("utf8");
  app.stdio[4].on("data", (data) => {
    buffer += data;
    let split;
    while ((split = buffer.indexOf("\0")) >= 0) {
      const value = JSON.parse(buffer.slice(0, split));
      buffer = buffer.slice(split + 1);
      if (pending.has(value.id)) {
        pending.get(value.id)(value);
        pending.delete(value.id);
      }
    }
  });
  async function call(method, params = {}, sessionId) {
    const id = ++seq;
    const reply = await new Promise((resolve, reject) => {
      const timer = setTimeout(
        () => reject(Error(method + " timed out")),
        8000,
      );
      pending.set(id, (value) => {
        clearTimeout(timer);
        resolve(value);
      });
      app.stdio[3].write(
        JSON.stringify({ id, method, params, sessionId }) + "\0",
      );
    });
    if (reply.error) throw Error(reply.error.message);
    return reply.result;
  }
  async function evaluate(s, expression) {
    const r = await call(
      "Runtime.evaluate",
      { expression, returnByValue: true, awaitPromise: true },
      s,
    );
    if (r.exceptionDetails)
      throw Error(
        r.exceptionDetails.exception?.description || r.exceptionDetails.text,
      );
    return r.result.value;
  }
  try {
    const { id } = await call("Extensions.loadUnpacked", {
      path: path.resolve(__dirname, "../extension"),
    });
    let worker, page;
    for (let i = 0; i < 35 && !worker; i++) {
      const { targetInfos } = await call("Target.getTargets");
      worker = targetInfos.find(
        (t) =>
          t.type === "service_worker" &&
          t.url.startsWith("chrome-extension://" + id + "/"),
      );
      page = targetInfos.find((t) => t.type === "page");
      if (!worker) await sleep(100);
    }
    assert(worker && page);
    const w = (
      await call("Target.attachToTarget", {
        targetId: worker.targetId,
        flatten: true,
      })
    ).sessionId;
    const p = (
      await call("Target.attachToTarget", {
        targetId: page.targetId,
        flatten: true,
      })
    ).sessionId;
    const server = require("node:http").createServer((req, res) =>
      res.end("AppRoute test panel"),
    );
    const hits = [];
    server.on("connect", (req, sock) => {
      hits.push(req.url);
      sock.end("HTTP/1.1 503 Test\r\nContent-Length: 0\r\n\r\n");
    });
    server.listen(0, "127.0.0.1");
    await once(server, "listening");
    try {
      const port = server.address().port;
      const state = await evaluate(
        w,
        "chrome.runtime.sendNativeMessage=async()=>(" +
          JSON.stringify({
            enabled: true,
            ready: true,
            port,
            baseline: { fallback: "DIRECT", bypass: [] },
          }) +
          ");sync()",
      );
      assert.equal(state.active, true);
      await call("Page.navigate", { url: "http://127.0.0.1:" + port + "/" }, p);
      for (let i = 0; i < 30; i++) {
        if (
          await evaluate(
            p,
            "location.hostname==='127.0.0.1' && !!window.chrome?.runtime?.sendMessage",
          )
        )
          break;
        await sleep(100);
      }
      const status = await evaluate(
        p,
        "chrome.runtime.sendMessage(" +
          JSON.stringify(id) +
          ",{action:'status'})",
      );
      assert.equal(status.ready, true);
      assert.equal(status.port, port);
      const target = "https://gemini.google.com/app?source=bookmark";
      await call("Page.navigate", { url: target }, p);
      for (let i = 0; i < 40; i++) {
        if (hits.includes("gemini.google.com:443")) break;
        await sleep(100);
      }
      assert(hits.includes("gemini.google.com:443"));
      await evaluate(
        w,
        "chrome.runtime.sendNativeMessage=async()=>({enabled:false});sync()",
      );
      assert.equal(
        await evaluate(
          w,
          "chrome.declarativeNetRequest.getDynamicRules().then(r=>r.length)",
        ),
        0,
      );
      assert.notEqual(
        await evaluate(
          w,
          "chrome.proxy.settings.get({}).then(r=>r.levelOfControl)",
        ),
        "controlled_by_this_extension",
      );
      console.log(
        "Chrome routed Gemini through the selected local port in the existing profile and restored its previous settings.",
      );
    } finally {
      server.close();
    }
  } finally {
    const exited = once(app, "exit");
    app.kill();
    await exited;
    await fs.rm(profile, {
      recursive: true,
      force: true,
      maxRetries: 5,
      retryDelay: 150,
    });
  }
}
test().catch((e) => {
  console.error(e.message);
  process.exitCode = 1;
});
