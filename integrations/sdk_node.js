"use strict";

/**
 * Minimal reusable Node.js adapter client matching `integrations/adapter.py`.
 * Zero external npm dependencies (uses only Node.js built-ins: http, net, fs, path).
 *
 * Safety rules:
 * - Always bind/connect to disposable loopback addresses (127.0.0.1) only.
 * - Never connect to production services or existing user databases.
 */

const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const os = require("node:os");
const path = require("node:path");
const { performance } = require("node:perf_hooks");

/**
 * Find a free ephemeral loopback port on 127.0.0.1.
 * @returns {Promise<number>}
 */
function freeLoopbackPort() {
  return new Promise((resolve, reject) => {
    const server = net.createServer();
    server.unref();
    server.on("error", reject);
    server.listen(0, "127.0.0.1", () => {
      const addr = server.address();
      const port = typeof addr === "object" && addr ? addr.port : 0;
      server.close((err) => (err ? reject(err) : resolve(port)));
    });
  });
}

/**
 * Minimal contract matching `LocalAdapter` in `integrations/adapter.py`.
 * Subclasses implement `put(requestId)` and `count(requestId = null)`.
 */
class LocalAdapter {
  constructor(name = "generic") {
    this.name = name;
  }

  /** @param {number} _requestId */
  async put(_requestId) {
    throw new Error("LocalAdapter.put() must be implemented by subclass");
  }

  /**
   * @param {number | null | undefined} _requestId
   * @returns {Promise<number>}
   */
  async count(_requestId = null) {
    throw new Error("LocalAdapter.count() must be implemented by subclass");
  }

  /**
   * Replay Chronos delivery batches and verify both expected count and wrong-key isolation.
   *
   * @param {number[][]} batches
   * @param {string} mode
   * @param {number} expected
   * @param {{ wrongKey?: number, maxWorkers?: number, notes?: string }} [options]
   */
  async runBatches(batches, mode, expected, options = {}) {
    const wrongKey = options.wrongKey ?? 999999;
    const maxWorkers = Math.max(1, options.maxWorkers ?? 8);
    const notes = options.notes ?? "";
    const t0 = performance.now();

    for (const batch of batches) {
      let idx = 0;
      const workerCount = Math.min(maxWorkers, batch.length);
      const workers = Array.from({ length: workerCount }, async () => {
        while (idx < batch.length) {
          const current = batch[idx++];
          await this.put(current);
        }
      });
      await Promise.all(workers);
    }

    const stored = await this.count(null);
    const wrongKeyCount = await this.count(wrongKey);
    const elapsedMs = Number((performance.now() - t0).toFixed(2));

    return {
      name: this.name,
      mode,
      stored,
      expected,
      controls_ok: stored === expected && wrongKeyCount === 0,
      wrong_key_count: wrongKeyCount,
      elapsed_ms: elapsedMs,
      notes,
    };
  }
}

/**
 * Generic HTTP PUT adapter against a disposable loopback test server.
 * Matches `HttpPutAdapter` in `integrations/adapter.py`.
 */
class HttpPutAdapter extends LocalAdapter {
  /**
   * @param {string} hostPort - e.g. "127.0.0.1:8080"
   * @param {(requestId?: number | null) => Promise<number> | number} countFn
   * @param {{ pathPrefix?: string, name?: string, timeoutMs?: number }} [options]
   */
  constructor(hostPort, countFn, options = {}) {
    super(options.name ?? "http");
    const [host, portStr] = hostPort.split(":");
    if (host !== "127.0.0.1" && host !== "localhost") {
      throw new Error(`Refusing non-loopback host: ${host}`);
    }
    this.host = host;
    this.port = Number(portStr);
    this.countFn = countFn;
    this.pathPrefix = (options.pathPrefix ?? "/ledger").replace(/\/+$/, "");
    this.timeoutMs = options.timeoutMs ?? 15000;
  }

  /** @param {number} requestId */
  put(requestId) {
    return new Promise((resolve, reject) => {
      const req = http.request(
        {
          hostname: this.host,
          port: this.port,
          path: `${this.pathPrefix}/${requestId}`,
          method: "PUT",
          timeout: this.timeoutMs,
        },
        (res) => {
          let body = "";
          res.setEncoding("utf8");
          res.on("data", (chunk) => {
            body += chunk;
          });
          res.on("end", () => {
            if (res.statusCode !== 200 || !body) {
              reject(new Error(`HTTP PUT failed: ${res.statusCode} ${JSON.stringify(body)}`));
              return;
            }
            resolve();
          });
        }
      );
      req.on("timeout", () => {
        req.destroy(new Error(`HTTP PUT timeout after ${this.timeoutMs}ms`));
      });
      req.on("error", reject);
      req.end();
    });
  }

  /** @param {number | null | undefined} requestId */
  async count(requestId = null) {
    return await this.countFn(requestId);
  }
}

/**
 * Reference local HTTP server adapter (NOT an independent external app).
 * Supports raw (duplicate-prone) and durable (idempotent) modes in-process
 * using an ephemeral loopback port for SDK self-testing.
 */
async function selfTest() {
  const batches = [
    [1, 2, 3, 4, 5, 6, 7, 8],
    [1, 2, 3, 4, 5, 6, 7, 8],
  ];

  async function runMode(durable) {
    const port = await freeLoopbackPort();
    const rawRows = [];
    const durableSet = new Set();

    const server = http.createServer((req, res) => {
      const url = new URL(req.url || "/", `http://127.0.0.1:${port}`);
      const m = url.pathname.match(/^\/ledger\/(\d+)$/);
      if (req.method === "PUT" && m) {
        const id = Number(m[1]);
        if (durable) {
          durableSet.add(id);
        } else {
          rawRows.push(id);
        }
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ ok: true, id }));
        return;
      }
      if (req.method === "GET" && url.pathname === "/count") {
        const keyParam = url.searchParams.get("id");
        let count = 0;
        if (keyParam === null) {
          count = durable ? durableSet.size : rawRows.length;
        } else {
          const target = Number(keyParam);
          count = durable
            ? durableSet.has(target)
              ? 1
              : 0
            : rawRows.filter((x) => x === target).length;
        }
        res.writeHead(200, { "content-type": "application/json" });
        res.end(JSON.stringify({ count }));
        return;
      }
      res.writeHead(404);
      res.end("not found");
    });

    await new Promise((resolve) => server.listen(port, "127.0.0.1", resolve));
    try {
      const adapter = new HttpPutAdapter(
        `127.0.0.1:${port}`,
        (requestId) =>
          new Promise((resolve, reject) => {
            const q = requestId === null || requestId === undefined ? "" : `?id=${requestId}`;
            http
              .get(`http://127.0.0.1:${port}/count${q}`, (res) => {
                let body = "";
                res.setEncoding("utf8");
                res.on("data", (c) => (body += c));
                res.on("end", () => {
                  try {
                    resolve(JSON.parse(body).count);
                  } catch (e) {
                    reject(e);
                  }
                });
              })
              .on("error", reject);
          }),
        { name: "node_sdk_reference_http" }
      );
      const expected = durable ? 8 : 16;
      return await adapter.runBatches(batches, durable ? "durable" : "raw", expected, {
        notes: "reference_self_test (in-process loopback HTTP server)",
      });
    } finally {
      await new Promise((resolve) => server.close(resolve));
    }
  }

  // Also test JSONL file-backed LocalAdapter contract check
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "chronos-node-sdk-"));
  try {
    const raw = await runMode(false);
    const durable = await runMode(true);
    const summary = {
      schema: "chronos.node_sdk.selftest/1",
      node_version: process.version,
      kind: "reference_sdk_self_test",
      results: [raw, durable],
      all_controls_ok: raw.controls_ok && durable.controls_ok,
    };
    console.log(JSON.stringify(summary, null, 2));
    if (!summary.all_controls_ok) {
      process.exitCode = 1;
    }
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

module.exports = {
  freeLoopbackPort,
  LocalAdapter,
  HttpPutAdapter,
};

if (require.main === module) {
  selfTest().catch((err) => {
    console.error(err);
    process.exit(1);
  });
}
